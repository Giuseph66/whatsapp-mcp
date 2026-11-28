# Atualização da instalação no servidor

No servidor, a instalação fica em `~/whatsapp-mcp-manager`. Para atualizar a partir da branch `feat/manager` do repositório configurado:

```sh
cd ~/whatsapp-mcp-manager
sh manager/docker/update-server.sh
```

O script recusa alterações locais em arquivos rastreados, busca a branch, aceita somente avanço direto do histórico, constrói a imagem e recria o serviço. Os volumes e o arquivo privado `.env` são preservados. Se a construção falhar, o contêiner anterior continua rodando; corrija a falha e execute novamente.

Para verificar o serviço:

```sh
docker compose -p whatsapp-mcp-manager -f compose.server.yaml ps
```

O arquivo `.env` contém a chave privada usada nas sessões e a senha inicial do painel. Preserve-o nos backups, mesmo após alterar a senha. O backup também deve incluir os volumes Docker de dados e outbox e a credencial privada do túnel em `~/.config/whatsapp-mcp-manager-cloudflare/`. Não copie a sessão local do WhatsApp para o servidor: faça uma nova vinculação por QR Code.

O gateway do painel escuta apenas em `127.0.0.1:18766`; o painel e MCP escutam em `127.0.0.1:18765`, e o bridge em `127.0.0.1:8080`. Não exponha essas portas diretamente. O túnel usa Cloudflare Access e encaminha somente a porta do gateway, conforme `ACESSO_EXTERNO.md`.

## Executor do assistente (Claude Code / Codex)

O assistente que assume conversas roda no host, fora do Docker, usando o login dos CLIs do usuário. Instalação única:

```sh
mkdir -p -m 700 ~/.config/whatsapp-mcp-assistant
# token do agente "Assistente automático" (gera um novo e invalida o anterior)
docker compose -p whatsapp-mcp-manager -f compose.server.yaml exec -T whatsapp-manager sh -c \
  "cd /app/manager && /app/whatsapp-mcp-server/.venv/bin/python -c \"import sys; sys.path.insert(0, '.'); from pathlib import Path; from access import AccessStore; import assistant; s=AccessStore(Path('/app/whatsapp-bridge/store/manager.db')); sys.stdout.write(s.rotate_token(assistant.ensure_agent(s)))\"" \
  > ~/.config/whatsapp-mcp-assistant/token && chmod 600 ~/.config/whatsapp-mcp-assistant/token
cp manager/runner/whatsapp-mcp-assistant.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now whatsapp-mcp-assistant.service
sudo loginctl enable-linger "$USER"   # mantém o executor rodando sem sessão aberta
```

Os CLIs precisam estar logados: `claude auth login` e `codex login --device-auth`. Verifique com `claude auth status`, `codex login status` e `journalctl --user -u whatsapp-mcp-assistant -f`. Depois de atualizar o repositório, reinicie com `systemctl --user restart whatsapp-mcp-assistant`.

## Login bloqueado

Depois de 5 senhas erradas seguidas o painel bloqueia o login até o administrador liberar. No servidor:

```sh
cd ~/whatsapp-mcp-manager
docker compose -p whatsapp-mcp-manager -f compose.server.yaml exec -T whatsapp-manager sh -c "cd /app/whatsapp-mcp-server && .venv/bin/python ../manager/manage.py login-status"   # estado
docker compose -p whatsapp-mcp-manager -f compose.server.yaml exec -T whatsapp-manager sh -c "cd /app/whatsapp-mcp-server && .venv/bin/python ../manager/manage.py unlock-login"  # libera
```

No computador de desenvolvimento, `cd whatsapp-mcp-server && uv run --no-sync python ../manager/manage.py unlock-login`.

