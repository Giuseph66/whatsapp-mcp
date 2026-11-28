# Backup e restauração locais

O backup contém mensagens, mídia, transcrições, tokens, dados de clientes e a sessão vinculada do WhatsApp. Armazene-o em local privado, preferencialmente criptografado. Não envie o arquivo a repositórios ou serviços externos sem autorização.

Para uma cópia consistente entre os bancos e arquivos, pare os dois serviços **quando puder interromper a integração**. Os exemplos são para a instalação local, não para o servidor remoto nem para volumes Docker.

```sh
systemctl --user stop whatsapp-mcp-manager.service whatsapp-mcp-bridge.service
umask 077
mkdir -m 700 "$HOME/whatsapp-mcp-backup"
cp -a whatsapp-bridge/store "$HOME/whatsapp-mcp-backup/store"
cp -a "$HOME/.config/whatsapp-mcp-manager" "$HOME/whatsapp-mcp-backup/config"
[ ! -d "$HOME/.local/share/whatsapp-mcp/outbox" ] || cp -a "$HOME/.local/share/whatsapp-mcp/outbox" "$HOME/whatsapp-mcp-backup/outbox"
systemctl --user start whatsapp-mcp-bridge.service whatsapp-mcp-manager.service
```

Execute a partir da raiz do repositório e use um diretório de backup **novo e vazio**. Confirme que todas as cópias ocorreram antes de reiniciar. Há dependência entre as solicitações pendentes e os anexos do outbox. O código, os binários e o modelo Whisper não são incluídos; reinstale-os conforme o README.

Para conferir uma cópia sem acessar mensagens, execute `python3` e abra cada banco com SQLite em modo somente leitura, executando `PRAGMA integrity_check`; o resultado deve ser `ok`. Isso verifica integridade interna, não prova que todas as mídias foram copiadas.

Para restaurar localmente, pare os serviços, preserve os diretórios atuais em outro local para permitir reversão e copie `store`, `config` e `outbox` de um backup confiável para seus respectivos caminhos originais. Preserve proprietário e permissões restritas (`0700` para diretórios e `0600` para arquivos privados). Confira a integridade dos bancos antes de reiniciar. Não execute esta restauração sobre dados existentes sem verificar o backup e sem preservar uma cópia dos dados atuais.

Não transfira automaticamente esta sessão para o servidor futuro. Após aprovação de implantação, vincule o servidor por um novo QR Code, conforme solicitado.
