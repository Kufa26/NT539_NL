#!/usr/bin/env bash
set -euo pipefail
PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"
PYTHON="${PYTHON:-python3}"
CAPTURE_DIR="${CAPTURE_DIR:-nl_lab/runtime/datasetfnl}"
PROMETHEUS_URL="${PROMETHEUS_URL:-http://127.0.0.1:9091}"
STAGE="${1:-prepare}"
OUT_DIR="${OUT_DIR:-nl_lab/runtime/experiments/${STAGE}_$(date +%Y%m%d_%H%M%S)}"
mkdir -p -- "$OUT_DIR"
case "$STAGE" in
  prepare)
    if [[ "${START_REPLAY:-1}" == 1 ]]; then
      "$PYTHON" nl_lab/labctl.py replay --capture-dir "$CAPTURE_DIR"
    fi
    "$PYTHON" tools/check_gold.py --capture-dir "$CAPTURE_DIR" \
      --input data/questions/development.jsonl data/questions/test.jsonl \
      --prometheus-url "$PROMETHEUS_URL" --output-dir "$OUT_DIR/gold"
    "$PYTHON" -m nl2promql evaluate --capture-dir "$CAPTURE_DIR" \
      --input data/questions/development.jsonl --modes B2 \
      --prometheus-url "$PROMETHEUS_URL" --output-dir "$OUT_DIR/b2"
    "$PYTHON" tools/audit_benchmark.py "$OUT_DIR/b2" --input data/questions/development.jsonl
    "$PYTHON" tools/report_benchmark.py "$OUT_DIR/b2"
    ;;
  development|benchmark)
    : "${NL_MODEL:?Set NL_MODEL to an installed Ollama model}"
    "$PYTHON" tools/preflight_model.py --model "$NL_MODEL" --output "$OUT_DIR/model_preflight.json"
    QUESTION_FILE=data/questions/development.jsonl
    if [[ "$STAGE" == benchmark ]]; then
      QUESTION_FILE=data/questions/test.jsonl
      "$PYTHON" tools/lock_experiment.py check "${EXPERIMENT_LOCK:-data/experiment.lock.json}" --with-model
    fi
    OPTIONS=()
    if [[ "${RESUME:-0}" == 1 ]]; then OPTIONS+=(--resume); fi
    if [[ "${OFFICIAL:-0}" == 1 ]]; then OPTIONS+=(--official); fi
    "$PYTHON" -m nl2promql evaluate --capture-dir "$CAPTURE_DIR" --input "$QUESTION_FILE" \
      --model "$NL_MODEL" --modes B1 B2 B3 B4a B4b Full --prometheus-url "$PROMETHEUS_URL" \
      --output-dir "$OUT_DIR/run" "${OPTIONS[@]}"
    "$PYTHON" tools/audit_benchmark.py "$OUT_DIR/run" --input "$QUESTION_FILE"
    "$PYTHON" tools/report_benchmark.py "$OUT_DIR/run"
    ;;
  *) printf '%s\n' 'Usage: bash tools/run_pipeline.sh prepare|development|benchmark' >&2; exit 2 ;;
esac
printf 'Results: %s\n' "$OUT_DIR"
