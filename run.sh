#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if command -v uv >/dev/null 2>&1; then
  [ -d .venv ] || uv venv .venv --python 3.13
  uv pip install --python .venv/bin/python -q -r requirements.txt
else
  [ -d .venv ] || python3 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi

exec .venv/bin/python -m uvicorn server.main:app \
  --host 127.0.0.1 \
  --port "${PORT:-8765}"
