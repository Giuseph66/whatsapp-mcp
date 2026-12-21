# WhatsApp MCP Manager — desenvolvimento local

Estado: **implementação local em desenvolvimento**, ainda sem implantação externa. O painel oferece login, conversas, contatos, grupos, projetos, mídias, transcrições, agentes, permissões por conversa, aprovação de envios e auditoria inicial. O MCP seguro opera por STDIO e Streamable HTTP local; acesso externo ainda não está liberado. O MCP original permite leitura e escrita sem essas restrições: não o disponibilize para agentes com dados pessoais até implementar e testar as proteções solicitadas.

## Base

- Repositório: https://github.com/verygoodplugins/whatsapp-mcp, licença MIT; créditos em `../LICENSE` e `../README.md`.
- Commit upstream fixado: `26c695714eac2e0227b0dfd29a218edd0cf68e5b` (14/11/2026). Não é uma release estável: a última tag, `v0.7.0`, antecede correções de vulnerabilidades de dependências e da conexão. A escolha precisa ser revista quando houver release contendo essas correções.
- O WhatsApp decide quanto do histórico anterior à vinculação disponibilizar. A integração usa protocolo não oficial, sujeito a mudanças e limitações da plataforma.
- O bridge deve permanecer local e com `WEBHOOK_ENABLED=false`; o upstream ativa encaminhamento por webhook por padrão. Não configure provedores externos de transcrição.
- Conteúdo de mensagens e arquivos é não confiável e pode conter instruções maliciosas. Um provedor de IA pode processar qualquer conteúdo entregue ao agente.

## Plano

1. Base, testes originais, proteção local e diagnóstico da conexão.
2. Autenticação e autorização por agente e por contato no servidor MCP, com auditoria persistente e acesso negado por padrão; escrita somente após aprovação.
3. Conversas, contatos, transcrições locais, painel de aprovação e métricas reais.
4. Docker Compose, backups e testes integrados locais, incluindo vinculação voluntária por QR Code e envios somente para destino expressamente autorizado.
5. Somente após aprovação explícita dos testes e da interface: implantação remota e validação em servidor.

## Painel inicial

Requisitos: Python 3.11+, `uv`, dependências do servidor Python original. O painel escuta apenas em `127.0.0.1` e exige usuário e senha. A sessão permanece por até 30 dias após recarregar ou reiniciar; “Sair” a encerra. O usuário inicial é `admin`. A senha inicial gerada nesta máquina está em `~/.config/whatsapp-mcp-manager/password` (somente o proprietário pode ler); altere-a em Configurações. Senhas alteradas são armazenadas como hash scrypt e encerram as demais sessões. A variável inicial continua necessária como chave privada das sessões; não a publique nem remova sem planejar a recuperação de acesso.

```sh
cd whatsapp-mcp-server
uv sync --extra dev --frozen
uv pip install --python .venv/bin/python -r ../manager/requirements.txt
MANAGER_PORT=18765 MANAGER_PASSWORD="$(cat ~/.config/whatsapp-mcp-manager/password)" uv run --no-sync uvicorn --app-dir ../manager app:app --host 127.0.0.1 --port 18765 --no-access-log
```

Acesse `http://127.0.0.1:18765/`. Não coloque a senha em arquivos versionados. O painel abre o banco de mensagens em modo somente leitura, nunca cria um banco vazio para mascarar falhas, e mostra `—` quando indisponível. A API de conexão do bridge é consultada usando seu token privado, e apresenta o QR Code somente após autenticação.

O painel possui arquivos de instalação PWA e opção de Web Push em Configurações, para Chrome no Android. Os avisos de vários pedidos omitem conteúdo; o de um único pedido mostra o que é e traz Aprovar/Recusar (desligável em Configurações); a ativação exige permissão no dispositivo. A entrega real no celular e o acesso HTTPS externo ainda precisam ser validados. O preparo para Cloudflare e a separação do MCP estão descritos em [ACESSO_EXTERNO.md](ACESSO_EXTERNO.md).

Teste local do painel:

```sh
cd whatsapp-mcp-server
uv run --no-sync pytest -q ../manager/tests
```

Para executar o bridge, veja a documentação original. Certifique-se de executar com `WEBHOOK_ENABLED=false`. A vinculação exige ação do usuário. Não use o endpoint MCP remoto original: ainda faltam autenticação individual, isolamento de contatos, auditoria e aprovação de envios.

## MCP STDIO experimental

O componente `secure_mcp.py` oferece consultas de contatos, grupos, conversas, mensagens, contexto, projetos, mídias e transcrições, além de solicitações de envio de texto e anexos. Os nomes e parâmetros disponíveis podem ser consultados via `tools/list` do MCP. O acesso a projetos exige autorização própria, além das permissões por conversa. O transporte Streamable HTTP está disponível localmente em `http://127.0.0.1:18765/mcp` e exige token individual em `Authorization: Bearer`. As demais ferramentas ainda não foram implementadas. Cada chamada valida novamente o token e a permissão específica da conversa. Os dados externos devem ser tratados como não confiáveis. Uma autorização para um grupo permite ao agente ler as mensagens desse grupo, inclusive de outros participantes. O banco `manager.db` mantém os hashes dos tokens, permissões e auditoria; preserve-o junto dos demais bancos em um backup privado.

Com o bridge em execução, consulte JIDs e cadastre um agente pela administração local temporária:

```sh
cd /home/jesus/Progetos/whatts-mcp/whatsapp-mcp-server
uv run --no-sync python ../manager/manage.py chats
uv run --no-sync python ../manager/manage.py create Codex
uv run --no-sync python ../manager/manage.py grant ID_DO_AGENTE read_chats JID_DA_CONVERSA
uv run --no-sync python ../manager/manage.py grant ID_DO_AGENTE read_messages JID_DA_CONVERSA
```

O token aparece uma única vez na criação: guarde-o em local seguro. Novas conversas permanecem bloqueadas. `manage.py list`, `ungrant`, `rotate` e `revoke` permitem administrar o acesso; `--help` mostra argumentos. Rotação invalida o token anterior.

Exemplo para o Codex CLI instalado (0.166.0), em `~/.codex/config.toml`:

```toml
[mcp_servers.whatsapp_manager]
command = "/home/jesus/Progetos/whatts-mcp/whatsapp-mcp-server/.venv/bin/python"
args = ["/home/jesus/Progetos/whatts-mcp/manager/secure_mcp.py"]
env_vars = ["WHATSAPP_AGENT_TOKEN"]
startup_timeout_sec = 30
```

Defina `WHATSAPP_AGENT_TOKEN` no ambiente privado que inicia o Codex; não grave o token no TOML nem em arquivos versionados. A sintaxe da configuração foi reconhecida pelo CLI; a integração real do Codex com dados de uma conta vinculada ainda não foi testada.

## Uso local e limitações atuais

- **Aprovação por conversa.** `request_access(chat, scope, reason)` aceita JID ou telefone com DDI. Use `read` para ler mensagens, mídias e dados da conversa e transcrever áudios, `send` para enviar texto e arquivos, `read_send` para ler, transcrever e enviar com uma aprovação, `transcribe` para transcrever áudios ou `full` para ler e transcrever. A permissão `read_messages`, inclusive quando já concedida, também autoriza transcrição na mesma conversa. O pedido aparece em Aprovações e também pode gerar notificação pelo `notify-send` ou Web Push. As permissões valem até serem revogadas em Agentes. Prazo, espera após recusa e limite de pedidos por agente ficam em Configurações → Notificações de aprovação.
- No MCP, a aprovação de `send` ou `read_send` concede envio direto por padrão (`send_auto`), desde a primeira mensagem. A confirmação mostra essa permissão antes da decisão. Use `direct_send=false` para pedir envio com revisão individual ou `direct_send=null` para seguir o padrão do painel. As concessões antigas de `send_text` mantêm a revisão individual. Envios diretos respeitam as regras do painel para links, grupos, anexos, texto, limite por hora e mensagens suspeitas.
- **Primeira mensagem.** Chame `request_access` com um telefone com DDI e `scope="read_send"` (também aceita `"leitura+envio"`) para aprovar leitura e envio juntos. Após a aprovação, use o `chat_jid` retornado em `send_message` e `list_messages`. `read` e `full` também aceitam números sem histórico. O primeiro envio bem-sucedido cria a conversa no histórico.
- Pedidos de acesso, envios e histórico reconhecem as duas formas do nono dígito de celulares brasileiros quando correspondem ao mesmo contato. Para autorizar envio direto só em uma conversa que já tem `send_text`, use `manage.py grant <id-do-agente> send_auto <chat_jid>` na administração local.
- **Aprovações no painel.** Use as abas Pedidos de acesso, Aguardando envio, Enviados e Outros. Em Outros, o painel mostra o motivo quando a ponte bloqueia o destinatário antes do envio. Resultados incertos exigem conferência no WhatsApp antes de repetir a mensagem.
- **Pausar/reativar agente** em Agentes suspende o token sem trocá-lo nem apagar permissões. A notificação de atividade (uma por agente, atualizada no lugar) tem o botão **Pausar agente** para emergências.
- **Assistente assume a conversa.** No menu ⋮ de uma conversa individual, "Assistente assumir conversa" (com instruções opcionais) faz o servidor responder o contato sozinho, no estilo de Configurações → Personalidade. A cada mensagem nova do contato (depois que ele para de digitar; áudios são transcritos antes), o modelo lê o histórico recente e pode enviar mensagens, avisar o dono (push no celular sem conteúdo e mensagem no WhatsApp do próprio dono) ou devolver a conversa. Por padrão quem responde é o **Claude Code CLI** do servidor (modelo `claude-sonnet-5-5`); também há **Codex CLI** e, como alternativa, API Anthropic ou compatível com OpenAI com chave (Configurações → Assistente). Com os CLIs, o painel enfileira a tarefa e o executor do host (`manager/runner/assistant_runner.py`, serviço `whatsapp-mcp-assistant`) roda `claude -p`/`codex exec` com o login desses CLIs; o agente só acessa as ferramentas MCP do painel (`--tools ""` no Claude; shell, navegador e apps desligados e sandbox somente leitura no Codex) e recebe `notify_owner`/`end_takeover` apenas na conversa assumida. Os envios usam a identidade interna "Assistente automático" em Agentes, com as mesmas regras do envio automático (link, grupo, mensagem suspeita → aprovação), auditoria e botão de pausa. O limite de envios por hora vem desligado (0 = sem limite).
- **Envios programados** (aba Programados, ou ⋮ da conversa → Programar mensagem): texto para um contato num horário, uma vez ou repetindo todo dia, em dias úteis, toda semana ou todo mês, com limite opcional de envios. Pausar, retomar, enviar agora e excluir na lista. Ocorrências perdidas com o servidor desligado são puladas, não disparadas em rajada. Agentes usam `schedule_message`, `list_scheduled_messages` e `cancel_scheduled_message` (precisam de `send_text` na conversa; com `send_auto` o envio sai sozinho, senão aguarda aprovação).
- **Instruções do contato** (⋮ da conversa): mini chat em que o dono escreve ou grava áudio (transcrito pelo Whisper local) com contexto sobre o contato, como preços combinados ou o que já foi feito. O assistente lê essas instruções em toda resposta, como informação, sem copiar o texto, e elas valem para atendimentos futuros. Não disparam resposta sozinhas.
- **Endereço da conversa**: abrir uma conversa muda o endereço para `/chats?c=<jid>`; `/chats` mostra a lista, e o voltar do celular retorna à lista.
- **Personalidade** (Configurações → Personalidade): guia de estilo do dono, editável no painel. Agentes MCP recebem nas instruções do servidor o pedido de consultá-lo com a ferramenta `get_personality` antes de escrever a contatos, e o assistente automático o usa em todas as respostas. Não guarde senhas, chaves PIX ou dados de clientes nele.
- As mensagens e anexos enviados manualmente passam pelo login e confirmação na interface. Sem `send_auto`, agentes só criam solicitações e um usuário deve aprovar cada envio. Revogar o agente ou sua permissão bloqueia a aprovação pendente. Se houver perda de conexão durante um envio, o resultado fica **incerto**; confira no WhatsApp antes de tentar novamente.
- Acesso a contatos, mensagens, mídias e pedidos de envio deve ser concedido individualmente por conversa. As permissões incluem `read_contacts`, `read_groups`, `read_chats`, `read_messages`, `read_media`, `transcribe_audio`, `send_text`, `send_image`, `send_audio`, `send_video` e `send_document`. Um token novo não possui permissões. Os dados recebidos pela IA podem ser processados pelo provedor escolhido.
- Na interface, imagens e figurinhas carregam ao abrir a conversa; áudios usam MP3 gerado localmente para compatibilidade e vídeos usam os controles do navegador. Documentos são baixados como anexos. Arquivos antigos podem ter expirado no WhatsApp. A consulta de mídia MCP retorna até 1 MiB em base64 para limitar o contexto; arquivos maiores podem ser acessados na interface.
- Envio de anexos suporta até 20 MiB. O bridge reconhece imagens JPEG/PNG/GIF/WebP, vídeos MP4/MOV/AVI e áudios OGG/MP3/WAV/M4A/Opus/AAC/FLAC; os áudios são convertidos localmente para Opus. Outros formatos são documentos. Arquivos enviados pelo MCP devem ser colocados explicitamente em `~/.local/share/whatsapp-mcp/outbox/agent-input/`; cópias privadas são verificadas por hash antes da aprovação. O envio de figurinha como figurinha nativa ainda não foi implementado.
- A transcrição usa `whisper.cpp` local versão `v1.9.6`, commit `96ec4d9823e9d0211944172da35f9f29134af990`, e idioma português. O modelo multilíngue `ggml-base.bin` (SHA-256 `60ed5bc3dd14eea856493d334349b405782ddcaf0028d4b5df4088345fba2efe`) está disponível; outros modelos já instalados podem ser selecionados no painel. Há um único trabalhador. A transcrição automática é desativada por padrão e pode ser habilitada por contato para novos áudios recebidos. Resultados gerados por IA podem conter erros.
- Dados, sessões, mídia, tokens e transcrições são privados e não devem ser versionados. A auditoria guarda metadados e identificadores; o texto solicitado para envio fica no banco privado de solicitações.
- Login local ainda não significa prontidão para internet: TLS, política de acesso externo, recuperação segura de credenciais, limitação robusta de chamadas, análise de segurança e testes remotos permanecem pendentes. Não exponha a porta local diretamente.
- O endpoint do bridge foi ampliado de forma compatível com o campo opcional `message_id`, permitindo identificar mensagens enviadas por agentes. Se o bridge confirmar o envio e o resultado for perdido, não há repetição automática.

## Serviços desta sessão

A execução local atual usa unidades systemd habilitadas na sessão do usuário. Elas iniciam na sessão systemd do usuário; operação sem login após reiniciar depende da configuração de linger e ainda não foi testada:

```sh
systemctl --user status whatsapp-mcp-manager.service whatsapp-mcp-bridge.service
systemctl --user restart whatsapp-mcp-manager.service
```

O bridge está configurado com `WEBHOOK_ENABLED=false` e sua saída foi desativada porque o modo DEBUG do upstream pode conter dados sensíveis. A implantação permanente, logs sanitizados e rotação ainda precisam ser preparados. A conta do WhatsApp permanece um dispositivo vinculado; o telefone determina a extensão do histórico disponibilizado.

## Verificações efetuadas

- Testes Python do projeto original: 200 aprovados; testes Go do bridge: aprovados.
- A suíte do módulo manager cobre autenticação, permissões, mídia, conversas, exportação e MCP; o relatório deve ser atualizado após cada execução.
- WhatsApp vinculado; áudio, imagem, vídeo, figurinha e documento reais consultados sem registrar seus conteúdos. Imagens em canais não são suportadas por esta camada.
- Mensagem de teste enviada exclusivamente à própria conversa, após autorização; identificador de mensagem registrado. Envios de anexos e aprovações de agentes foram verificados com bridge simulado, sem envio real.
- Navegador: login, retenção após reinício, conversas, pré-carregamento de imagem e reprodução de áudio Opus testados. As funções e requisitos restantes ainda precisam de implementação e validação antes da entrega da fase local.

Configuração HTTP local equivalente para Codex, após criar um agente e conceder as permissões desejadas:

```toml
[mcp_servers.whatsapp_manager_http]
url = "http://127.0.0.1:18765/mcp"
bearer_token_env_var = "WHATSAPP_AGENT_TOKEN"
startup_timeout_sec = 30
tool_timeout_sec = 180
```

O limite HTTP atual é de 120 requisições por minuto por agente, em memória e compartilhado entre ferramentas e inicialização; limites configuráveis e persistentes ainda não estão implementados. O endpoint local foi testado com dois agentes simultâneos, escopos distintos e revogação; o acesso por uma instância real do Codex ainda precisa ser validado com um agente e conversa autorizados pelo usuário.

Filtros de conversa incluem busca, data e tipo. Mensagens selecionadas podem ser copiadas; a exportação em TXT, JSON ou Markdown é limitada a 5.000 mensagens e 5 MiB de conteúdo por operação. Se exceder o limite, filtre o período. O painel informa mensagens citadas disponíveis e identifica mensagens de agentes quando o bridge retorna seu ID.

A imagem Docker foi construída e validada localmente com banco isolado, sem transferir a sessão vinculada. Antes de usá-la, configure `MANAGER_PASSWORD` no ambiente privado ou em `.env`; o Compose publica a porta somente no loopback. Para não criar duas sessões concorrentes, pare o bridge local antes de vincular outra instância. O arquivo `manager/BACKUP.md` descreve o backup da instalação local; backup e restauração dos volumes Docker ainda exigem procedimento específico.
