# Rodar só no servidor (desativar a instalação local)

Hoje existem duas instalações ligadas à mesma conta do WhatsApp: a do computador de desenvolvimento (serviços systemd do usuário) e a do servidor (Docker, `ATUALIZAR_SERVIDOR.md`). Este roteiro desliga a local e deixa tudo no servidor. Nada aqui apaga dados.

`<servidor>` = usuário e endereço do servidor (`usuario@ip`). Não registre senhas neste repositório.

## 1. Conferir o servidor antes de desligar

```sh
ssh <servidor> 'cd ~/whatsapp-mcp-manager && docker compose -p whatsapp-mcp-manager -f compose.server.yaml ps && systemctl --user is-active whatsapp-mcp-assistant'
```

Esperado: `whatsapp-manager` e `cloudflared` em execução (o primeiro `healthy`) e o executor `active`. Abra `https://whatsapp.neurelix.com.br` (login do Cloudflare Access + senha do painel) e confirme em **Visão geral** que o WhatsApp está **conectado** e que mensagens novas aparecem.

## 2. Desligar a instalação local

```sh
# para agora e impede de iniciar no próximo login
systemctl --user disable --now whatsapp-mcp-manager.service whatsapp-mcp-bridge.service
# container de teste antigo (opcional)
docker rm whatsapp-manager-local-test-whatsapp-manager-1
# conferir: não pode restar nada
systemctl --user list-units --all | grep -i whatsapp ; ss -ltn | grep -E ':8080|:18765'
```

Não apague `whatsapp-bridge/store/`. Ele guarda mensagens, mídias, transcrições, agentes e **as chaves da sessão do WhatsApp**: é o backup do que existia antes. Guarde-o num lugar privado (ou compacte com `tar czf` e proteja) e só apague depois de alguns dias.

O túnel `cloudflared` do PIXEL (`pixel-cloudflared.service`) é de outro projeto: não mexa.

## 3. Soltar o aparelho antigo no celular (opcional)

WhatsApp → **Dispositivos conectados** → remova o aparelho que corresponde a este computador. O servidor continua vinculado.

## 4. Usar o MCP a partir deste computador

O servidor não expõe `/mcp` na internet (só em loopback). Daqui, um **túnel SSH** leva a porta local 18765 até o painel do servidor; o painel aceita porque o `Host` continua `127.0.0.1:18765`.

Configuração feita neste computador (usuário, sem root):

1. **Chave exclusiva do túnel**, que não abre terminal nem roda comandos, só encaminha essa porta. No servidor, em `~/.ssh/authorized_keys`:
   `command="/bin/false",restrict,port-forwarding,permitopen="127.0.0.1:18765" ssh-ed25519 ... whatsapp-mcp-tunnel`
   (`ssh-keygen -t ed25519 -f ~/.ssh/whatsapp_tunnel -N ""`; a opção `restrict` sozinha ainda deixa rodar comandos, por isso o `command=`).
2. **Serviço** `~/.config/systemd/user/whatsapp-mcp-tunnel.service`: `ssh -N -L 127.0.0.1:18765:127.0.0.1:18765 -i ~/.ssh/whatsapp_tunnel -o IdentitiesOnly=yes -o BatchMode=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 <servidor>`, com `Restart=always`; `systemctl --user enable --now whatsapp-mcp-tunnel`.
3. **Agente "Claude Code" criado no servidor** (o token do agente local não existe lá), com permissões só na conversa do próprio dono. O token fica em `~/.config/whatsapp-mcp-manager/claude-code-token` (0600), lido pelo `claude-headers.sh` registrado no `claude mcp` como `whatsapp-manager` (`http://127.0.0.1:18765/mcp`).

Depois de mudar o token ou subir o túnel, rode `/mcp` no Claude Code para reconectar. Para outras conversas, conceda no painel (Agentes) ou use `request_access`.

Para criar outro agente ou trocar o token:

```sh
ssh <servidor> 'cd ~/whatsapp-mcp-manager && docker compose -p whatsapp-mcp-manager -f compose.server.yaml exec -T whatsapp-manager sh -c "cd /app/whatsapp-mcp-server && .venv/bin/python ../manager/manage.py create \"Nome\""'
```

O token aparece **uma vez**: grave num arquivo 0600. Fora de casa, troque o endereço do servidor no serviço pelo da rede privada (Tailscale).

## 5. Dia a dia

- **Painel / app instalado:** `https://whatsapp.neurelix.com.br`.
- **Atualizar o servidor:** `git push` da branch `feat/manager` e siga `manager/ATUALIZAR_SERVIDOR.md` (faça backup do banco antes).
- **Desenvolver aqui:** rode testes e instâncias isoladas (`MANAGER_DATA_DIR` temporário e porta livre, nunca a 18765/8080 com o store real). Não suba o bridge local com o mesmo store: duas instâncias na mesma sessão competem.
- **Ver o executor do assistente:** `ssh <servidor> 'journalctl --user -u whatsapp-mcp-assistant -f'`.

## 6. Dados que existem só aqui

O servidor foi pareado do zero e já sincronizou o histórico (diferença de ~1 mil mensagens antigas). Só existem na instalação local: o agente "Claude Code" e seu token, transcrições feitas localmente, categorias/etiquetas de contatos e mídias já baixadas. O guia de Personalidade já está no servidor. Se precisar de algum desses no servidor, peça a migração de tabelas específicas; **não copie `whatsapp.db`** (sessão do WhatsApp).

## 7. Voltar atrás

```sh
systemctl --user disable --now whatsapp-mcp-tunnel.service     # solta a porta 18765
systemctl --user enable --now whatsapp-mcp-bridge.service whatsapp-mcp-manager.service
```

O token antigo do agente local ficou em `~/.config/whatsapp-mcp-manager/claude-code-token.local-old`; restaure-o para usar o painel local de novo.

Se o aparelho antigo foi removido no celular (passo 3), será preciso vincular de novo por QR Code.
