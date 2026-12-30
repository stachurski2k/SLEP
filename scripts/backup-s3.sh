#!/usr/bin/env bash
# Kopia zapasowa danych w MinIO: cały bucket data-collection z bazą slep oraz bucket wzorców
# lekcji language-learning (jeśli istnieje).
# Uruchom z katalogu repozytorium, gdy działają kontenery s3 (albo s3-dev) i postgres:
#
#   ./scripts/backup-s3.sh
#
# Tworzy katalog s3-backup-<data>/ z kopią bucketu (bucket/), kopią wzorców lekcji
# (language-learning-media/) i zrzutem bazy (slep.sql), a na koniec porównuje liczbę i łączny
# rozmiar plików każdej kopii z jej bucketem.
# Bucket kopiuje przez API S3 (klient MinIO z obrazu Chainguard w sieci compose), więc działa
# tak samo dla s3 i s3-dev. Zmienne: S3_USER, S3_PASSWORD, S3_BUCKET, S3_MEDIA_BUCKET, NETWORK,
# MC_IMAGE, POSTGRES_CONTAINER.
set -euo pipefail

cd "$(dirname "$0")/.."

S3_USER=${S3_USER:-minioadmin}
S3_PASSWORD=${S3_PASSWORD:-minioadmin}
S3_BUCKET=${S3_BUCKET:-slep-bucket}
S3_MEDIA_BUCKET=${S3_MEDIA_BUCKET:-language-learning-media}
NETWORK=${NETWORK:-slep_slep-network}
MC_IMAGE=${MC_IMAGE:-cgr.dev/chainguard/minio-client:latest}
POSTGRES_CONTAINER=${POSTGRES_CONTAINER:-postgres}

backup_dir="s3-backup-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$backup_dir"

mc() {
  docker run --rm --network "$NETWORK" --user "$(id -u):$(id -g)" \
    -e MC_CONFIG_DIR=/tmp/.mc \
    -e "MC_HOST_slep=http://$S3_USER:$S3_PASSWORD@s3:9000" \
    -v "$PWD/$backup_dir:/backup" \
    "$MC_IMAGE" "$@"
}

# Kopiuje bucket do $backup_dir/<katalog> i sprawdza liczbę oraz łączny rozmiar plików.
backup_bucket() {
  local bucket=$1 dir=$2
  mkdir -p "$backup_dir/$dir"
  echo "Kopiuję bucket $bucket do $backup_dir/$dir..."
  mc mirror --quiet "slep/$bucket" "/backup/$dir"

  # mc du --json: {"size":<bajty>,"objects":<liczba>,...}
  local summary bucket_objects bucket_bytes copy_objects copy_bytes
  summary=$(mc du --json "slep/$bucket")
  bucket_objects=$(sed -n 's/.*"objects":\([0-9]*\).*/\1/p' <<< "$summary")
  bucket_bytes=$(sed -n 's/.*"size":\([0-9]*\).*/\1/p' <<< "$summary")
  copy_objects=$(find "$backup_dir/$dir" -type f | wc -l)
  copy_bytes=$(find "$backup_dir/$dir" -type f -printf '%s\n' | awk '{s += $1} END {print s + 0}')

  echo "Bucket $bucket: $bucket_objects plików, $bucket_bytes B; kopia: $copy_objects plików, $copy_bytes B"
  if [ "$bucket_objects" != "$copy_objects" ] || [ "$bucket_bytes" != "$copy_bytes" ]; then
    echo "Kopia różni się od bucketu $bucket! Sprawdź błędy powyżej." >&2
    exit 1
  fi
}

backup_bucket "$S3_BUCKET" bucket
# Wzorce lekcji powstają dopiero przy pierwszym wgraniu w panelu administratora language-learning.
if mc ls "slep/$S3_MEDIA_BUCKET" > /dev/null 2>&1; then
  backup_bucket "$S3_MEDIA_BUCKET" "$S3_MEDIA_BUCKET"
else
  echo "Bucket $S3_MEDIA_BUCKET nie istnieje, pomijam."
fi

echo "Zrzucam bazę slep do $backup_dir/slep.sql..."
docker exec "$POSTGRES_CONTAINER" pg_dump -U postgres -d slep > "$backup_dir/slep.sql"

echo "Gotowe: $backup_dir (usuń ręcznie, gdy nie będzie potrzebna)."
