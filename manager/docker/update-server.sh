#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
if ! git diff --quiet || ! git diff --cached --quiet; then
  echo 'Há alterações locais rastreadas; preserve-as antes de atualizar.' >&2
  exit 1
fi
git fetch --no-tags origin feat/manager
git merge --ff-only FETCH_HEAD
docker compose -p whatsapp-mcp-manager -f compose.server.yaml build
docker compose -p whatsapp-mcp-manager -f compose.server.yaml up -d --no-build
git rev-parse HEAD > DEPLOY_COMMIT
echo 'Atualização aplicada. Confira: docker compose -p whatsapp-mcp-manager -f compose.server.yaml ps'
