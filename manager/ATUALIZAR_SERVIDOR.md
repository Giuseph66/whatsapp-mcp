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
