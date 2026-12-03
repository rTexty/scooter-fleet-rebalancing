#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$ROOT"

PYTHON_BIN=${PYTHON:-python3}
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "Switchyard startup error: Python 3.10+ is required. Install python3 or set PYTHON=/path/to/python3." >&2
  exit 1
fi

if ! "$PYTHON_BIN" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
  echo "Switchyard startup error: Python 3.10+ is required. Set PYTHON=/path/to/python3.10 or newer." >&2
  exit 1
fi

if [ "$#" -ne 0 ]; then
  echo "Usage: ./start.sh" >&2
  exit 2
fi

exec "$PYTHON_BIN" -u backend/server.py
