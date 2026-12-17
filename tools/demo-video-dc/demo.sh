#!/usr/bin/env bash
# Cały film od zera (README.md): świeże środowisko demo, lektor, nagranie ekranu i montaż.
#   ./demo.sh            wszystko
#   ./demo.sh narrate    tylko lektor (po zmianie tekstu w scenario.yaml)
#   ./demo.sh record     świeże środowisko i nagranie ekranu
#   ./demo.sh render     tylko montaż (po zmianie wyglądu w remotion/)
#   ./demo.sh down       wyłącza środowisko demo
#   ./demo.sh publish    publikuje out/demo-dc.mp4 w wydaniu GitHub „demo-video” (tylko za zgodą osób z nagrań)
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
  render) studio sh -c 'node build-props.mjs && npx remotion render remotion/index.jsx Demo out/demo-dc.mp4 --public-dir=out --props=out/props.json --crf=30 --x264-preset=slow --audio-bitrate=128k' ;;
  down) docker compose down --remove-orphans ;;
  publish)
    # Film trafia do wydania, nie do gita: każda publikacja nadpisuje załącznik, więc historia nie rośnie.
    # Stronę data-collection.html z odtwarzaczem opisuje README.md.
    read -r -p "Czy osoby widoczne na nagraniach zgodziły się na publiczną publikację filmu? [t/N] " ok
    [[ $ok == t || $ok == T ]] || { echo "Bez zgody nic nie publikuję."; exit 1; }
    mkdir -p out/publish
    # faststart: odtwarzanie rusza przed pobraniem całego pliku; podgląd to plansza tytułowa (bez twarzy).
    studio sh -c 'ffmpeg -v error -y -i out/demo-dc.mp4 -c copy -movflags +faststart out/publish/demo-dc.mp4 &&
      ffmpeg -v error -y -ss 4 -i out/demo-dc.mp4 -frames:v 1 -q:v 3 out/publish/demo-dc.jpg'
    gh release view demo-video >/dev/null 2>&1 || gh release create demo-video --prerelease \
      --title "Film demonstracyjny data-collection" --notes "Aktualny film z tools/demo-video-dc; każda publikacja nadpisuje pliki."
    gh release upload demo-video out/publish/demo-dc.mp4 out/publish/demo-dc.jpg --clobber
    echo "Opublikowano: https://github.com/stachurski2k/SLEP/releases/tag/demo-video" ;;
  all) "$0" narrate; "$0" record; "$0" render; "$0" down ;;
  *) echo "nieznany krok: $step" >&2; exit 1 ;;
esac
