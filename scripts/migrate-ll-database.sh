#!/usr/bin/env bash
# Przenosi dane language-learning z bazy slep (wspólnej z data-collection) do własnej bazy
# language_learning w tym samym kontenerze postgres.
#
# Uruchom raz na każdej maszynie po pullu tej zmiany, z katalogu repozytorium, gdy działa
# kontener postgres, a ZANIM uruchomisz nowy language-learning-api:
#
#   ./scripts/migrate-ll-database.sh               # przeniesienie danych
#   ./scripts/migrate-ll-database.sh --drop-source # później: usunięcie tabel LL ze slep
#
# Przeniesienie:
#   1. zapisuje kopie: tabele LL ze slep (ll-backup-<data>-slep.sql) i istniejącą bazę
#      language_learning (ll-backup-<data>-language_learning.sql),
#   2. zatrzymuje language-learning-api i zakłada od nowa pustą bazę language_learning,
#   3. tworzy w niej schemat migracjami Alembic (nowy obraz language-learning-api),
#   4. kopiuje same dane ze slep i porównuje liczbę wierszy w każdej tabeli.
# Tabel ze slep nie rusza. Gdy language_learning ma już dane (inne niż samo konto admina
# założone przy starcie), przerywa; FORCE=1 pozwala ją nadpisać (kopia i tak powstaje).
#
# --drop-source sprawdza, że każdy wiersz tabel LL ze slep (po kluczu id) jest w
# language_learning, i dopiero wtedy usuwa tabele LL ze slep. Nowe wiersze, które aplikacja
# zapisała już w language_learning, nie przeszkadzają.
set -euo pipefail

cd "$(dirname "$0")/.."

CONTAINER=${CONTAINER:-postgres}
SOURCE_DB=slep
TARGET_DB=language_learning
API=language-learning-api
COMPOSE=${COMPOSE:-docker compose}

psql_in() { docker exec -i "$CONTAINER" psql -U postgres -v ON_ERROR_STOP=1 -X -q "$@"; }
scalar() { docker exec "$CONTAINER" psql -U postgres -X -tAc "$2" -d "$1"; }

database_exists() {
  [ "$(scalar postgres "select 1 from pg_database where datname = '$1'")" = 1 ]
}

# Tabele LL = tabele utworzone przez migracje LL w bazie docelowej.
target_tables() {
  scalar "$TARGET_DB" "select tablename from pg_tables where schemaname = 'public'
    and tablename <> 'alembic_version' order by 1"
}

count_rows() { scalar "$1" "select count(*) from \"$2\""; }

compare_counts() {
  local mismatch=0 table source target
  for table in $(target_tables); do
    source=$(count_rows "$SOURCE_DB" "$table")
    target=$(count_rows "$TARGET_DB" "$table")
    printf '  %-22s slep=%-6s language_learning=%s\n' "$table" "$source" "$target"
    [ "$source" = "$target" ] || mismatch=1
  done
  return $mismatch
}

# Wiersze (id) tabeli ze slep, których brakuje w language_learning.
missing_rows() {
  comm -23 <(scalar "$SOURCE_DB" "select id::text from \"$1\" order by 1" | LC_ALL=C sort) \
    <(scalar "$TARGET_DB" "select id::text from \"$1\" order by 1" | LC_ALL=C sort) | wc -l
}

source_has_ll_tables() {
  [ "$(scalar "$SOURCE_DB" "select count(*) from pg_tables where schemaname = 'public'
    and tablename = 'user_credentials'")" = 1 ]
}

if [ "${1:-}" = "--drop-source" ]; then
  database_exists "$TARGET_DB" || { echo "Brak bazy $TARGET_DB. Najpierw przenieś dane." >&2; exit 1; }
  source_has_ll_tables || { echo "W $SOURCE_DB nie ma już tabel language-learning."; exit 0; }
  echo "Wiersze ze $SOURCE_DB, których brakuje w $TARGET_DB:"
  missing_total=0
  for table in $(target_tables); do
    missing=$(missing_rows "$table")
    printf '  %-22s %s (slep=%s, language_learning=%s)\n' "$table" "$missing" \
      "$(count_rows "$SOURCE_DB" "$table")" "$(count_rows "$TARGET_DB" "$table")"
    missing_total=$((missing_total + missing))
  done
  if [ "$missing_total" -gt 0 ]; then
    echo "Brakuje $missing_total wierszy. Tabel ze $SOURCE_DB nie usuwam." >&2
    exit 1
  fi
  tables=$(target_tables | sed 's/.*/"&"/' | paste -sd, -)
  psql_in -d "$SOURCE_DB" -c "DROP TABLE $tables CASCADE"
  echo "Usunięto tabele language-learning z bazy $SOURCE_DB."
  exit 0
fi

if ! source_has_ll_tables; then
  echo "W bazie $SOURCE_DB nie ma tabel language-learning. Nic do przeniesienia."
  exit 0
fi

stamp=$(date +%Y%m%d-%H%M%S)
ll_tables="-t users -t user_profiles -t user_preferences -t user_credentials -t refresh_tokens
  -t external_identities -t units -t lessons -t exercises -t exercise_media -t user_progress
  -t lesson_progress -t daily_activities"

# shellcheck disable=SC2086
docker exec "$CONTAINER" pg_dump -U postgres -d "$SOURCE_DB" $ll_tables > "ll-backup-$stamp-slep.sql"
echo "Kopia tabel LL ze $SOURCE_DB: ll-backup-$stamp-slep.sql"

if database_exists "$TARGET_DB"; then
  docker exec "$CONTAINER" pg_dump -U postgres -d "$TARGET_DB" > "ll-backup-$stamp-$TARGET_DB.sql"
  echo "Kopia istniejącej bazy $TARGET_DB: ll-backup-$stamp-$TARGET_DB.sql"
  rows=0
  for table in $(target_tables); do
    rows=$((rows + $(count_rows "$TARGET_DB" "$table")))
  done
  # Samo konto admina, które language-learning-api zakłada przy starcie, można nadpisać.
  admins=0
  if target_tables | grep -qx user_credentials; then
    admins=$(count_rows "$TARGET_DB" user_credentials)
  fi
  if [ "$rows" -gt 0 ] && ! { [ "$rows" = 1 ] && [ "$admins" = 1 ]; } && [ "${FORCE:-}" != 1 ]; then
    echo "Baza $TARGET_DB ma już dane ($rows wierszy). Przerywam; FORCE=1 ją nadpisze." >&2
    exit 1
  fi
fi

echo "Buduję $API i zatrzymuję go na czas przenoszenia..."
$COMPOSE build -q "$API"
$COMPOSE stop "$API" > /dev/null 2>&1 || true

psql_in -d postgres -c "DROP DATABASE IF EXISTS $TARGET_DB WITH (FORCE)"
psql_in -d postgres -c "CREATE DATABASE $TARGET_DB"

echo "Tworzę schemat migracjami Alembic..."
$COMPOSE run --rm --no-deps "$API" alembic upgrade head

echo "Kopiuję dane..."
tables=$(target_tables | sed 's/.*/-t "&"/' | paste -sd' ' -)
eval "docker exec $CONTAINER pg_dump -U postgres -d $SOURCE_DB --data-only --disable-triggers $tables" \
  | psql_in -d "$TARGET_DB" > /dev/null

echo "Porównanie liczby wierszy:"
if ! compare_counts; then
  echo "Liczby wierszy się różnią! Dane w $SOURCE_DB są nietknięte; sprawdź błędy powyżej." >&2
  exit 1
fi

echo
echo "Gotowe. Uruchom language-learning: $COMPOSE up -d $API"
echo "Gdy aplikacja działa poprawnie, usuń tabele LL ze $SOURCE_DB:"
echo "  ./scripts/migrate-ll-database.sh --drop-source"
