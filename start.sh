#!/usr/bin/env bash
# Start the family graph on this computer (macOS or Linux).
#
#   ./start.sh
#
# First run: creates a Python environment in .venv, installs the Python and
# web dependencies (including GoJS from npm), and copies .env.example to .env.
# Every run: starts the API (port 8641) and the web app (port 8642), then
# opens http://127.0.0.1:8642 in your browser. Press Ctrl+C to stop both.
#
# Settings: FAMILYKG_DATA_DIR (where your family data lives, default
# user-data/), FAMILYKG_API_PORT, FAMILYKG_WEB_PORT, FAMILYKG_NO_BROWSER=1.

set -euo pipefail
cd "$(dirname "$0")"

API_PORT="${FAMILYKG_API_PORT:-8641}"
WEB_PORT="${FAMILYKG_WEB_PORT:-8642}"

say() { printf '\033[1m%s\033[0m\n' "$*"; }
fail() { printf '\033[31m%s\033[0m\n' "$*" >&2; exit 1; }

# --- Python -------------------------------------------------------------------
pick_python() {
  for candidate in python3.12 python3.11 python3.13 python3; do
    if command -v "$candidate" >/dev/null 2>&1; then
      if "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
        echo "$candidate"
        return
      fi
    fi
  done
}

if [ ! -x .venv/bin/python ]; then
  PYTHON="$(pick_python)"
  [ -n "${PYTHON:-}" ] || fail "Python 3.11 or newer is needed. Install it from https://www.python.org/downloads/ and run ./start.sh again."
  say "Creating the Python environment (.venv) with ${PYTHON}..."
  "$PYTHON" -m venv .venv
fi
if [ ! -f .venv/.installed ] || [ pyproject.toml -nt .venv/.installed ]; then
  say "Installing the Python packages (first run takes a minute)..."
  .venv/bin/python -m pip install --quiet --upgrade pip
  .venv/bin/python -m pip install --quiet -e .
  touch .venv/.installed
fi

# --- Node.js ------------------------------------------------------------------
command -v node >/dev/null 2>&1 || fail "Node.js 20 or newer is needed. Install it from https://nodejs.org/ and run ./start.sh again."
NODE_MAJOR="$(node -p 'process.versions.node.split(".")[0]')"
[ "$NODE_MAJOR" -ge 20 ] || fail "Node.js 20 or newer is needed (found $(node -v))."
if [ ! -d web/node_modules ] || [ web/package.json -nt web/node_modules ]; then
  say "Installing the web app packages, including GoJS from npm..."
  (cd web && npm install --no-audit --no-fund)
  touch web/node_modules
fi

# --- Settings -----------------------------------------------------------------
if [ ! -f .env ]; then
  cp .env.example .env
  chmod 600 .env
  say "Created .env. Add your API key on the System status tab (or in .env) to use Ask."
fi

# --- Run ----------------------------------------------------------------------
pids=()
# Stop a process and everything it started (npx -> npm -> next).
kill_tree() {
  local child
  for child in $(pgrep -P "$1" 2>/dev/null); do
    kill_tree "$child"
  done
  kill "$1" 2>/dev/null || true
}
cleanup() {
  for pid in "${pids[@]:-}"; do
    [ -n "$pid" ] && kill_tree "$pid"
  done
}
trap cleanup EXIT INT TERM

API_LOG=".venv/api.log"
for port in "${API_PORT}" "${WEB_PORT}"; do
  if curl -fsS -o /dev/null "http://127.0.0.1:${port}/" 2>/dev/null || curl -sS -o /dev/null "http://127.0.0.1:${port}/" 2>/dev/null; then
    fail "Port ${port} is already in use (is the family graph already running?). Stop it, or set FAMILYKG_API_PORT / FAMILYKG_WEB_PORT."
  fi
done
say "Starting the API on http://127.0.0.1:${API_PORT}..."
.venv/bin/python -m familykg serve --host 127.0.0.1 --port "${API_PORT}" > >(tee "${API_LOG}") 2>&1 &
API_PID=$!
pids+=("${API_PID}")

# Wait for the API before starting the web app, and stop with a clear message if it dies.
api_up=""
for _ in $(seq 1 60); do
  if ! kill -0 "${API_PID}" 2>/dev/null; then
    fail "The API stopped while starting (is port ${API_PORT} already in use?). Its output is in ${API_LOG}."
  fi
  if curl -fsS -o /dev/null "http://127.0.0.1:${API_PORT}/api/health" 2>/dev/null; then
    sleep 1
    kill -0 "${API_PID}" 2>/dev/null || fail "The API stopped while starting. Its output is in ${API_LOG}."
    api_up=1
    break
  fi
  sleep 1
done
[ -n "${api_up}" ] || fail "The API did not answer on http://127.0.0.1:${API_PORT}/api/health within 60 seconds. Its output is in ${API_LOG}."

say "Starting the web app on http://127.0.0.1:${WEB_PORT}..."
(cd web && FAMILYKG_API_ORIGIN="http://127.0.0.1:${API_PORT}" npx next dev -p "${WEB_PORT}" -H 127.0.0.1) &
WEB_PID=$!
pids+=("${WEB_PID}")

URL="http://127.0.0.1:${WEB_PORT}"
web_up=""
for _ in $(seq 1 120); do
  if ! kill -0 "${WEB_PID}" 2>/dev/null; then
    fail "The web app stopped while starting (is port ${WEB_PORT} already in use?)."
  fi
  if curl -fsS -o /dev/null "${URL}" 2>/dev/null; then
    web_up=1
    break
  fi
  sleep 1
done
[ -n "${web_up}" ] || fail "The web app did not answer on ${URL} within 2 minutes."
if ! curl -fsS -o /dev/null "${URL}/api/health" 2>/dev/null; then
  fail "The web app is up but cannot reach the API through ${URL}/api/health."
fi

say "The family graph is running at ${URL}. Press Ctrl+C to stop."
if [ "${FAMILYKG_NO_BROWSER:-}" != "1" ]; then
  if command -v open >/dev/null 2>&1; then open "${URL}"
  elif command -v xdg-open >/dev/null 2>&1; then xdg-open "${URL}" >/dev/null 2>&1 || true
  fi
fi

# Stop when either server exits.
while kill -0 "${API_PID}" 2>/dev/null && kill -0 "${WEB_PID}" 2>/dev/null; do
  sleep 2
done
kill -0 "${API_PID}" 2>/dev/null || fail "The API stopped. Its output is in ${API_LOG}."
fail "The web app stopped."
