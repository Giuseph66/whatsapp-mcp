"""Notificações Web Push locais; somente endpoints FCM do Chrome Android."""
import asyncio
import base64
import fcntl
import json
import os
import re
import sqlite3
from contextlib import closing, suppress
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pywebpush import WebPushException, webpush
from requests import RequestException


def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode()


def public_key(store: Path) -> str:
    path = store / 'push-vapid.pem'
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'r+b') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        data = f.read()
        if not data:
            key = ec.generate_private_key(ec.SECP256R1())
            data = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
            f.write(data)
            f.flush()
        key = serialization.load_pem_private_key(data, password=None)
    return _b64(key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))


def database(store: Path):
    path = store / 'push.db'
    if not path.exists():
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        except FileExistsError:
            pass
    db = sqlite3.connect(path, timeout=5)
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('CREATE TABLE IF NOT EXISTS subscriptions (endpoint TEXT PRIMARY KEY, value TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS delivered (endpoint TEXT NOT NULL REFERENCES subscriptions(endpoint) ON DELETE CASCADE, event TEXT NOT NULL, PRIMARY KEY(endpoint, event))')
    db.commit()
    return db


def validate_subscription(data):
    if not isinstance(data, dict) or not isinstance(data.get('keys'), dict):
        raise ValueError('Inscrição inválida')
    endpoint = data.get('endpoint')
    if not isinstance(endpoint, str) or len(endpoint) > 2048:
        raise ValueError('Endereço inválido')
    url = urlsplit(endpoint)
    if (url.scheme != 'https' or url.netloc != 'fcm.googleapis.com' or
            not url.path.startswith('/fcm/send/') or url.query or url.fragment):
        raise ValueError('Serviço de notificações não suportado')
    keys = data['keys']
    for name, size in (('p256dh', 65), ('auth', 16)):
        value = keys.get(name)
        if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', value):
            raise ValueError('Chave inválida')
        try:
            decoded = base64.urlsafe_b64decode(value + '=' * (-len(value) % 4))
        except ValueError:
            raise ValueError('Chave inválida') from None
        if len(decoded) != size:
            raise ValueError('Chave inválida')
        if name == 'p256dh':
            ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), decoded)
    return {'endpoint': endpoint, 'keys': {'p256dh': keys['p256dh'], 'auth': keys['auth']}}


def subscribe(store: Path, data):
    data = validate_subscription(data)
    with closing(database(store)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('SELECT 1 FROM subscriptions WHERE endpoint=?', (data['endpoint'],)).fetchone() and db.execute('SELECT COUNT(*) FROM subscriptions').fetchone()[0] >= 10:
            raise ValueError('Limite de dispositivos atingido')
        db.execute('INSERT INTO subscriptions VALUES (?, ?) ON CONFLICT(endpoint) DO UPDATE SET value=excluded.value', (data['endpoint'], json.dumps(data)))


def unsubscribe(store: Path, endpoint):
    if not isinstance(endpoint, str) or len(endpoint) > 2048:
        raise ValueError('Endereço inválido')
    with closing(database(store)) as db, db:
        db.execute('DELETE FROM subscriptions WHERE endpoint = ?', (endpoint,))


def notify_pending(store: Path, access):
    with access.connect() as db:
        events = [('send:' + row[0], 'Há um envio aguardando aprovação.') for row in db.execute("SELECT id FROM send_requests WHERE status='pending' LIMIT 100")]
        events += [('access:' + row[0], 'Há uma solicitação de acesso pendente.') for row in db.execute("SELECT id FROM access_requests WHERE status='pending' LIMIT 100")]
        events += [('blocked:' + str(row[0]), 'Um agente foi pausado ou bloqueado.') for row in db.execute("SELECT id FROM audit_events WHERE action IN ('agent.panic', 'agent.pause', 'agent.revoke') AND occurred_at > strftime('%Y-%m-%dT%H:%M:%fZ', 'now', '-1 day') ORDER BY id DESC LIMIT 100")]
    with closing(database(store)) as db:
        subscriptions = db.execute('SELECT endpoint, value FROM subscriptions').fetchall()
        for endpoint, value in subscriptions:
            new = [event for event, _ in events if not db.execute('SELECT 1 FROM delivered WHERE endpoint=? AND event=?', (endpoint, event)).fetchone()]
            if not new:
                continue
            # Um único push de resumo por rodada; o service worker usa a mesma tag e substitui a notificação anterior.
            payload = {'body': summary(events, new), 'tag': TAG, 'url': '/approvals'}
            with suppress(sqlite3.Error, OSError):
                payload.update(quick_payload(store, access, events, new) or {})
            try:
                webpush(json.loads(value), json.dumps(payload), vapid_private_key=str(store / 'push-vapid.pem'), vapid_claims={'sub': 'https://localhost'}, timeout=10, ttl=3600, headers=URGENT)
            except WebPushException as exc:
                if exc.response is not None and exc.response.status_code in (404, 410):
                    db.execute('DELETE FROM subscriptions WHERE endpoint=?', (endpoint,))
                    db.commit()
                continue
            except (OSError, ValueError, RequestException):
                continue
            db.executemany('INSERT OR IGNORE INTO delivered VALUES (?, ?)', [(endpoint, event) for event in new])
            db.commit()


TAG = 'whatsapp-mcp-manager'
QUICK_ACTIONS = [{'action': 'approve', 'title': 'Aprovar'}, {'action': 'reject', 'title': 'Recusar'}]


def quick_payload(store: Path, access, events, new) -> dict | None:
    """Com UM único pedido aguardando (e ainda não avisado), a notificação mostra o que é e traz Aprovar/Recusar.

    Vários pedidos: só o resumo, para não aprovar às cegas. O botão usa a sessão do painel no aparelho
    (cookie), então só quem está logado nele consegue decidir. Desligável em Configurações (push_details).
    """
    import access_requests
    pending = [event for event, _ in events if event.startswith(('send:', 'access:'))]
    if len(pending) != 1 or pending[0] not in new:
        return None
    settings = access_requests.get_settings(access)
    if not settings['push_details']:
        return None
    kind, ident = pending[0].split(':', 1)
    with access.connect() as db:
        if kind == 'access':
            row = db.execute('SELECT r.chat_jid, r.scope, a.name, r.direct_send FROM access_requests r JOIN agents a ON a.id = r.agent_id WHERE r.id = ? AND r.status = \'pending\'', (ident,)).fetchone()
        else:
            row = db.execute('SELECT s.chat_jid, s.body, a.name, s.media_name FROM send_requests s LEFT JOIN agents a ON a.id = s.agent_id WHERE s.id = ? AND s.status = \'pending\'', (ident,)).fetchone()
    if not row:
        return None
    chat = access_requests.chat_names(store / 'messages.db', {row[0]}).get(row[0]) or row[0].split('@')[0]
    if kind == 'access':
        title = f'{row[2]} pede acesso'[:80]
        body = f'{chat[:80]}: {access_requests.label(row[1], bool(row[3]))}'
    else:
        text = ' '.join((row[1] or '').split())
        title = f'{row[2] or "Agente"} quer enviar'[:80]
        body = f'Para {chat}: ' + (f'«{text[:110]}{"…" if len(text) > 110 else ""}»' if text else f'anexo {row[3] or ""}'.strip())
    return {'title': title, 'body': body[:200], 'actions': QUICK_ACTIONS, 'quick': {'kind': kind, 'id': ident}}
# Urgency: high vira prioridade alta no FCM; sem isso o Android segura o aviso (Doze) até o aparelho acordar,
# por exemplo ao abrir o app. Aprovações precisam chegar com o app fechado e a tela apagada.
URGENT = {'Urgency': 'high'}


def send_now(store: Path, body: str, tag: str = 'whatsapp-mcp-assistant', url: str = '/chats') -> int:
    """Push imediato para todos os dispositivos inscritos; devolve quantos receberam.
    Mesma tag sempre: a notificação nova substitui a anterior no celular."""
    if not (store / 'push-vapid.pem').exists():
        return 0
    delivered = 0
    with closing(database(store)) as db:
        for endpoint, value in db.execute('SELECT endpoint, value FROM subscriptions').fetchall():
            try:
                webpush(json.loads(value), json.dumps({'body': body[:200], 'tag': tag, 'url': url}), vapid_private_key=str(store / 'push-vapid.pem'), vapid_claims={'sub': 'https://localhost'}, timeout=10, ttl=3600, headers=URGENT)
                delivered += 1
            except WebPushException as exc:
                if exc.response is not None and exc.response.status_code in (404, 410):
                    db.execute('DELETE FROM subscriptions WHERE endpoint=?', (endpoint,))
                    db.commit()
            except (OSError, ValueError, RequestException):
                continue
    return delivered


def _count(n: int, one: str, many: str) -> str:
    return f'{n} {one if n == 1 else many}'


def summary(events, new) -> str:
    """Resumo sem conteúdo de conversas: totais pendentes e aviso de pausa recente."""
    sends = sum(1 for event, _ in events if event.startswith('send:'))
    requests = sum(1 for event, _ in events if event.startswith('access:'))
    items = ([_count(sends, 'envio', 'envios')] if sends else []) + ([_count(requests, 'pedido de acesso', 'pedidos de acesso')] if requests else [])
    parts = [' e '.join(items) + ' aguardando aprovação.'] if items else []
    if any(event.startswith('blocked:') for event in new):
        parts.append('Um agente foi pausado ou bloqueado.')
    return ' '.join(parts) or 'Há uma atualização no painel.'


async def worker(store: Path, access):
    while True:
        with suppress(sqlite3.Error, OSError):
            await asyncio.to_thread(notify_pending, store, access)
        await asyncio.sleep(10)
