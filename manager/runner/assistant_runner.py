#!/usr/bin/env python3
"""Executor do assistente no host: pega tarefas do painel e roda Claude Code ou Codex em modo não interativo.

O agente só enxerga as ferramentas do MCP do painel (whatsapp): todas as ferramentas internas dos CLIs
(shell, leitura/escrita de arquivos, web, navegador) ficam desligadas, porque o conteúdo vem de
contatos externos e pode tentar manipular o agente. Usa a biblioteca padrão; o token do agente
"Assistente automático" fica num arquivo 0600 e nunca vai na linha de comando.

Variáveis: MANAGER_URL (padrão http://127.0.0.1:18765), ASSISTANT_TOKEN_FILE
(padrão ~/.config/whatsapp-mcp-assistant/token), CLAUDE_BIN, CODEX_BIN, ASSISTANT_RUNNERS
(padrão "claude_cli,codex_cli"), ASSISTANT_TIMEOUT (segundos, padrão 600).
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

MANAGER_URL = os.environ.get('MANAGER_URL', 'http://127.0.0.1:18765').rstrip('/')
TOKEN_FILE = Path(os.environ.get('ASSISTANT_TOKEN_FILE', '~/.config/whatsapp-mcp-assistant/token')).expanduser()
TIMEOUT = int(os.environ.get('ASSISTANT_TIMEOUT', '600'))
CODEX_DISABLED = ('shell_tool', 'unified_exec', 'browser_use', 'browser_use_external', 'computer_use', 'in_app_browser',
                  'image_generation', 'apps', 'plugins', 'multi_agent', 'tool_suggest')


def log(*parts):
    print(time.strftime('%Y-%m-%d %H:%M:%S'), *parts, flush=True)


def api(path: str, token: str, body: dict) -> dict:
    request = urllib.request.Request(MANAGER_URL + path, data=json.dumps(body).encode(), method='POST',
                                     headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read() or b'{}')


def claude_command(binary: str, job: dict, mcp_config: str) -> list[str]:
    command = [binary, '-p', job['prompt'],
               '--tools', '',                       # nenhuma ferramenta interna (Bash, Read, Write, Web...)
               '--allowedTools', 'mcp__whatsapp',   # só as ferramentas do MCP do painel
               '--strict-mcp-config', '--mcp-config', mcp_config,
               '--permission-mode', 'dontAsk',      # o que não for permitido é negado, sem perguntar
               '--no-session-persistence', '--output-format', 'json']
    if job.get('model'):
        command += ['--model', job['model']]
    return command


def codex_command(binary: str, job: dict, output_file: str) -> list[str]:
    command = [binary, 'exec', '--skip-git-repo-check', '--ephemeral', '--ignore-user-config', '--ignore-rules',
               '-s', 'read-only', '-o', output_file,
               '-c', 'approval_policy="never"', '-c', 'web_search="disabled"',
               '-c', f'mcp_servers.whatsapp.url="{MANAGER_URL}/mcp"',
               '-c', 'mcp_servers.whatsapp.bearer_token_env_var="WHATSAPP_AGENT_TOKEN"']
    for feature in CODEX_DISABLED:
        command += ['--disable', feature]
    if job.get('model'):
        command += ['-m', job['model']]
    return command + [job['prompt']]


def run_job(job: dict, token: str, binaries: dict) -> tuple[bool, str]:
    work = Path(tempfile.mkdtemp(prefix='wa-assistant-'))
    try:
        os.chmod(work, 0o700)
        env = dict(os.environ)
        if job['runner'] == 'claude_cli':
            config = work / 'mcp.json'
            fd = os.open(config, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'w') as handle:
                json.dump({'mcpServers': {'whatsapp': {'type': 'http', 'url': MANAGER_URL + '/mcp', 'headers': {'Authorization': 'Bearer ' + token}}}}, handle)
            command = claude_command(binaries['claude_cli'], job, str(config))
        else:
            output_file = work / 'last.txt'
            env['WHATSAPP_AGENT_TOKEN'] = token
            command = codex_command(binaries['codex_cli'], job, str(output_file))
        result = subprocess.run(command, cwd=work, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=TIMEOUT)
        if job['runner'] == 'claude_cli':
            try:
                data = json.loads(result.stdout or '{}')
                return (result.returncode == 0 and not data.get('is_error')), str(data.get('result') or result.stderr)[-3000:]
            except json.JSONDecodeError:
                return False, (result.stderr or result.stdout)[-3000:]
        text = output_file.read_text() if output_file.exists() else ''
        return result.returncode == 0, (text or result.stderr)[-3000:]
    except subprocess.TimeoutExpired:
        return False, f'tempo esgotado ({TIMEOUT}s)'
    except OSError as error:
        return False, f'falha ao executar: {error}'
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main() -> int:
    if not TOKEN_FILE.exists() or TOKEN_FILE.stat().st_mode & 0o077:
        log('token ausente ou com permissão aberta (use chmod 600):', TOKEN_FILE)
        return 2
    token = TOKEN_FILE.read_text().strip()
    wanted = [r.strip() for r in os.environ.get('ASSISTANT_RUNNERS', 'claude_cli,codex_cli').split(',') if r.strip()]
    binaries = {'claude_cli': os.environ.get('CLAUDE_BIN') or shutil.which('claude'), 'codex_cli': os.environ.get('CODEX_BIN') or shutil.which('codex')}
    runners = [r for r in wanted if binaries.get(r)]
    log('executor iniciado:', ', '.join(f'{r}={binaries[r]}' for r in runners) or 'nenhum CLI encontrado')
    while True:
        for runner in runners:
            try:
                job = api('/api/assistant/jobs/claim', token, {'runner': runner}).get('job')
            except (urllib.error.URLError, OSError, ValueError) as error:
                log('painel indisponível:', error)
                break
            if not job:
                continue
            log('tarefa', job['id'], runner, job['chat_jid'])
            ok, output = run_job(job, token, binaries)
            log('concluída' if ok else 'falhou', job['id'], output[-200:].replace('\n', ' '))
            try:
                api(f"/api/assistant/jobs/{job['id']}/finish", token, {'ok': ok, 'output': output})
            except (urllib.error.URLError, OSError, ValueError) as error:
                log('não consegui registrar o resultado:', error)
        time.sleep(3)


if __name__ == '__main__':
    sys.exit(main())
