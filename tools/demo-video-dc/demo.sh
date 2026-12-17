#!/usr/bin/env bash
# Cały film od zera (README.md): świeże środowisko demo, lektor, nagranie ekranu i montaż.
#   ./demo.sh            wszystko
#   ./demo.sh narrate    tylko lektor (po zmianie tekstu w scenario.yaml)
#   ./demo.sh record     świeże środowisko i nagranie ekranu
#   ./demo.sh render     tylko montaż (po zmianie wyglądu w remotion/)
#   ./demo.sh down       wyłącza środowisko demo
set -euo pipefail
cd "$(dirname "$0")"
step=${1:-all}

reset() {
  docker compose down --remove-orphans
  docker compose up -d --build --wait
}
studio() { ./studio.sh "$@"; }

case $step in
  narrate) studio python3 narrate.py ;;
  record) reset; studio python3 prepare.py; studio node record.mjs ;;
  render) studio sh -c 'node build-props.mjs && npx remotion render remotion/index.jsx Demo out/demo-dc.mp4 --public-dir=out --props=out/props.json --crf=26 --x264-preset=slow --audio-bitrate=128k' ;;
  down) docker compose down --remove-orphans ;;
  all) "$0" narrate; "$0" record; "$0" render; "$0" down ;;
  *) echo "nieznany krok: $step" >&2; exit 1 ;;
esac
