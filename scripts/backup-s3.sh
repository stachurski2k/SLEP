#!/usr/bin/env bash
# Kopia zapasowa danych data-collection: cały bucket MinIO i baza slep.
# Uruchom z katalogu repozytorium, gdy działają kontenery s3 (albo s3-dev) i postgres:
#
#   ./scripts/backup-s3.sh
#
# Tworzy katalog s3-backup-<data>/ z kopią bucketu (bucket/) i zrzutem bazy (slep.sql),
# a na koniec porównuje liczbę i łączny rozmiar plików kopii z bucketem.
# Bucket kopiuje przez API S3 (klient MinIO z obrazu Chainguard w sieci compose), więc działa
# tak samo dla s3 i s3-dev. Zmienne: S3_USER, S3_PASSWORD, S3_BUCKET, NETWORK, MC_IMAGE,
# POSTGRES_CONTAINER.
set -euo pipefail

cd "$(dirname "$0")/.."

S3_USER=${S3_USER:-minioadmin}
S3_PASSWORD=${S3_PASSWORD:-minioadmin}
S3_BUCKET=${S3_BUCKET:-slep-bucket}
NETWORK=${NETWORK:-slep_slep-network}
MC_IMAGE=${MC_IMAGE:-cgr.dev/chainguard/minio-client:latest}
POSTGRES_CONTAINER=${POSTGRES_CONTAINER:-postgres}

backup_dir="s3-backup-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$backup_dir/bucket"

mc() {
  docker run --rm --network "$NETWORK" --user "$(id -u):$(id -g)" \
    -e MC_CONFIG_DIR=/tmp/.mc \
    -e "MC_HOST_slep=http://$S3_USER:$S3_PASSWORD@s3:9000" \
    -v "$PWD/$backup_dir/bucket:/backup" \
    "$MC_IMAGE" "$@"
}

echo "Kopiuję bucket $S3_BUCKET do $backup_dir/bucket..."
mc mirror --quiet "slep/$S3_BUCKET" /backup

echo "Zrzucam bazę slep do $backup_dir/slep.sql..."
docker exec "$POSTGRES_CONTAINER" pg_dump -U postgres -d slep > "$backup_dir/slep.sql"

# mc du --json: {"size":<bajty>,"objects":<liczba>,...}
summary=$(mc du --json "slep/$S3_BUCKET")
bucket_objects=$(sed -n 's/.*"objects":\([0-9]*\).*/\1/p' <<< "$summary")
bucket_bytes=$(sed -n 's/.*"size":\([0-9]*\).*/\1/p' <<< "$summary")
copy_objects=$(find "$backup_dir/bucket" -type f | wc -l)
copy_bytes=$(find "$backup_dir/bucket" -type f -printf '%s\n' | awk '{s += $1} END {print s + 0}')

echo "Bucket: $bucket_objects plików, $bucket_bytes B; kopia: $copy_objects plików, $copy_bytes B"
if [ "$bucket_objects" != "$copy_objects" ] || [ "$bucket_bytes" != "$copy_bytes" ]; then
  echo "Kopia różni się od bucketu! Sprawdź błędy powyżej." >&2
  exit 1
fi
echo "Gotowe: $backup_dir (usuń ręcznie, gdy nie będzie potrzebna)."
