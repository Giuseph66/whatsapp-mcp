"""Envios programados e recorrentes (uma vez, todo dia, dias úteis, toda semana, todo mês).

Criados pelo dono no painel (enviam direto, como o envio manual) ou por agentes via MCP (seguem as
permissões e regras do agente: com send_auto saem sozinhos, senão ficam aguardando aprovação).
Horários guardados em UTC; a recorrência é calculada no fuso de quem programou (tz_offset em minutos).
"""
import asyncio
import calendar
import sqlite3
import uuid
from contextlib import closing, suppress
from datetime import datetime, timedelta, timezone
from pathlib import Path

import access_requests
import sending
from access import JID

RECURRENCES = {'once': 'Uma vez', 'daily': 'Todo dia', 'weekdays': 'Dias úteis (seg a sex)', 'weekly': 'Toda semana', 'monthly': 'Todo mês'}
MAX_ACTIVE = 200
NOW = "strftime('%Y-%m-%dT%H:%M:%fZ', 'now')"


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')


def parse_time(value: str) -> datetime:
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError('Data/hora inválida')
    try:
        moment = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError as error:
        raise ValueError('Data/hora inválida (use ISO 8601 com fuso, ex.: 2026-11-28T15:30:00-04:00)') from error
    if moment.tzinfo is None:
        raise ValueError('Informe o fuso horário na data/hora (ex.: -04:00)')
    return moment.astimezone(timezone.utc)


def advance(moment: datetime, recurrence: str, tz_offset: int) -> datetime | None:
    """Próxima ocorrência depois de `moment`, preservando o horário local de quem programou."""
    if recurrence == 'once':
        return None
    local = moment + timedelta(minutes=tz_offset)
    if recurrence == 'daily':
        local += timedelta(days=1)
    elif recurrence == 'weekdays':
        local += timedelta(days=1)
        while local.weekday() >= 5:
            local += timedelta(days=1)
    elif recurrence == 'weekly':
        local += timedelta(days=7)
    else:  # monthly: mesmo dia (ou o último dia do mês, se não existir)
        year, month = (local.year + 1, 1) if local.month == 12 else (local.year, local.month + 1)
        local = local.replace(year=year, month=month, day=min(local.day, calendar.monthrange(year, month)[1]))
    return local - timedelta(minutes=tz_offset)


def create(store, messages_db: Path, chat_jid: str, body: str, first_run: str, recurrence: str = 'once', tz_offset: int = 0,
           end_after: int | None = None, agent_id: str | None = None) -> dict:
    if not agent_id and (not isinstance(chat_jid, str) or not JID.fullmatch(chat_jid)):
        raise ValueError('Conversa inválida')
    if not isinstance(body, str) or not body.strip() or len(body) > 4096:
        raise ValueError('Mensagem vazia ou longa demais (máximo 4096 caracteres)')
    if recurrence not in RECURRENCES:
        raise ValueError('Repetição inválida')
    if type(tz_offset) is not int or not -840 <= tz_offset <= 840:
        raise ValueError('Fuso inválido')
    if end_after is not None and (type(end_after) is not int or not 1 <= end_after <= 1000):
        raise ValueError('Quantidade de repetições inválida')
    moment = parse_time(first_run)
    now = datetime.now(timezone.utc)
    if moment < now - timedelta(minutes=1):
        raise ValueError('Escolha um horário no futuro')
    if moment > now + timedelta(days=366):
        raise ValueError('Horário muito distante (máximo 1 ano)')
    if agent_id:
        chat_jid, _ = access_requests.resolve_chat(messages_db, chat_jid)
        candidates = access_requests.chat_candidates(messages_db, chat_jid)
    else:
        with closing(sqlite3.connect(messages_db.resolve().as_uri() + '?mode=ro', uri=True)) as db:
            if not db.execute('SELECT 1 FROM chats WHERE jid = ?', (chat_jid,)).fetchone():
                raise ValueError('Conversa não encontrada')
    schedule_id = str(uuid.uuid4())
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        if agent_id and not send_grant(db, agent_id, candidates):
            raise PermissionError('Acesso não autorizado: o agente não pode enviar nesta conversa')
        if db.execute("SELECT COUNT(*) FROM scheduled_messages WHERE status IN ('active', 'paused')").fetchone()[0] >= MAX_ACTIVE:
            raise ValueError(f'Limite de {MAX_ACTIVE} envios programados atingido')
        db.execute("INSERT INTO scheduled_messages (id, chat_jid, body, recurrence, next_run_at, tz_offset, end_after, status, agent_id) VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?)",
                   (schedule_id, chat_jid, body.strip(), recurrence, _iso(moment), tz_offset, end_after, agent_id))
        db.execute("INSERT INTO audit_events (actor, action, target, chat_jid, status) VALUES (?, 'schedule.create', ?, ?, 'success')", (agent_id or 'admin', schedule_id, chat_jid))
    return get(store, schedule_id)


def send_grant(db, agent_id: str, candidates: list[str]) -> tuple[str, bool] | None:
    placeholders = ','.join('?' for _ in candidates)
    return db.execute(f"""SELECT p.chat_jid, EXISTS (
        SELECT 1 FROM agent_permissions auto WHERE auto.agent_id = p.agent_id
        AND auto.chat_jid = p.chat_jid AND auto.permission = 'send_auto')
        FROM agents a JOIN agent_permissions p ON p.agent_id = a.id
        WHERE a.id = ? AND a.active = 1 AND a.paused = 0
        AND p.permission = 'send_text' AND p.chat_jid IN ({placeholders})
        ORDER BY 2 DESC, p.chat_jid LIMIT 1""", (agent_id, *candidates)).fetchone()


def get(store, schedule_id: str) -> dict | None:
    with store.connect() as db:
        db.row_factory = sqlite3.Row
        row = db.execute('SELECT * FROM scheduled_messages WHERE id = ?', (schedule_id,)).fetchone()
    return dict(row) if row else None


def list_all(store, messages_db: Path, agent_id: str | None = None) -> list[dict]:
    with store.connect() as db:
        db.row_factory = sqlite3.Row
        query = "SELECT s.*, a.name AS agent_name FROM scheduled_messages s LEFT JOIN agents a ON a.id = s.agent_id"
        params = ()
        if agent_id:
            query += ' WHERE s.agent_id = ?'
            params = (agent_id,)
        rows = [dict(r) for r in db.execute(query + " ORDER BY s.status = 'finished', s.next_run_at IS NULL, s.next_run_at, s.created_at DESC LIMIT 300", params)]
    names = {}
    with suppress(sqlite3.Error), closing(sqlite3.connect(messages_db.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        jids = {r['chat_jid'] for r in rows}
        if jids:
            names = dict(db.execute('SELECT jid, name FROM chats WHERE jid IN (' + ','.join('?' for _ in jids) + ')', list(jids)).fetchall())
    for row in rows:
        row['chat_name'] = names.get(row['chat_jid']) or ''
        row['recurrence_label'] = RECURRENCES[row['recurrence']]
    return rows


def set_status(store, schedule_id: str, action: str, agent_id: str | None = None) -> dict | None:
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT status, agent_id, next_run_at, recurrence, tz_offset FROM scheduled_messages WHERE id = ?', (schedule_id,)).fetchone()
        if not row or (agent_id and row[1] != agent_id):
            raise ValueError('Envio programado não encontrado')
        status, _, next_run, recurrence, offset = row
        if action == 'delete':
            db.execute('DELETE FROM scheduled_messages WHERE id = ?', (schedule_id,))
        elif action == 'pause' and status == 'active':
            db.execute("UPDATE scheduled_messages SET status = 'paused' WHERE id = ?", (schedule_id,))
        elif action == 'resume' and status == 'paused':
            # retomar não dispara o atrasado: pula para a próxima ocorrência futura
            moment = datetime.fromisoformat(next_run.replace('Z', '+00:00')) if next_run else None
            now = datetime.now(timezone.utc)
            while moment and moment < now:
                moment = advance(moment, recurrence, offset)
            if moment is None:
                moment = now + timedelta(minutes=1)
            db.execute("UPDATE scheduled_messages SET status = 'active', next_run_at = ? WHERE id = ?", (_iso(moment), schedule_id))
        elif action not in ('pause', 'resume'):
            raise ValueError('Ação inválida')
        db.execute("INSERT INTO audit_events (actor, action, target, status) VALUES (?, ?, ?, 'success')", (agent_id or 'admin', 'schedule.' + action, schedule_id))
    return None if action == 'delete' else get(store, schedule_id)


async def deliver(store, messages_db: Path, schedule: dict, sender) -> str:
    """Cria o pedido de envio e executa pelo caminho normal. Devolve o estado para exibir."""
    request_id = str(uuid.uuid4())
    agent, jid, body = schedule['agent_id'], schedule['chat_jid'], schedule['body']
    candidates = access_requests.chat_candidates(messages_db, jid) if agent else []
    with store.connect() as db:
        if agent:
            db.execute('BEGIN IMMEDIATE')
            grant = send_grant(db, agent, candidates)
            if not grant:
                return 'erro: o agente não possui mais permissão de envio'
            jid, direct = grant
        db.execute("INSERT INTO send_requests (id, agent_id, chat_jid, body, status) VALUES (?, ?, ?, ?, 'pending')", (request_id, agent, jid, body))
    if not agent:
        code, final = await sending.execute(store, request_id, 'approve', sender, actor='schedule')
        return final if code == 200 else 'erro: ' + final
    if not direct:
        return 'aguardando aprovação'
    reason = await asyncio.to_thread(access_requests.auto_block_reason, store, messages_db, agent, jid, body, None)
    if reason:
        return 'aguardando aprovação: ' + reason
    code, final = await sending.execute(store, request_id, 'approve', sender, actor=agent, require_auto=True)
    return final if code == 200 else 'aguardando aprovação: ' + final


async def run_due(store, messages_db: Path, sender=None) -> int:
    sender = sender or (lambda *args: sending.bridge_send(messages_db.parent, *args))
    now = datetime.now(timezone.utc)
    with store.connect() as db:
        db.row_factory = sqlite3.Row
        due = [dict(r) for r in db.execute("SELECT * FROM scheduled_messages WHERE status = 'active' AND next_run_at <= ? ORDER BY next_run_at LIMIT 20", (_iso(now),))]
    for schedule in due:
        # Reserva antes de enviar: se o processo cair no meio, não reenvia (sem repetição automática).
        moment = datetime.fromisoformat(schedule['next_run_at'].replace('Z', '+00:00'))
        following = advance(moment, schedule['recurrence'], schedule['tz_offset'])
        while following and following <= now:  # servidor ficou fora: pula ocorrências perdidas
            following = advance(following, schedule['recurrence'], schedule['tz_offset'])
        runs = schedule['run_count'] + 1
        finished = following is None or (schedule['end_after'] and runs >= schedule['end_after'])
        with store.connect() as db:
            claimed = db.execute(f"UPDATE scheduled_messages SET next_run_at = ?, run_count = ?, status = ?, last_run_at = {NOW}, last_status = 'enviando' WHERE id = ? AND status = 'active' AND next_run_at = ?",
                                 (None if finished else _iso(following), runs, 'finished' if finished else 'active', schedule['id'], schedule['next_run_at'])).rowcount
        if not claimed:
            continue
        try:
            result = await deliver(store, messages_db, schedule, sender)
        except (OSError, ValueError, sqlite3.Error) as error:
            result = 'erro: ' + str(error)[:200]
        with store.connect() as db:
            db.execute('UPDATE scheduled_messages SET last_status = ? WHERE id = ?', (result[:300], schedule['id']))
            db.execute("INSERT INTO audit_events (actor, action, target, chat_jid, status) VALUES ('schedule', 'schedule.run', ?, ?, ?)", (schedule['id'], schedule['chat_jid'], result[:100]))
    return len(due)


async def send_now(store, messages_db: Path, schedule_id: str, sender=None) -> str:
    schedule = get(store, schedule_id)
    if not schedule:
        raise ValueError('Envio programado não encontrado')
    sender = sender or (lambda *args: sending.bridge_send(messages_db.parent, *args))
    result = await deliver(store, messages_db, schedule, sender)
    with store.connect() as db:
        db.execute(f'UPDATE scheduled_messages SET last_run_at = {NOW}, last_status = ? WHERE id = ?', (result[:300], schedule_id))
    return result


async def worker(store, messages_db: Path, interval: float = 15.0) -> None:
    while True:
        with suppress(sqlite3.Error, OSError):
            await run_due(store, messages_db)
        await asyncio.sleep(interval)
