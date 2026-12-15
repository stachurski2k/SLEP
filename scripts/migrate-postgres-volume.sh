#!/usr/bin/env bash
# Przenosi dane Postgresa z wolumenu anonimowego do nazwanego wolumenu slep_postgres-data.
#
# Do tej poprawki docker-compose.yml montował postgres-data pod błędną ścieżką
# (/var/lib/postgressql/data), więc Postgres zapisywał dane w wolumenie anonimowym, który
# znika z kontenerem. Uruchom ten skrypt raz na każdej maszynie po pullu poprawki, z katalogu
# repozytorium, gdy kontener postgres jeszcze działa na starej konfiguracji:
#
#   ./scripts/migrate-postgres-volume.sh
#
# Skrypt:
#   1. robi kopię zapasową pg_dumpall do pliku postgres-backup-<data>.sql,
#   2. zatrzymuje postgres i kopiuje pliki 1:1 do slep_postgres-data (musi być pusty),
#   3. odtwarza postgres z nową ścieżką i sprawdza, że widzi te same bazy.
# Starego wolumenu nie usuwa; na końcu wypisuje komendę, którą można go skasować.
set -euo pipefail

cd "$(dirname "$0")/.."

CONTAINER=postgres
TARGET=slep_postgres-data
DATA_DIR=/var/lib/postgresql/data
IMAGE=postgres:17

source_volume=$(docker inspect "$CONTAINER" \
  --format "{{range .Mounts}}{{if eq .Destination \"$DATA_DIR\"}}{{.Name}}{{end}}{{end}}")

if [ -z "$source_volume" ]; then
  echo "Kontener $CONTAINER nie ma wolumenu pod $DATA_DIR. Nic do zrobienia." >&2
  exit 1
fi
if [ "$source_volume" = "$TARGET" ]; then
  echo "Dane są już w $TARGET. Nic do zrobienia."
  exit 0
fi
echo "Dane są w wolumenie anonimowym: $source_volume"

databases() {
  docker exec "$CONTAINER" psql -U postgres -tAc \
    "select datname from pg_database where not datistemplate order by 1" | tr '\n' ' '
}

before=$(databases)
echo "Bazy przed migracją: $before"

backup="postgres-backup-$(date +%Y%m%d-%H%M%S).sql"
docker exec "$CONTAINER" pg_dumpall -U postgres > "$backup"
echo "Kopia zapasowa: $backup"

if ! docker volume inspect "$TARGET" > /dev/null 2>&1; then
  docker volume create \
    --label com.docker.compose.project=slep \
    --label com.docker.compose.volume=postgres-data \
    "$TARGET" > /dev/null
fi
if ! docker run --rm -v "$TARGET:/to" --entrypoint sh "$IMAGE" -c '[ -z "$(ls -A /to)" ]'; then
  echo "Wolumen $TARGET nie jest pusty. Przerywam, niczego nie nadpisuję." >&2
  exit 1
fi

docker compose stop "$CONTAINER"
docker run --rm -v "$source_volume:/from:ro" -v "$TARGET:/to" --entrypoint sh "$IMAGE" \
  -c 'cp -a /from/. /to/'
echo "Skopiowano pliki do $TARGET."

docker compose up -d "$CONTAINER"
for _ in $(seq 60); do
  status=$(docker inspect "$CONTAINER" --format '{{.State.Health.Status}}')
  [ "$status" = healthy ] && break
  sleep 2
done
if [ "$status" != healthy ]; then
  echo "Postgres nie wstał (status: $status). Dane źródłowe są nietknięte w $source_volume." >&2
  exit 1
fi

after=$(databases)
echo "Bazy po migracji: $after"
if [ "$before" != "$after" ]; then
  echo "Lista baz się różni! Dane źródłowe są nietknięte w $source_volume." >&2
  exit 1
fi

echo
echo "Gotowe. Stary wolumen zostaje jako kopia; gdy wszystko działa, usuń go:"
echo "  docker volume rm $source_volume"
