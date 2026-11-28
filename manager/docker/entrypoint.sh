#!/bin/sh
set -eu
umask 077
: "${MANAGER_PASSWORD:?Defina MANAGER_PASSWORD com pelo menos 24 caracteres}"
: "${MANAGER_PORT:=18765}"
export MANAGER_PORT WEBHOOK_ENABLED=false
cd /app/whatsapp-bridge
./whatsapp-bridge >/dev/null 2>&1 &
bridge_pid=$!
cd /app/whatsapp-mcp-server
.venv/bin/python -m uvicorn --app-dir ../manager app:app --host 0.0.0.0 --port "$MANAGER_PORT" --no-access-log --log-level warning >/dev/null 2>&1 &
manager_pid=$!
cleanup() {
  kill "$bridge_pid" "$manager_pid" 2>/dev/null || true
  wait "$bridge_pid" "$manager_pid" 2>/dev/null || true
}
trap cleanup EXIT TERM INT
while kill -0 "$bridge_pid" 2>/dev/null && kill -0 "$manager_pid" 2>/dev/null; do sleep 2; done
exit 1
