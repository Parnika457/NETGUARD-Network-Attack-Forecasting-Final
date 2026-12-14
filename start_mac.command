#!/bin/bash
# Run from the extracted project root: bash start_mac.command
set -euo pipefail
cd "$(dirname "$0")"

if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: python3 is not installed. Install Python 3, then try again."
  exit 1
fi
if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
  echo "ERROR: Node.js and npm are required for the React dashboard. Install Node.js 22 or later, then retry."
  exit 1
fi

if [[ ! -f .venv/bin/python ]]; then
  echo "[1/4] Creating local Python environment..."
  python3 -m venv .venv
fi
echo "[2/4] Installing telemetry dependency..."
.venv/bin/python -m pip install --disable-pip-version-check -q -r backend/requirements.txt
if [[ ! -x frontend/node_modules/.bin/vite ]]; then
  echo "[3/4] Installing frontend dependencies..."
  (cd frontend && npm ci)
else
  echo "[3/4] Frontend packages already installed."
fi

backend_pid=""
frontend_pid=""
cleanup() {
  echo "Stopping NetGuard..."
  if [[ -n "$frontend_pid" ]]; then kill "$frontend_pid" 2>/dev/null || true; fi
  if [[ -n "$backend_pid" ]]; then kill "$backend_pid" 2>/dev/null || true; fi
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "[4/4] Starting local telemetry and dashboard..."
.venv/bin/python backend/server.py &
backend_pid=$!
(cd frontend && npm run dev -- --host 127.0.0.1 --strictPort) &
frontend_pid=$!

ready=0
for i in {1..40}; do
  if curl --silent --fail --max-time 1 http://127.0.0.1:8765/api/health >/dev/null 2>&1 && \
     curl --silent --fail --max-time 1 http://127.0.0.1:5173/ >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep .5
done

if [[ "$ready" -ne 1 ]]; then
  echo "ERROR: Backend or frontend failed to start. Check the messages above."
  exit 1
fi

echo ""
echo "NETGUARD: http://127.0.0.1:5173"
echo "This terminal must stay open. Press Ctrl+C to stop."
if command -v open >/dev/null 2>&1; then
  open http://127.0.0.1:5173
fi
wait "$backend_pid" "$frontend_pid"
