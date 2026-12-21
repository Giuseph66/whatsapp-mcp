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
SCOPES = ('read', 'send', 'transcribe', 'full', 'read_send')
SEND_SCOPES = ('send', 'read_send')
LABELS = {
    'read': 'Ler mensagens, mídias e dados da conversa e transcrever áudios',
    'send': 'Enviar mensagens e arquivos',
    'transcribe': 'Transcrever áudios',
    'full': 'Contexto completo: ler tudo e transcrever áudios',
    'read_send': 'Ler a conversa, transcrever áudios e enviar mensagens e arquivos',
}
DEFAULTS = {
    'notify_desktop': True, 'urgency': 'critical', 'auto_send': True, 'expire_minutes': 30, 'cooldown_minutes': 10, 'max_pending': 5,
    # Regras do envio automático: fora delas, o envio fica pendente de aprovação humana.
    'auto_max_chars': 500, 'auto_max_per_hour': 0, 'auto_block_links': True, 'auto_block_groups': True, 'auto_suspicious_hours': 24,
    # Anexos também saem sem aprovação individual quando a conversa tem envio autorizado (send_auto).
    'auto_media': False,
    # Uma notificação por agente, atualizada no lugar, com o botão de pânico.
    'notify_activity': True,
    # Notificação do celular mostra o pedido (agente, conversa, texto) e traz Aprovar/Recusar.
    'push_details': True,
    # Uma notificação por envio pendente, com os botões Enviar / Recusar.
    'notify_sends': True,
}
LIMITS = {'expire_minutes': (1, 1440), 'cooldown_minutes': (0, 1440), 'max_pending': (1, 50), 'auto_max_chars': (1, 4096), 'auto_max_per_hour': (0, 120), 'auto_suspicious_hours': (0, 720)}
LINK = re.compile(r'(https?://|www\.|\b[a-z0-9-]{2,}\.(com|net|org|br|io|me|ly|co|app|xyz|info|link|site|online|gg|to)\b|wa\.me/)', re.IGNORECASE)
# Ignore only the exact HTTPS origin. Scan the remaining text for other links.
DEMO_ORIGIN = re.compile(
    r'(?<![\w@./-])https://demo\.neurelix\.com\.br(?=$|[\s/?#)\]}>!,;]|\.(?=\s|$))',
    re.IGNORECASE | re.ASCII,
)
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
    if scope in SEND_SCOPES:
        return (read if scope == 'read_send' else ()) + SEND + (('send_auto',) if auto_send else ())
    return read + TRANSCRIBE


def label(scope: str, auto_send: bool) -> str:
    if scope in SEND_SCOPES:
        return LABELS[scope] + (' sem aprovação a cada envio' if auto_send else ' (cada envio ainda exige aprovação no painel)')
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
            limits = LIMITS[name]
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
    if re.fullmatch(r'55[0-9]{2}9[6-9][0-9]{7}', digits):
        candidates.append(digits[:4] + digits[5:])
    elif re.fullmatch(r'55[0-9]{2}[6-9][0-9]{7}', digits):
        candidates.append(digits[:4] + '9' + digits[4:])
    return candidates


def chat_candidates(messages_db: Path, chat: str) -> list[str]:
    """JIDs que representam o mesmo destinatário, começando pelo formato informado."""
    if not isinstance(chat, str) or len(chat) > 120:
        raise ValueError('Conversa inválida')
    chat = chat.strip()
    if PHONE.fullmatch(chat):
        digits = re.sub(r'\D', '', chat)
        if not 8 <= len(digits) <= 15:
            raise ValueError('Número inválido')
        chat = digits + '@s.whatsapp.net'
    elif not JID.fullmatch(chat):
        raise ValueError('Informe o JID ou o número de telefone da conversa')
    user, server = chat.split('@')
    if server not in ('s.whatsapp.net', 'lid') or not user.isdecimal():
        return [chat]
    try:
        with closing(sqlite3.connect(messages_db.with_name('whatsapp.db').resolve().as_uri() + '?mode=ro', uri=True)) as wa:
            digits = user
            if server == 'lid':
                phone = wa.execute('SELECT pn FROM whatsmeow_lid_map WHERE lid = ?', (user,)).fetchone()
                if not phone or not re.fullmatch(r'[0-9]{8,15}', phone[0]):
                    return [chat]
                digits = phone[0]
            phones = _phone_candidates(digits)
            placeholders = ','.join('?' for _ in phones)
            lids = {pn: lid.split('@')[0].split(':')[0] + '@lid' for pn, lid in wa.execute(
                'SELECT pn, lid FROM whatsmeow_lid_map WHERE pn IN (' + placeholders + ')', phones
            )}
    except sqlite3.Error:
        return [chat]
    if len(set(lids.values())) > 1:
        phones = [digits]
    return list(dict.fromkeys([chat] + [pn + '@s.whatsapp.net' for pn in phones] + [lids[pn] for pn in phones if pn in lids]))


def resolve_chat(messages_db: Path, chat: str, *, allow_new_phone: bool = False) -> tuple[str, str]:
    """Resolve uma conversa local ou, quando permitido, um novo destinatário por telefone."""
    candidates = chat_candidates(messages_db, chat)
    with closing(sqlite3.connect(messages_db.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        placeholders = ','.join('?' for _ in candidates)
        row = db.execute('SELECT jid, name FROM chats WHERE jid IN (' + placeholders + ') ORDER BY last_message_time DESC, jid LIMIT 1', candidates).fetchone()
    if row:
        return row[0], row[1] or ''
    if allow_new_phone and re.fullmatch(r'[1-9][0-9]{7,14}@s\.whatsapp\.net', candidates[0]):
        return candidates[0], ''
    raise ValueError('Conversa não encontrada')


def expire(store, minutes: int) -> int:
    with store.connect() as db:
        return db.execute(f"UPDATE access_requests SET status = 'expired', decided_at = {NOW}, decided_via = 'timeout' WHERE status = 'pending' AND created_at < strftime('%Y-%m-%dT%H:%M:%fZ', 'now', ?)", (f'-{int(minutes)} minutes',)).rowcount


def create(store, messages_db: Path, agent_id: str, chat: str, scope: str, reason: str = '', *, direct_send: bool | None = None) -> dict:
    if scope == 'leitura+envio':
        scope = 'read_send'
    if scope not in SCOPES:
        raise ValueError('Escopo inválido: use ' + ', '.join(SCOPES))
    if not isinstance(reason, str) or len(reason) > 500:
        raise ValueError('Motivo inválido (máximo 500 caracteres)')
    if direct_send is not None and type(direct_send) is not bool:
        raise ValueError('direct_send deve ser verdadeiro ou falso')
    settings = get_settings(store)
    direct_send = scope in SEND_SCOPES and (settings['auto_send'] if direct_send is None else direct_send)
    jid, _ = resolve_chat(messages_db, chat, allow_new_phone=scope != 'transcribe')
    candidates = chat_candidates(messages_db, jid)
    placeholders = ','.join('?' for _ in candidates)
    wanted = set(permissions_for(scope, jid, direct_send))
    expire(store, settings['expire_minutes'])
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('SELECT 1 FROM agents WHERE id = ? AND active = 1', (agent_id,)).fetchone():
            raise PermissionError('Acesso não autorizado')
        for candidate in candidates:
            have = {row[0] for row in db.execute('SELECT permission FROM agent_permissions WHERE agent_id = ? AND chat_jid = ?', (agent_id, candidate))}
            if 'read_messages' in have:
                have.add('transcribe_audio')
            if wanted <= have:
                return {'status': 'approved', 'chat_jid': candidate, 'scope': scope, 'direct_send': direct_send, 'message': 'Acesso já concedido.'}
        existing = db.execute("SELECT id, chat_jid FROM access_requests WHERE agent_id = ? AND scope = ? AND status = 'pending' AND direct_send = ? AND chat_jid IN (" + placeholders + ") ORDER BY created_at LIMIT 1", (agent_id, scope, direct_send, *candidates)).fetchone()
        if existing:
            return {'request_id': existing[0], 'status': 'pending', 'chat_jid': existing[1], 'scope': scope, 'direct_send': direct_send, 'message': 'Pedido já aguarda decisão do usuário.'}
        if settings['cooldown_minutes'] and db.execute("SELECT 1 FROM access_requests WHERE agent_id = ? AND scope = ? AND status = 'rejected' AND decided_at > strftime('%Y-%m-%dT%H:%M:%fZ', 'now', ?) AND chat_jid IN (" + placeholders + ")", (agent_id, scope, f"-{settings['cooldown_minutes']} minutes", *candidates)).fetchone():
            return {'status': 'rejected', 'chat_jid': jid, 'scope': scope, 'message': 'Pedido recusado recentemente; aguarde antes de pedir de novo.'}
        db.execute(f"UPDATE access_requests SET status = 'expired', decided_at = {NOW}, decided_via = 'system' WHERE agent_id = ? AND scope = ? AND status = 'pending' AND chat_jid IN ({placeholders})", (agent_id, scope, *candidates))
        if db.execute("SELECT COUNT(*) FROM access_requests WHERE agent_id = ? AND status = 'pending'", (agent_id,)).fetchone()[0] >= settings['max_pending']:
            raise PermissionError('Limite de pedidos pendentes atingido')
        request_id = str(uuid.uuid4())
        db.execute("INSERT INTO access_requests (id, agent_id, chat_jid, scope, reason, status, direct_send) VALUES (?, ?, ?, ?, ?, 'pending', ?)", (request_id, agent_id, jid, scope, reason.strip(), direct_send))
        db.execute("INSERT INTO audit_events (actor, action, target, permission, chat_jid, status) VALUES (?, 'access.request', ?, ?, ?, 'success')", (agent_id, request_id, scope, jid))
    return {'request_id': request_id, 'status': 'pending', 'chat_jid': jid, 'scope': scope, 'direct_send': direct_send, 'message': 'Pedido enviado ao usuário; nenhuma permissão foi concedida ainda.'}


def decide(store, request_id: str, approve: bool, via: str) -> tuple[int, str]:
    settings = get_settings(store)
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("SELECT agent_id, chat_jid, scope, status, direct_send, created_at < strftime('%Y-%m-%dT%H:%M:%fZ', 'now', ?) FROM access_requests WHERE id = ?", (f"-{settings['expire_minutes']} minutes", request_id)).fetchone()
        if not row or row[3] != 'pending':
            return 409, 'Pedido não está pendente.'
        agent, jid, scope, _, direct_send, stale = row
        if stale:
            db.execute(f"UPDATE access_requests SET status = 'expired', decided_at = {NOW}, decided_via = 'timeout' WHERE id = ?", (request_id,))
            return 409, 'Pedido expirado.'
        if approve and not db.execute('SELECT 1 FROM agents WHERE id = ? AND active = 1', (agent,)).fetchone():
            approve = False
            via = 'system'
        final = 'approved' if approve else 'rejected'
        if approve:
            for permission in permissions_for(scope, jid, bool(direct_send)):
                db.execute('INSERT OR IGNORE INTO agent_permissions VALUES (?, ?, ?)', (agent, permission, jid))
                db.execute("INSERT INTO audit_events (actor, action, target, permission, chat_jid, status) VALUES (?, 'agent.grant', ?, ?, ?, 'success')", (via, agent, permission, jid))
        db.execute(f'UPDATE access_requests SET status = ?, decided_via = ?, decided_at = {NOW} WHERE id = ?', (final, via, request_id))
        db.execute("INSERT INTO audit_events (actor, action, target, permission, chat_jid, status) VALUES (?, ?, ?, ?, ?, 'success')", (via, 'access.' + ('approve' if approve else 'reject'), request_id, scope, jid))
    return 200, final


def status_for(store, agent_id: str, request_id: str) -> dict:
    with store.connect() as db:
        db.row_factory = sqlite3.Row
        row = db.execute('SELECT id AS request_id, chat_jid, scope, status, created_at, decided_at, direct_send FROM access_requests WHERE id = ? AND agent_id = ?', (request_id, agent_id)).fetchone()
    if not row:
        raise ValueError('Pedido não encontrado')
    return {**dict(row), 'direct_send': bool(row['direct_send'])}


def list_requests(store, messages_db: Path, limit: int = 100) -> list[dict]:
    settings = get_settings(store)
    expire(store, settings['expire_minutes'])
    with store.connect() as db:
        db.row_factory = sqlite3.Row
        rows = [dict(row) for row in db.execute('SELECT r.id, r.agent_id, a.name AS agent_name, r.chat_jid, r.scope, r.reason, r.status, r.decided_via, r.created_at, r.decided_at, r.direct_send FROM access_requests r JOIN agents a ON a.id = r.agent_id ORDER BY r.status = \'pending\' DESC, r.created_at DESC LIMIT ?', (limit,))]
    names = chat_names(messages_db, {row['chat_jid'] for row in rows})
    for row in rows:
        row['chat_name'] = names.get(row['chat_jid'], '')
        row['direct_send'] = bool(row['direct_send'])
        row['label'] = label(row['scope'], row['direct_send'])
        row['permissions'] = list(permissions_for(row['scope'], row['chat_jid'], row['direct_send']))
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

    async def decide_send(self, title: str, body: str, urgency: str, timeout: float) -> str | None:
        """Notificação de envio pendente com Enviar / Recusar. Devolve 'approve', 'reject' ou None."""
        try:
            process = await asyncio.create_subprocess_exec(
                'notify-send', '--app-name=WhatsApp MCP', '--icon=mail-send', f'--urgency={urgency}',
                '--action=approve=Enviar', '--action=reject=Recusar', title, body,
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
        return answer if answer in ('approve', 'reject') else None

    async def show(self, title: str, body: str, replace_id: int | None, on_id, actions: tuple = ('block=Pausar agente',)) -> str | None:
        """Mostra/atualiza a notificação de atividade (mesmo ID); devolve a ação clicada ou None ao fechar."""
        args = ['notify-send', '--app-name=WhatsApp MCP', '--icon=mail-send', '--urgency=normal', '--print-id']
        if replace_id:
            args.append(f'--replace-id={int(replace_id)}')
        args += [f'--action={action}' for action in actions] + [title, body]
        try:
            process = await asyncio.create_subprocess_exec(*args, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        except OSError:
            return None
        try:
            first = (await process.stdout.readline()).decode(errors='replace').strip()
            if first.isdigit():
                on_id(int(first))
            answer = (await process.stdout.readline()).decode(errors='replace').strip()
            await process.wait()
            return answer or None
        except asyncio.CancelledError:
            with suppress(ProcessLookupError):
                process.kill()
            with suppress(Exception):
                await process.wait()
            raise


def recent_send_count(db, agent_id: str, chat_jids: list[str]) -> int:
    placeholders = ','.join('?' for _ in chat_jids)
    return db.execute(f"""SELECT COUNT(*) FROM send_requests WHERE agent_id = ? AND chat_jid IN ({placeholders})
        AND status IN ('sending', 'sent', 'unknown')
        AND updated_at > strftime('%Y-%m-%dT%H:%M:%fZ', 'now', '-1 hour')""", (agent_id, *chat_jids)).fetchone()[0]


def auto_block_reason(store, messages_db: Path, agent_id: str, chat_jid: str, body: str, media_kind: str | None) -> str | None:
    """Regras do envio automático. Devolve o motivo para exigir aprovação humana, ou None se pode sair."""
    import injection
    settings = get_settings(store)
    if media_kind and not settings['auto_media']:
        return 'anexos exigem aprovação (configuração)'
    if settings['auto_block_groups'] and chat_jid.endswith('@g.us'):
        return 'envio automático desativado em grupos'
    if len(body) > settings['auto_max_chars']:
        return f"texto acima de {settings['auto_max_chars']} caracteres"
    if settings['auto_block_links'] and LINK.search(DEMO_ORIGIN.sub(' ', body)):
        return 'mensagens com link exigem aprovação'
    chat_jids = chat_candidates(messages_db, chat_jid)
    if settings['auto_max_per_hour']:
        with store.connect() as db:
            if recent_send_count(db, agent_id, chat_jids) >= settings['auto_max_per_hour']:
                return f"limite de {settings['auto_max_per_hour']} envios automáticos por hora nesta conversa"
    if settings['auto_suspicious_hours']:
        flags = sorted({flag for jid in chat_jids for flag in injection.chat_flags(messages_db, jid, settings['auto_suspicious_hours'])})
        if flags:
            return 'mensagem suspeita recebida nesta conversa (' + ', '.join(flags) + ')'
    return None


def panic(store, agent_id: str, via: str) -> dict:
    """Botão de pânico: pausa o agente (token para de funcionar, permissões preservadas) e recusa pendências.
    Reversível em Agentes → Reativar acesso, sem trocar o token."""
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('SELECT 1 FROM agents WHERE id = ?', (agent_id,)).fetchone():
            raise ValueError('Agente não encontrado')
        paused = db.execute('UPDATE agents SET paused = 1 WHERE id = ? AND paused = 0', (agent_id,)).rowcount
        sends = db.execute(f"UPDATE send_requests SET status = 'rejected', updated_at = {NOW} WHERE agent_id = ? AND status = 'pending'", (agent_id,)).rowcount
        requests = db.execute(f"UPDATE access_requests SET status = 'rejected', decided_via = ?, decided_at = {NOW} WHERE agent_id = ? AND status = 'pending'", (via, agent_id)).rowcount
        db.execute("INSERT INTO audit_events (actor, action, target, status) VALUES (?, 'agent.panic', ?, 'success')", (via, agent_id))
    return {'paused': bool(paused), 'rejected_sends': sends, 'rejected_requests': requests}


def notification_text(row: dict) -> tuple[str, str]:
    """Monta o texto a partir do banco; o motivo do agente é escapado, truncado e rotulado."""
    chat = row['chat_name'] or row['chat_jid']
    title = f"{row['agent_name']} pede acesso: {chat}"[:120]
    reason = ' '.join(row['reason'].split())[:200]
    lines = [f"Conversa: {html.escape(chat)} ({html.escape(row['chat_jid'])})", f"Acesso: {html.escape(label(row['scope'], row['direct_send']))}"]
    if reason:
        lines.append(f'Motivo segundo o agente: «{html.escape(reason)}»')
    return title, '\n'.join(lines)


async def worker(store, messages_db: Path, notifier=None, interval: float = 2.0) -> None:
    """Expira pedidos antigos e notifica os novos. Reinício reenvia notificações pendentes."""
    notifier = notifier or DesktopNotifier()
    tasks: dict[str, asyncio.Task] = {}
    send_tasks: dict[str, asyncio.Task] = {}
    notified_sends: set[str] = set()
    activity = Activity(store, messages_db, notifier)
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
                activity.tick(settings['notify_activity'] and notifier.available())
                # envios pendentes: fila com UMA notificação Enviar / Recusar por vez (a mais antiga),
                # para não inundar a tela; ao responder ou fechar, aparece a próxima.
                sends = pending_sends(store, messages_db)
                for request_id in [key for key, task in send_tasks.items() if task.done() or key not in sends]:
                    send_tasks.pop(request_id).cancel()
                if not send_tasks and settings['notify_desktop'] and settings['notify_sends'] and hasattr(notifier, 'decide_send') and notifier.available():
                    queue = [row for request_id, row in sends.items() if request_id not in notified_sends]
                    if queue:
                        row = dict(queue[0], queued=len(queue) - 1)
                        notified_sends.add(row['id'])  # uma vez por processo; reinício notifica de novo
                        send_tasks[row['id']] = asyncio.create_task(_notify_send(store, messages_db, notifier, row, settings))
            await asyncio.sleep(interval)
    finally:
        for task in [*tasks.values(), *send_tasks.values()]:
            task.cancel()
        await asyncio.gather(*tasks.values(), *send_tasks.values(), return_exceptions=True)
        await activity.close()


class Activity:
    """Uma notificação por agente, substituída no lugar (mesmo ID), resumindo envios automáticos
    e pendências, com o botão de pânico. Evita uma notificação por mensagem."""

    def __init__(self, store, messages_db: Path, notifier):
        self.store, self.messages_db, self.notifier = store, messages_db, notifier
        self.state: dict[str, dict] = {}
        with store.connect() as db:
            self.last_audit = db.execute('SELECT COALESCE(MAX(id), 0) FROM audit_events').fetchone()[0]

    def tick(self, enabled: bool) -> None:
        with self.store.connect() as db:
            names = dict(db.execute('SELECT id, name FROM agents'))
            events = db.execute("SELECT e.id, e.actor, r.chat_jid, r.body FROM audit_events e JOIN send_requests r ON r.id = e.target WHERE e.id > ? AND e.action = 'send.approve' ORDER BY e.id", (self.last_audit,)).fetchall()
            pending = dict(db.execute("SELECT agent_id, COUNT(*) FROM send_requests WHERE status = 'pending' AND agent_id IS NOT NULL GROUP BY agent_id"))
        if events:
            self.last_audit = events[-1][0]
        changed = set()
        for _, actor, jid, body in events:
            if actor in names:  # aprovado pelo próprio agente = envio automático
                entry = self.entry(actor)
                entry['sent'] += 1
                entry['last'] = (jid, body)
                changed.add(actor)
        for agent, count in pending.items():
            entry = self.entry(agent)
            if count > entry['pending']:
                changed.add(agent)
            entry['pending'] = count
        for agent, entry in self.state.items():
            if agent not in pending:
                entry['pending'] = 0
        if enabled:
            for agent in changed:
                self.show(agent, names.get(agent, 'Agente'))

    def entry(self, agent: str) -> dict:
        return self.state.setdefault(agent, {'sent': 0, 'pending': 0, 'last': None, 'id': None, 'task': None})

    def show(self, agent: str, name: str, final: bool = False) -> None:
        entry = self.entry(agent)
        if entry['task'] and not entry['task'].done() and entry['task'] is not asyncio.current_task():
            entry['task'].cancel()  # um único processo escutando o botão por agente
        if final:
            title, body = f'{name} pausado', 'Acesso suspenso e pendências recusadas. Para liberar de novo: Agentes → Reativar acesso.'
        else:
            title = f"{name}: {entry['sent']} envio(s) automático(s)" if entry['sent'] else f'{name}: envios aguardando aprovação'
            lines = []
            if entry['last']:
                jid, text = entry['last']
                chat = chat_names(self.messages_db, {jid}).get(jid) or jid
                lines.append(f"Último → {html.escape(chat)}: «{html.escape(' '.join(text.split())[:80])}»")
            if entry['pending']:
                lines.append(f"{entry['pending']} envio(s) aguardando aprovação no painel")
            body = '\n'.join(lines) or 'Sem detalhes.'
        entry['task'] = asyncio.create_task(self.run(agent, name, title, body, () if final else ('block=Pausar agente',)))

    async def run(self, agent: str, name: str, title: str, body: str, actions: tuple) -> None:
        entry = self.entry(agent)
        answer = await self.notifier.show(title, body, entry['id'], lambda nid: entry.update(id=nid), actions)
        if answer == 'block':
            await asyncio.to_thread(panic, self.store, agent, 'notification')
            entry.update(sent=0, pending=0, last=None)
            self.show(agent, name, final=True)
        elif actions:
            entry.update(sent=0, last=None)  # notificação fechada: próxima contagem recomeça

    async def close(self) -> None:
        tasks = [entry['task'] for entry in self.state.values() if entry['task']]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def _notify(store, notifier, row: dict, settings: dict) -> None:
    title, body = notification_text(row)
    with suppress(asyncio.TimeoutError):
        answer = await notifier.ask(title, body, settings['urgency'], settings['expire_minutes'] * 60)
        if answer in ('yes', 'no'):
            await asyncio.to_thread(decide, store, row['id'], answer == 'yes', 'notification')


MEDIA_LABELS = {'image': 'imagem', 'video': 'vídeo', 'audio': 'áudio', 'document': 'documento'}


def pending_sends(store, messages_db: Path) -> dict[str, dict]:
    """Envios de agentes aguardando aprovação humana."""
    with store.connect() as db:
        rows = db.execute("SELECT r.id, a.name, r.chat_jid, r.body, r.media_name, r.media_kind FROM send_requests r JOIN agents a ON a.id = r.agent_id WHERE r.status = 'pending' ORDER BY r.created_at").fetchall()
    names = chat_names(messages_db, {row[2] for row in rows}) if rows else {}
    return {row[0]: {'id': row[0], 'agent_name': row[1], 'chat_jid': row[2], 'chat_name': names.get(row[2], ''), 'body': row[3] or '', 'media_name': row[4], 'media_kind': row[5]} for row in rows}


def send_notification_text(row: dict) -> tuple[str, str]:
    """Mostra o que será enviado e para quem; texto do agente escapado e truncado (a notificação aceita marcação)."""
    chat = row['chat_name'] or row['chat_jid']
    title = f"{row['agent_name']} quer enviar para {chat}"[:100] + (f" (+{row['queued']} na fila)" if row.get('queued') else '')
    lines = [f"Para: {html.escape(chat)} ({html.escape(row['chat_jid'])})"]
    text = ' '.join(row['body'].split())
    lines.append(f'Mensagem: «{html.escape(text[:300])}{"…" if len(text) > 300 else ""}»' if text else 'Mensagem: (sem texto)')
    if row['media_kind']:
        lines.append(f"Anexo: {html.escape(row['media_name'] or 'arquivo')} ({MEDIA_LABELS.get(row['media_kind'], row['media_kind'])})")
    return title, '\n'.join(lines)


async def _notify_send(store, messages_db: Path, notifier, row: dict, settings: dict) -> None:
    import sending  # import tardio: sending não depende deste módulo
    title, body = send_notification_text(row)
    with suppress(asyncio.TimeoutError):
        answer = await notifier.decide_send(title, body, settings['urgency'], settings['expire_minutes'] * 60)
        if answer in ('approve', 'reject'):
            # mesmo caminho do botão do painel: revalida permissões e registra na auditoria
            await sending.execute(store, row['id'], answer, lambda *args: sending.bridge_send(messages_db.parent, *args), actor='notification')
