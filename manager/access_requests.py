"""Pedidos de acesso por conversa feitos por agentes, com notificação configurável.

O agente pede um escopo (ler, enviar, transcrever ou contexto completo) para uma conversa;
o usuário aprova uma vez, pelo painel ou pela notificação da área de trabalho, e o pacote de
permissões é concedido àquela conversa até ser revogado.
"""
import asyncio
import html
import re
import shutil
import sqlite3
import uuid
from contextlib import closing, suppress
from pathlib import Path

from access import JID

READ = ('read_chats', 'read_messages', 'read_media', 'read_contacts')
SEND = ('send_text', 'send_image', 'send_audio', 'send_video', 'send_document')
TRANSCRIBE = ('transcribe_audio',)
SCOPES = ('read', 'send', 'transcribe', 'full')
LABELS = {
    'read': 'Ler mensagens, mídias e dados da conversa',
    'send': 'Enviar mensagens e arquivos',
    'transcribe': 'Transcrever áudios',
    'full': 'Contexto completo: ler tudo e transcrever áudios',
}
DEFAULTS = {'notify_desktop': True, 'urgency': 'critical', 'auto_send': True, 'expire_minutes': 30, 'cooldown_minutes': 10, 'max_pending': 5}
PHONE = re.compile(r'^\+?[0-9 ()\-.]{8,25}$')
NOW = "strftime('%Y-%m-%dT%H:%M:%fZ', 'now')"


def permissions_for(scope: str, chat_jid: str, auto_send: bool) -> tuple[str, ...]:
    if scope not in SCOPES:
        raise ValueError('Escopo inválido')
    read = READ + (('read_groups',) if chat_jid.endswith('@g.us') else ())
    if scope == 'read':
        return read
    if scope == 'transcribe':
        return TRANSCRIBE
    if scope == 'send':
        return SEND + (('send_auto',) if auto_send else ())
    return read + TRANSCRIBE


def label(scope: str, auto_send: bool) -> str:
    if scope == 'send':
        return LABELS['send'] + (' sem aprovação a cada envio' if auto_send else ' (cada envio ainda exige aprovação no painel)')
    return LABELS[scope]


def get_settings(store) -> dict:
    result = dict(DEFAULTS)
    with store.connect() as db:
        rows = db.execute("SELECT key, value FROM settings WHERE key LIKE 'access.%'").fetchall()
    for key, value in rows:
        name = key[len('access.'):]
        if name not in DEFAULTS:
            continue
        default = DEFAULTS[name]
        if isinstance(default, bool):
            result[name] = value == '1'
        elif isinstance(default, int):
            with suppress(ValueError):
                result[name] = int(value)
        else:
            result[name] = value
    return result


def save_settings(store, data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValueError('Configuração inválida')
    values = {}
    for name, value in data.items():
        if name not in DEFAULTS:
            raise ValueError('Configuração desconhecida')
        default = DEFAULTS[name]
        if isinstance(default, bool):
            if not isinstance(value, bool):
                raise ValueError('Valor inválido')
            values[name] = '1' if value else '0'
        elif isinstance(default, int):
            limits = {'expire_minutes': (1, 1440), 'cooldown_minutes': (0, 1440), 'max_pending': (1, 50)}[name]
            if type(value) is not int or not limits[0] <= value <= limits[1]:
                raise ValueError('Valor fora do intervalo')
            values[name] = str(value)
        else:
            if value not in ('critical', 'normal', 'low'):
                raise ValueError('Urgência inválida')
            values[name] = value
    with store.connect() as db:
        for name, value in values.items():
            db.execute('INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value', ('access.' + name, value))
        db.execute("INSERT INTO audit_events (actor, action, target, status) VALUES ('admin', 'access.settings', ?, 'success')", (','.join(sorted(values)),))
    return get_settings(store)


def _phone_candidates(digits: str) -> list[str]:
    candidates = [digits]
    # Brasil: contas antigas usam o número sem o nono dígito, novas com ele.
    if digits.startswith('55') and len(digits) == 13 and digits[4] == '9':
        candidates.append(digits[:4] + digits[5:])
    elif digits.startswith('55') and len(digits) == 12:
        candidates.append(digits[:4] + '9' + digits[4:])
    return candidates


def resolve_chat(messages_db: Path, chat: str) -> tuple[str, str]:
    """Aceita JID ou número de telefone e devolve (jid, nome) da conversa como armazenada."""
    if not isinstance(chat, str) or len(chat) > 120:
        raise ValueError('Conversa inválida')
    chat = chat.strip()
    if JID.fullmatch(chat):
        candidates = [chat]
    elif PHONE.fullmatch(chat):
        digits = re.sub(r'\D', '', chat)
        if not 8 <= len(digits) <= 15:
            raise ValueError('Número inválido')
        candidates = [d + '@s.whatsapp.net' for d in _phone_candidates(digits)]
        with suppress(sqlite3.Error), closing(sqlite3.connect(messages_db.parent.joinpath('whatsapp.db').resolve().as_uri() + '?mode=ro', uri=True)) as wa:
            for d in _phone_candidates(digits):
                row = wa.execute('SELECT lid FROM whatsmeow_lid_map WHERE pn = ?', (d,)).fetchone()
                if row:
                    candidates.append(row[0].split('@')[0].split(':')[0] + '@lid')
    else:
        raise ValueError('Informe o JID ou o número de telefone da conversa')
    with closing(sqlite3.connect(messages_db.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        placeholders = ','.join('?' for _ in candidates)
        row = db.execute('SELECT jid, name FROM chats WHERE jid IN (' + placeholders + ') ORDER BY last_message_time DESC LIMIT 1', candidates).fetchone()
    if not row:
        raise ValueError('Conversa não encontrada')
    return row[0], row[1] or ''


def expire(store, minutes: int) -> int:
    with store.connect() as db:
        return db.execute(f"UPDATE access_requests SET status = 'expired', decided_at = {NOW}, decided_via = 'timeout' WHERE status = 'pending' AND created_at < strftime('%Y-%m-%dT%H:%M:%fZ', 'now', ?)", (f'-{int(minutes)} minutes',)).rowcount


def create(store, messages_db: Path, agent_id: str, chat: str, scope: str, reason: str = '') -> dict:
    if scope not in SCOPES:
        raise ValueError('Escopo inválido: use read, send, transcribe ou full')
    if not isinstance(reason, str) or len(reason) > 500:
        raise ValueError('Motivo inválido (máximo 500 caracteres)')
    settings = get_settings(store)
    jid, _ = resolve_chat(messages_db, chat)
    wanted = permissions_for(scope, jid, settings['auto_send'])
    expire(store, settings['expire_minutes'])
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('SELECT 1 FROM agents WHERE id = ? AND active = 1', (agent_id,)).fetchone():
            raise PermissionError('Acesso não autorizado')
        have = {row[0] for row in db.execute('SELECT permission FROM agent_permissions WHERE agent_id = ? AND chat_jid = ?', (agent_id, jid))}
        if set(wanted) <= have:
            return {'status': 'approved', 'chat_jid': jid, 'scope': scope, 'message': 'Acesso já concedido.'}
        existing = db.execute("SELECT id FROM access_requests WHERE agent_id = ? AND chat_jid = ? AND scope = ? AND status = 'pending'", (agent_id, jid, scope)).fetchone()
        if existing:
            return {'request_id': existing[0], 'status': 'pending', 'chat_jid': jid, 'scope': scope, 'message': 'Pedido já aguarda decisão do usuário.'}
        if settings['cooldown_minutes'] and db.execute("SELECT 1 FROM access_requests WHERE agent_id = ? AND chat_jid = ? AND scope = ? AND status = 'rejected' AND decided_at > strftime('%Y-%m-%dT%H:%M:%fZ', 'now', ?)", (agent_id, jid, scope, f"-{settings['cooldown_minutes']} minutes")).fetchone():
            return {'status': 'rejected', 'chat_jid': jid, 'scope': scope, 'message': 'Pedido recusado recentemente; aguarde antes de pedir de novo.'}
        if db.execute("SELECT COUNT(*) FROM access_requests WHERE agent_id = ? AND status = 'pending'", (agent_id,)).fetchone()[0] >= settings['max_pending']:
            raise PermissionError('Limite de pedidos pendentes atingido')
        request_id = str(uuid.uuid4())
        db.execute("INSERT INTO access_requests (id, agent_id, chat_jid, scope, reason, status) VALUES (?, ?, ?, ?, ?, 'pending')", (request_id, agent_id, jid, scope, reason.strip()))
        db.execute("INSERT INTO audit_events (actor, action, target, permission, chat_jid, status) VALUES (?, 'access.request', ?, ?, ?, 'success')", (agent_id, request_id, scope, jid))
    return {'request_id': request_id, 'status': 'pending', 'chat_jid': jid, 'scope': scope, 'message': 'Pedido enviado ao usuário; nenhuma permissão foi concedida ainda.'}


def decide(store, request_id: str, approve: bool, via: str) -> tuple[int, str]:
    settings = get_settings(store)
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("SELECT agent_id, chat_jid, scope, status, created_at < strftime('%Y-%m-%dT%H:%M:%fZ', 'now', ?) FROM access_requests WHERE id = ?", (f"-{settings['expire_minutes']} minutes", request_id)).fetchone()
        if not row or row[3] != 'pending':
            return 409, 'Pedido não está pendente.'
        agent, jid, scope, _, stale = row
        if stale:
            db.execute(f"UPDATE access_requests SET status = 'expired', decided_at = {NOW}, decided_via = 'timeout' WHERE id = ?", (request_id,))
            return 409, 'Pedido expirado.'
        if approve and not db.execute('SELECT 1 FROM agents WHERE id = ? AND active = 1', (agent,)).fetchone():
            approve = False
            via = 'system'
        final = 'approved' if approve else 'rejected'
        if approve:
            for permission in permissions_for(scope, jid, settings['auto_send']):
                db.execute('INSERT OR IGNORE INTO agent_permissions VALUES (?, ?, ?)', (agent, permission, jid))
                db.execute("INSERT INTO audit_events (actor, action, target, permission, chat_jid, status) VALUES (?, 'agent.grant', ?, ?, ?, 'success')", (via, agent, permission, jid))
        db.execute(f'UPDATE access_requests SET status = ?, decided_via = ?, decided_at = {NOW} WHERE id = ?', (final, via, request_id))
        db.execute("INSERT INTO audit_events (actor, action, target, permission, chat_jid, status) VALUES (?, ?, ?, ?, ?, 'success')", (via, 'access.' + ('approve' if approve else 'reject'), request_id, scope, jid))
    return 200, final


def status_for(store, agent_id: str, request_id: str) -> dict:
    with store.connect() as db:
        row = db.execute('SELECT id, chat_jid, scope, status, created_at, decided_at FROM access_requests WHERE id = ? AND agent_id = ?', (request_id, agent_id)).fetchone()
    if not row:
        raise ValueError('Pedido não encontrado')
    return dict(zip(('request_id', 'chat_jid', 'scope', 'status', 'created_at', 'decided_at'), row))


def list_requests(store, messages_db: Path, limit: int = 100) -> list[dict]:
    settings = get_settings(store)
    expire(store, settings['expire_minutes'])
    with store.connect() as db:
        db.row_factory = sqlite3.Row
        rows = [dict(row) for row in db.execute('SELECT r.id, r.agent_id, a.name AS agent_name, r.chat_jid, r.scope, r.reason, r.status, r.decided_via, r.created_at, r.decided_at FROM access_requests r JOIN agents a ON a.id = r.agent_id ORDER BY r.status = \'pending\' DESC, r.created_at DESC LIMIT ?', (limit,))]
    names = chat_names(messages_db, {row['chat_jid'] for row in rows})
    for row in rows:
        row['chat_name'] = names.get(row['chat_jid'], '')
        row['label'] = label(row['scope'], settings['auto_send'])
        row['permissions'] = list(permissions_for(row['scope'], row['chat_jid'], settings['auto_send']))
    return rows


def chat_names(messages_db: Path, jids: set[str]) -> dict:
    if not jids:
        return {}
    with suppress(sqlite3.Error), closing(sqlite3.connect(messages_db.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        return {jid: name or '' for jid, name in db.execute('SELECT jid, name FROM chats WHERE jid IN (' + ','.join('?' for _ in jids) + ')', list(jids))}
    return {}


class DesktopNotifier:
    """Notificação com botões Sim/Não via notify-send (libnotify). Sem D-Bus, devolve None."""

    def available(self) -> bool:
        return shutil.which('notify-send') is not None

    async def ask(self, title: str, body: str, urgency: str, timeout: float) -> str | None:
        try:
            process = await asyncio.create_subprocess_exec(
                'notify-send', '--app-name=WhatsApp MCP', '--icon=dialog-password', f'--urgency={urgency}',
                '--action=yes=Sim, autorizar', '--action=no=Não', title, body,
                stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        except OSError:
            return None
        try:
            out, _ = await asyncio.wait_for(process.communicate(), timeout)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            with suppress(ProcessLookupError):
                process.kill()
            with suppress(Exception):
                await process.wait()
            raise
        answer = out.decode(errors='replace').strip()
        return answer if answer in ('yes', 'no') else None


def notification_text(row: dict, auto_send: bool) -> tuple[str, str]:
    """Monta o texto a partir do banco; o motivo do agente é escapado, truncado e rotulado."""
    chat = row['chat_name'] or row['chat_jid']
    title = f"{row['agent_name']} pede acesso: {chat}"[:120]
    reason = ' '.join(row['reason'].split())[:200]
    lines = [f"Conversa: {html.escape(chat)} ({html.escape(row['chat_jid'])})", f"Acesso: {html.escape(label(row['scope'], auto_send))}"]
    if reason:
        lines.append(f'Motivo segundo o agente: «{html.escape(reason)}»')
    return title, '\n'.join(lines)


async def worker(store, messages_db: Path, notifier=None, interval: float = 2.0) -> None:
    """Expira pedidos antigos e notifica os novos. Reinício reenvia notificações pendentes."""
    notifier = notifier or DesktopNotifier()
    tasks: dict[str, asyncio.Task] = {}
    with suppress(sqlite3.Error), store.connect() as db:
        db.execute("UPDATE access_requests SET notified_at = NULL WHERE status = 'pending'")
    try:
        while True:
            with suppress(sqlite3.Error, OSError):
                settings = get_settings(store)
                expire(store, settings['expire_minutes'])
                for request_id in [key for key, task in tasks.items() if task.done()]:
                    tasks.pop(request_id)
                with store.connect() as db:
                    pending = {row[0] for row in db.execute("SELECT id FROM access_requests WHERE status = 'pending'")}
                for request_id in [key for key in tasks if key not in pending]:
                    tasks.pop(request_id).cancel()
                if settings['notify_desktop'] and notifier.available():
                    for row in [row for row in list_requests(store, messages_db) if row['status'] == 'pending' and row['id'] not in tasks]:
                        with store.connect() as db:
                            claimed = db.execute(f"UPDATE access_requests SET notified_at = {NOW} WHERE id = ? AND notified_at IS NULL", (row['id'],)).rowcount
                        if claimed:
                            tasks[row['id']] = asyncio.create_task(_notify(store, notifier, row, settings))
            await asyncio.sleep(interval)
    finally:
        for task in tasks.values():
            task.cancel()
        await asyncio.gather(*tasks.values(), return_exceptions=True)


async def _notify(store, notifier, row: dict, settings: dict) -> None:
    title, body = notification_text(row, settings['auto_send'])
    with suppress(asyncio.TimeoutError):
        answer = await notifier.ask(title, body, settings['urgency'], settings['expire_minutes'] * 60)
        if answer in ('yes', 'no'):
            await asyncio.to_thread(decide, store, row['id'], answer == 'yes', 'notification')
