#!/usr/bin/env bash
# Start the simulation engine and the web UI together.
set -euo pipefail
cd "$(dirname "$0")"

SIM_PORT="${SIM_PORT:-8765}"
WEB_PORT="${WEB_PORT:-3417}"
HOST="${HOST:-127.0.0.1}"

if [ ! -x web/sim/.venv/bin/python ]; then
  echo "==> Creating Python environment (full local install, includes SUMO)"
  python3 -m venv web/sim/.venv
  web/sim/.venv/bin/pip install -q --upgrade pip
  web/sim/.venv/bin/pip install -q -r web/sim/requirements.txt
fi

if [ ! -d web/node_modules ]; then
  echo "==> Installing web dependencies"
  (cd web && npm install --no-audit --no-fund)
fi

cleanup() { kill 0 2>/dev/null || true; }
trap cleanup EXIT INT TERM

echo "==> Simulation engine on http://$HOST:$SIM_PORT"
(cd web/sim && .venv/bin/uvicorn twin.api:app --host "$HOST" --port "$SIM_PORT" --log-level warning) &

echo "==> Web UI on http://$HOST:$WEB_PORT"
(cd web && TWIN_AUTOSTART=0 SIM_URL="http://$HOST:$SIM_PORT" npx next dev -H "$HOST" -p "$WEB_PORT") &

wait
