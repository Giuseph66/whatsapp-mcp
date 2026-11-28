# Acesso HTTPS privado — preparação

O adaptador `external_access.py` prepara o painel para um proxy HTTPS privado. Ele aceita somente conexões locais, exige o Host e, quando presente, o Origin configurados, marca cookies de login como Secure e bloqueia `/mcp` no caminho externo. O proxy deve preservar o Host externo e encaminhar o cabeçalho Origin sem alterações. O bridge continua restrito ao loopback.

Exemplo para uma futura implantação autorizada, usando uma origem real da tailnet e o mesmo ambiente privado de senha do painel:

```sh
export MANAGER_EXTERNAL_ORIGIN='https://nome-real.da-tailnet.ts.net'
export MANAGER_PORT=18765
cd whatsapp-mcp-server
uv run --no-sync uvicorn --app-dir ../manager external_access:create_app --factory --host 127.0.0.1 --port "$MANAGER_PORT" --no-proxy-headers --no-access-log
```

Execute somente uma instância do painel por porta e por banco. Não escute em `0.0.0.0` e não remova `--no-proxy-headers`: cabeçalhos encaminhados não identificam, por si só, um proxy confiável. Restrinja o acesso ao processo e à máquina local. O endpoint local `/api/health` aceita Host `127.0.0.1:18765`; as demais rotas exigem o Host externo configurado.

Depois da aprovação para implantação, o Tailscale Serve pode encaminhar HTTPS privado à porta local. Antes de alterar sua configuração, examine a configuração existente para não sobrescrever outros serviços e confirme as políticas de acesso da tailnet. Não use Funnel nem exponha HTTP diretamente à internet. Ajuste `MANAGER_EXTERNAL_ORIGIN` à origem HTTPS exata, incluindo porta não padrão, se houver.

Login, cookie Secure, verificação de origem e bloqueio do MCP externo foram testados com cliente simulado local. A passagem real pelo proxy HTTPS, certificados, políticas de acesso, limites persistentes e revisão completa de segurança ainda precisam ser validados antes de considerar o acesso remoto pronto. Nenhuma configuração remota foi aplicada.

Para o celular Android, a opção planejada é Cloudflare Tunnel com Cloudflare Access protegendo o domínio do painel, mantendo MCP local ou acessível por Tailscale. Configure e valide a proteção do Access antes de criar a rota do túnel. O domínio, a política de identidade e o acesso à conta Cloudflare precisam ser definidos na etapa de implantação autorizada. O adaptador externo acima não disponibiliza MCP; para MCP local, mantenha um endpoint privado separado.

O gateway `cloudflare_gateway.py` permite manter o painel e o MCP locais na porta atual e usar outra porta local exclusivamente para o túnel, sem iniciar outra instância do painel. O domínio escolhido para o painel é `whatsapp.neurelix.com.br`:

```sh
MANAGER_EXTERNAL_ORIGIN='https://whatsapp.neurelix.com.br' MANAGER_PORT=18765 \
  whatsapp-mcp-server/.venv/bin/python -m uvicorn --app-dir manager cloudflare_gateway:create_app \
  --factory --host 127.0.0.1 --port 18766 --no-proxy-headers --no-access-log
```

Configure o túnel para `http://127.0.0.1:18766`, preservando Host e Origin. Esse listener aceita apenas o domínio configurado e bloqueia `/mcp`; o serviço da porta 18765 não deve ser encaminhado ao Cloudflare. O gateway precisa de testes com o túnel real e revisão de segurança antes de uso externo. O exemplo não configura nem publica um túnel.

No painel, Configurações permite ativar Web Push por dispositivo após conceder permissão no navegador. Com vários pedidos pendentes a notificação é só um resumo, sem conteúdo. Com um único pedido ela mostra o agente, o nome da conversa e, em envios, o início do texto, e traz os botões Aprovar/Recusar (Configurações → "Notificação do celular mostra o pedido" desliga isso e volta ao resumo). Os botões usam a sessão do painel no aparelho: sem login válido, abrem o app. O conteúdo viaja criptografado de ponta a ponta até o aparelho, mas aparece na tela de bloqueio conforme a configuração do Android. Elas dependem da conexão do servidor ao serviço FCM do Chrome e podem atrasar por economia de bateria ou falta de rede. A chave VAPID e as inscrições ficam no diretório privado `store` e devem integrar os backups. O teste real no Android ainda é necessário.
