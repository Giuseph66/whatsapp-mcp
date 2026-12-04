"""Execução compartilhada de envios: aprovação no painel e envio automático por conversa."""
import asyncio
import sqlite3
from contextlib import suppress
from pathlib import Path
from typing import Awaitable, Callable

import httpx

from access_requests import chat_candidates, recent_send_count, resolve_chat
import outbound

MEDIA_PERMISSION = {'image': 'send_image', 'video': 'send_video', 'audio': 'send_audio', 'document': 'send_document'}
FAILURE_MESSAGES = {
    'recipient_not_registered': 'O WhatsApp informou que esse número não está cadastrado. Confira o DDI e o número.',
    'recipient_lookup_failed': 'Não foi possível confirmar o destinatário no WhatsApp. Confira o DDI e o número.',
}
Sender = Callable[..., Awaitable]


class RecipientRejected(ValueError):
    """A ponte recusou o destinatário antes de tentar entregar a mensagem."""


async def bridge_send(store_dir: Path, jid: str, body: str, media_path: str | None = None) -> tuple[bool, str | None]:
    token = (store_dir / '.bridge-token').read_text().strip()
    # Autorizações e auditoria usam o JID concedido. O bridge recebe o JID
    # da conversa sincronizada quando o WhatsApp já registrou a outra forma.
    with suppress(ValueError, sqlite3.Error):
        jid, _ = resolve_chat(store_dir / 'messages.db', jid)
    async with httpx.AsyncClient(trust_env=False, timeout=65) as client:
        result = await client.post('http://127.0.0.1:8080/api/send', headers={'Authorization': f'Bearer {token}'}, json={'recipient': jid, 'message': body, 'media_path': media_path or ''})
        if result.status_code == 422:
            error = result.json()
            reason = error.get('error_code') if isinstance(error, dict) else None
            if isinstance(reason, str) and reason in FAILURE_MESSAGES:
                raise RecipientRejected(reason)
        result.raise_for_status()
        data = result.json()
        message_id = data.get('message_id')
        return data.get('success') is True, message_id if isinstance(message_id, str) else None


async def execute(store, request_id: str, action: str, sender: Sender, actor: str = 'admin', require_auto: bool = False) -> tuple[int, str]:
    """Aprova/rejeita uma solicitação pendente. Revalida a permissão do agente dentro da transação.

    require_auto: envio sem aprovação individual; exige também a permissão send_auto da conversa.
    Falhas de comunicação viram 'unknown' e nunca são repetidas automaticamente.
    """
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT agent_id, chat_jid, body, status, media_path, media_name, media_sha256, media_kind FROM send_requests WHERE id = ?', (request_id,)).fetchone()
        if not row or row[3] != 'pending':
            return 409, 'Solicitação não está pendente.'
        agent, jid, body, _, media_path, media_name, media_sha, media_kind = row
        if action == 'reject':
            db.execute("UPDATE send_requests SET status = 'rejected', updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id = ?", (request_id,))
            db.execute("INSERT INTO audit_events (actor, action, target, chat_jid, status) VALUES (?, 'send.reject', ?, ?, 'success')", (actor, request_id, jid))
            return 200, 'rejected'
        if agent:
            needed = [MEDIA_PERMISSION.get(media_kind, 'send_text')] + (['send_auto'] if require_auto else [])
            for permission in needed:
                allowed = db.execute("SELECT 1 FROM agents a JOIN agent_permissions p ON p.agent_id = a.id WHERE a.id = ? AND a.active = 1 AND p.permission = ? AND p.chat_jid = ?", (agent, permission, jid)).fetchone()
                if not allowed:
                    return 403, 'O agente não possui mais permissão.'
            if require_auto:
                # Dentro da transação IMMEDIATE: chamadas paralelas não furam a pausa nem o limite por hora.
                if not db.execute('SELECT 1 FROM agents WHERE id = ? AND paused = 0', (agent,)).fetchone():
                    return 403, 'Agente pausado.'
                row = db.execute("SELECT value FROM settings WHERE key = 'access.auto_max_per_hour'").fetchone()
                limit = int(row[0]) if row and row[0].isdigit() else 0  # 0 = sem limite
                if limit:
                    candidates = chat_candidates(store.path.with_name('messages.db'), jid)
                    if recent_send_count(db, agent, candidates) >= limit:
                        return 429, f'limite de {limit} envios automáticos por hora nesta conversa'
        elif require_auto:
            return 403, 'Envio automático exige agente.'
        db.execute("UPDATE send_requests SET status = 'sending', updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id = ?", (request_id,))
        db.execute("INSERT INTO audit_events (actor, action, target, chat_jid, status) VALUES (?, 'send.approve', ?, ?, 'success')", (actor, request_id, jid))
    message_id = failure_reason = None
    try:
        if media_path:
            checked_path = await asyncio.to_thread(outbound.verify_snapshot, media_path, media_sha)
            result = await sender(jid, body, checked_path)
        else:
            result = await sender(jid, body)
        success, message_id = result if isinstance(result, tuple) else (result, None)
        final = 'sent' if success else 'unknown'
    except RecipientRejected as exc:
        final, failure_reason = 'rejected', str(exc)
    except (OSError, httpx.HTTPError, ValueError):
        final = 'unknown'
    with store.connect() as db:
        db.execute("UPDATE send_requests SET status = ?, message_id = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id = ? AND status = 'sending'", (final, message_id, request_id))
        db.execute("INSERT INTO audit_events (actor, action, target, chat_jid, status) VALUES ('system', 'send.result', ?, ?, ?)", (request_id, jid, failure_reason or final))
        if final == 'sent' and message_id and media_kind == 'audio':
            # áudio gerado a partir de texto: o próprio texto é a transcrição; ninguém precisa retranscrever
            transcript = db.execute('SELECT transcript FROM send_requests WHERE id = ?', (request_id,)).fetchone()[0]
            if transcript:
                db.execute("INSERT INTO transcriptions (chat_jid, message_id, status, text, model) VALUES (?, ?, 'done', ?, 'texto-de-origem') ON CONFLICT(chat_jid, message_id) DO UPDATE SET status = 'done', text = excluded.text, model = excluded.model, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')", (jid, message_id, transcript))
    return 200, final


def failure_message(store, request_id: str) -> str | None:
    with store.connect() as db:
        row = db.execute("SELECT status FROM audit_events WHERE target = ? AND action = 'send.result' ORDER BY id DESC LIMIT 1", (request_id,)).fetchone()
    return FAILURE_MESSAGES.get(row[0]) if row else None
