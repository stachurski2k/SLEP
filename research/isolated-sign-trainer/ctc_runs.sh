#!/usr/bin/env bash
# Eksperyment CTC (gałąź experiment/ctc): trzy przebiegi jednego modelu na jednym GPU, po kolei.
# Użycie: ./ctc_runs.sh transformer cuda:0   albo   ./ctc_runs.sh gru cuda:1
set -euo pipefail
cd "$(dirname "$0")"
model="$1"
device="$2"
mkdir -p runs/ctc
for args in "--variant A" "--variant B --fold 0" "--variant B --fold 1"; do
  echo "=== $model $args ($(date +%H:%M:%S)) ==="
  uv run python -m isolated_sign_trainer.ctc --model "$model" $args --epochs 200 --device "$device" \
    2>&1 | tee -a "runs/ctc/$model.log"
done
echo "=== $model: koniec ($(date +%H:%M:%S)) ==="
