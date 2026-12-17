#!/usr/bin/env bash
# Uruchamia polecenie w kontenerze studio jako bieżący użytkownik, np. ./studio.sh npm run record
set -euo pipefail
cd "$(dirname "$0")"
DEMO_UID=$(id -u) DEMO_GID=$(id -g) exec docker compose --profile studio run --rm studio "$@"
