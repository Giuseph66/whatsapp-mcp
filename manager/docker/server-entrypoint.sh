#!/bin/sh
set -eu
umask 077
: "${MANAGER_PASSWORD:?Senha ausente}"
: "${MANAGER_EXTERNAL_ORIGIN:?Origem ausente}"
export WEBHOOK_ENABLED=false
cd /app/whatsapp-mcp-server
.venv/bin/python - <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, '/app/manager')
from access import AccessStore
store = AccessStore(Path('/app/whatsapp-bridge/store/manager.db'))
with store.connect() as db:
    db.execute("INSERT OR IGNORE INTO settings(key, value) VALUES ('access.auto_send', '0')")
PY
cd /app/whatsapp-bridge
./whatsapp-bridge >/dev/null 2>&1 &
bridge_pid=$!
cd /app/whatsapp-mcp-server
.venv/bin/python -m uvicorn --app-dir ../manager app:app --host 127.0.0.1 --port 18765 --no-access-log --log-level warning >/dev/null 2>&1 &
manager_pid=$!
.venv/bin/python -m uvicorn --app-dir ../manager cloudflare_gateway:create_app --factory --host 127.0.0.1 --port 18766 --no-proxy-headers --no-access-log --log-level warning >/dev/null 2>&1 &
gateway_pid=$!
cleanup() {
  kill "$bridge_pid" "$manager_pid" "$gateway_pid" 2>/dev/null || true
  wait "$bridge_pid" "$manager_pid" "$gateway_pid" 2>/dev/null || true
}
trap cleanup EXIT TERM INT
while kill -0 "$bridge_pid" 2>/dev/null && kill -0 "$manager_pid" 2>/dev/null && kill -0 "$gateway_pid" 2>/dev/null; do sleep 2; done
exit 1
