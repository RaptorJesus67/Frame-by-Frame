#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

USE_VENV="${USE_VENV:-0}"
WITH_ENHANCE="${WITH_ENHANCE:-0}"
PYTHON_BIN="${PYTHON_BIN:-python3}"

for arg in "$@"; do
  case "$arg" in
    --with-enhance) WITH_ENHANCE="1" ;;
    --use-venv) USE_VENV="1" ;;
  esac
done

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "[ERROR !!] Python 3.9+ is required but '$PYTHON_BIN' was not found on PATH." >&2
  exit 1
fi

echo "[Frame by Frame] Using $("$PYTHON_BIN" --version)"

if [[ "$USE_VENV" == "1" ]]; then
  echo "[Frame by Frame] Creating virtual environment at .venv..."
  "$PYTHON_BIN" -m venv .venv
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi

echo "[Frame by Frame] Installing dependencies from requirements.txt..."
"$PYTHON_BIN" -m pip install --upgrade pip
"$PYTHON_BIN" -m pip install -r requirements.txt

if [[ "$WITH_ENHANCE" == "1" ]]; then
  echo "[Frame by Frame] Installing optional OpenModelDB AI restoration extras (requirements-enhance.txt)..."
  "$PYTHON_BIN" -m pip install -r requirements-enhance.txt
fi

echo "[Frame by Frame] Installing Frame by Frame (fbf) CLI package..."
"$PYTHON_BIN" -m pip install --upgrade --force-reinstall --no-deps -e .

echo "[Frame by Frame] Detecting CPU threads and initializing config.json..."
TOTAL_CPU_THREADS="$("$PYTHON_BIN" -c 'import os; print(os.cpu_count() or 4)')"
MAX_THREADS=$(( TOTAL_CPU_THREADS - 4 ))
if [[ "$MAX_THREADS" -lt 4 ]]; then
  MAX_THREADS=4
fi
echo "[Frame by Frame] Detected ${TOTAL_CPU_THREADS} CPU threads -> #max-workers set to ${MAX_THREADS} (total - 4, min 4)."
fbf config --init config.json --if-missing --max-workers "$MAX_THREADS"

echo "[Frame by Frame] Checking environment..."
fbf doctor || true

echo "[Frame by Frame] Done! Run 'fbf --help' or 'fbf --config' to get started."
