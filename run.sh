#!/usr/bin/env bash
# One command, no Docker, no make:   ./run.sh      (Linux / macOS / WSL)
set -euo pipefail
cd "$(dirname "$0")"
python3 -m venv .venv
.venv/bin/pip install -q -r requirements-dev.txt
PYTHONPATH=src .venv/bin/python -m bondengine demo "$@"
echo "Open out/report.html in your browser."
