#!/usr/bin/env bash
# Run the stages after water classification, in order, stopping at the first failure.
# Usage: scripts/finish_pipeline.sh [method]   (default: gbm)
set -euo pipefail
cd "$(dirname "$0")/.."
METHOD="${1:-gbm}"
PY=".venv/Scripts/python.exe"; [ -x "$PY" ] || PY=".venv/bin/python"
MORAINE=".venv/Scripts/moraine.exe"; [ -x "$MORAINE" ] || MORAINE=".venv/bin/moraine"
export COLUMNS=160

step() { echo "=== $(date +%H:%M:%S) $*"; }

step lakes;       "$MORAINE" lakes --method "$METHOD"
step series;      "$MORAINE" series --method "$METHOD"
step assess;      "$MORAINE" assess --method "$METHOD"
step evaluate;    "$PY" experiments/evaluate_mapping.py
step replay;      "$MORAINE" replay --method "$METHOD"
step validation;  "$PY" experiments/build_validation.py
step export;      "$MORAINE" export --method "$METHOD"
step readme;      "$PY" experiments/update_readme.py
step done
