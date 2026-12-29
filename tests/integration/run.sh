#!/usr/bin/env bash
# Testy integracyjne language-learning ↔ model-service na jednorazowym stosie (projekt `slep-it`).
# Buduje obrazy z bieżącego kodu, czeka na modele, uruchamia pytest i usuwa stos razem z danymi.
# Argumenty trafiają do pytest, np. ./tests/integration/run.sh -k stream
set -euo pipefail
cd "$(dirname "$0")"
export TEST_UID=$(id -u) TEST_GID=$(id -g)
compose() { docker compose --profile test "$@"; }
trap 'compose down -v --remove-orphans >/dev/null 2>&1 || true' EXIT
compose build
compose up -d --wait language-learning-frontend
compose run --rm tester pytest -p no:cacheprovider -v -rs "$@"
