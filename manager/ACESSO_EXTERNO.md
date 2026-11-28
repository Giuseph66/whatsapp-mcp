# Acesso HTTPS privado — preparação

O adaptador `external_access.py` prepara o painel e o MCP para um proxy HTTPS privado. Ele aceita somente conexões locais, exige o Host e, quando presente, o Origin configurados, e marca cookies de login como Secure. O proxy deve preservar o Host externo e encaminhar o cabeçalho Origin sem alterações. O bridge continua restrito ao loopback.

Exemplo para uma futura implantação autorizada, usando uma origem real da tailnet e o mesmo ambiente privado de senha do painel:

```sh
export MANAGER_EXTERNAL_ORIGIN='https://nome-real.da-tailnet.ts.net'
export MANAGER_PORT=18765
cd whatsapp-mcp-server
uv run --no-sync uvicorn --app-dir ../manager external_access:create_app --factory --host 127.0.0.1 --port "$MANAGER_PORT" --no-proxy-headers --no-access-log
```

Execute somente uma instância do painel por porta e por banco. Não escute em `0.0.0.0` e não remova `--no-proxy-headers`: cabeçalhos encaminhados não identificam, por si só, um proxy confiável. Restrinja o acesso ao processo e à máquina local. O endpoint local `/api/health` aceita Host `127.0.0.1:18765`; as demais rotas exigem o Host externo configurado.

Depois da aprovação para implantação, o Tailscale Serve pode encaminhar HTTPS privado à porta local. Antes de alterar sua configuração, examine a configuração existente para não sobrescrever outros serviços e confirme as políticas de acesso da tailnet. Não use Funnel nem exponha HTTP diretamente à internet. Ajuste `MANAGER_EXTERNAL_ORIGIN` à origem HTTPS exata, incluindo porta não padrão, se houver.

Login, cookie Secure, verificação de origem e inicialização MCP foram testados com cliente simulado local. A passagem real pelo Tailscale, certificado, políticas da tailnet, limites persistentes e revisão completa de segurança ainda precisam ser validados antes de considerar o acesso remoto pronto. Nenhuma configuração remota foi aplicada.
