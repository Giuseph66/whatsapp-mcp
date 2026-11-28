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

O servidor não expõe `/mcp` na internet (só em loopback). Daqui, use um túnel SSH, que o painel aceita porque o `Host` continua `127.0.0.1:18765`:

```sh
ssh -N -L 18765:127.0.0.1:18765 <servidor>        # deixe aberto, ou use o serviço abaixo
```

Crie o agente deste computador **no servidor** (o token do agente local não existe lá) e libere só o que precisa:

```sh
ssh <servidor> 'cd ~/whatsapp-mcp-manager && docker compose -p whatsapp-mcp-manager -f compose.server.yaml exec -T whatsapp-manager sh -c "cd /app/whatsapp-mcp-server && .venv/bin/python ../manager/manage.py create \"Claude Code\""'
# o token aparece UMA vez: grave em ~/.config/whatsapp-mcp-manager/claude-code-token (chmod 600)
```

As permissões por conversa se concedem no painel (Agentes) ou pelo pedido de acesso (`request_access`). O `claude mcp` já está registrado como `whatsapp-manager` em `http://127.0.0.1:18765/mcp` com `headersHelper`; só o token muda. Depois reinicie a sessão do Claude Code.

Para o túnel subir sozinho, prefira **chave SSH** a senha: `ssh-keygen -t ed25519`, `ssh-copy-id <servidor>`, e um serviço de usuário com `ssh -N -L 18765:127.0.0.1:18765 -o ServerAliveInterval=30 -o ExitOnForwardFailure=yes <servidor>` e `Restart=always`. Fora de casa, use o endereço do servidor na rede privada (Tailscale).

## 5. Dia a dia

- **Painel / app instalado:** `https://whatsapp.neurelix.com.br`.
- **Atualizar o servidor:** `git push` da branch `feat/manager` e siga `manager/ATUALIZAR_SERVIDOR.md` (faça backup do banco antes).
- **Desenvolver aqui:** rode testes e instâncias isoladas (`MANAGER_DATA_DIR` temporário e porta livre, nunca a 18765/8080 com o store real). Não suba o bridge local com o mesmo store: duas instâncias na mesma sessão competem.
- **Ver o executor do assistente:** `ssh <servidor> 'journalctl --user -u whatsapp-mcp-assistant -f'`.

## 6. Dados que existem só aqui

O servidor foi pareado do zero e já sincronizou o histórico (diferença de ~1 mil mensagens antigas). Só existem na instalação local: o agente "Claude Code" e seu token, transcrições feitas localmente, categorias/etiquetas de contatos e mídias já baixadas. O guia de Personalidade já está no servidor. Se precisar de algum desses no servidor, peça a migração de tabelas específicas; **não copie `whatsapp.db`** (sessão do WhatsApp).

## 7. Voltar atrás

```sh
systemctl --user enable --now whatsapp-mcp-bridge.service whatsapp-mcp-manager.service
```

Se o aparelho antigo foi removido no celular (passo 3), será preciso vincular de novo por QR Code.
