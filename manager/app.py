"""Painel local inicial. Não expõe o servidor MCP original."""
import hmac
import json
from datetime import date
import asyncio
import hashlib
import os
import stat
import shutil
import io
import secrets
import sqlite3
import time
import uuid
from contextlib import closing, asynccontextmanager, suppress
from collections import deque
from pathlib import Path

import httpx
import qrcode
import qrcode.image.svg

from access import AccessStore
from catalog import Catalog
from media import MediaService, make_media_endpoint
import outbound
import transcriptions
import secure_mcp
import sending
import access_requests
import push
import personality
import assistant
import schedules
import login_lock
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import FileResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Route, Mount

ROOT = Path(__file__).resolve().parents[1]
STORE = Path(os.environ.get('MANAGER_DATA_DIR', ROOT / 'whatsapp-bridge' / 'store'))
STATIC = Path(__file__).parent / 'static'
PORT = int(os.environ.get('MANAGER_PORT', '8765'))
ORIGIN = f'http://127.0.0.1:{PORT}'
USERNAME = os.environ.get('MANAGER_USERNAME', 'admin').strip().lower()
PASSWORD = os.environ.get('MANAGER_PASSWORD', '')
SESSION_LIFETIME = 30 * 24 * 3600
if len(PASSWORD) < 24:
    raise RuntimeError('Defina MANAGER_PASSWORD com pelo menos 24 caracteres aleatórios.')
failures: list[float] = []
mcp_calls_by_agent: dict[str, deque[float]] = {}
started_at = time.monotonic()
last_cpu: tuple[int, int] | None = None


def session_hash(token: str) -> str:
    return hmac.new(PASSWORD.encode(), token.encode(), hashlib.sha256).hexdigest()


def authenticated(request: Request) -> bool:
    token = request.cookies.get('manager_session', '')
    if not token or len(token) > 256:
        return False
    with agent_store().connect() as db:
        return bool(db.execute('SELECT 1 FROM admin_sessions WHERE token_hash = ? AND expires_at > ?', (session_hash(token), int(time.time()))).fetchone())


async def page(request: Request) -> Response:
    return FileResponse(STATIC / ('index.html' if authenticated(request) else 'login.html'))


async def static(request: Request) -> Response:
    name = request.path_params['name']
    if name not in ('app.css', 'app.js', 'drawer.css', 'drawer.js', 'login.css', 'login.js', 'media.js', 'theme.js', 'catalog.js', 'access.js', 'overview.js', 'views.css', 'views.js', 'pwa.js', 'manifest.webmanifest', 'icon-192.png', 'icon-512.png', 'icon-maskable-192.png', 'icon-maskable-512.png', 'apple-touch-icon.png', 'favicon-32.png', 'badge-96.png', 'personality.js', 'takeover.js', 'schedules.js', 'chatroute.js'):
        return Response(status_code=404)
    return FileResponse(STATIC / name, media_type='application/manifest+json' if name.endswith('.webmanifest') else None)


async def assistant_endpoint(request: Request) -> Response:
    """Configuração do assistente (a chave de API nunca é devolvida) e conversas assumidas."""
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    store = agent_store()
    if request.method == 'GET':
        return JSONResponse({'settings': assistant.get_settings(store), 'active': assistant.list_active(store)})
    if request.headers.get('origin') != ORIGIN:
        return JSONResponse({'error': 'Origem inválida'}, status_code=403)
    try:
        if int(request.headers.get('content-length', '0')) > 4000:
            raise ValueError('Dados inválidos')
        return JSONResponse({'settings': assistant.save_settings(store, await request.json())})
    except (ValueError, json.JSONDecodeError) as error:
        return JSONResponse({'error': str(error) or 'Dados inválidos'}, status_code=400)


async def assistant_chat_endpoint(request: Request) -> Response:
    """Agente assume / devolve / recebe instruções de uma conversa."""
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    store = agent_store()
    if request.method == 'GET':
        jid = request.query_params.get('chat_jid', '')
        return JSONResponse({'takeover': assistant.get_takeover(store, jid) if len(jid) <= 120 else None, 'configured': (lambda cfg: cfg['provider'] in assistant.CLI_RUNNERS or cfg['api_key_set'])(assistant.get_settings(store))})
    if request.headers.get('origin') != ORIGIN:
        return JSONResponse({'error': 'Origem inválida'}, status_code=403)
    try:
        if int(request.headers.get('content-length', '0')) > 6000:
            raise ValueError('Dados inválidos')
        data = await request.json()
        jid, action = data.get('chat_jid'), data.get('action')
        if action == 'start':
            takeover = await asyncio.to_thread(assistant.start, store, STORE / 'messages.db', jid, data.get('instructions', ''))
        elif action == 'stop':
            assistant.stop(store, jid)
            takeover = None
        elif action == 'instructions':
            takeover = assistant.update_instructions(store, jid, data.get('instructions', ''))
        else:
            raise ValueError('Ação inválida')
        return JSONResponse({'takeover': takeover})
    except (ValueError, AttributeError, json.JSONDecodeError) as error:
        return JSONResponse({'error': str(error) or 'Dados inválidos'}, status_code=400)


async def notes_endpoint(request: Request) -> Response:
    """Instruções do dono por contato (mini chat): texto ou áudio, lidas pelo assistente como contexto."""
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    store = agent_store()
    if request.method == 'GET':
        jid = request.query_params.get('chat_jid', '')
        return JSONResponse({'notes': assistant.list_notes(store, jid) if len(jid) <= 120 else []})
    if request.headers.get('origin') != ORIGIN:
        return JSONResponse({'error': 'Origem inválida'}, status_code=403)
    try:
        if int(request.headers.get('content-length', '0')) > 20000:
            raise ValueError('Dados inválidos')
        data = await request.json()
        return JSONResponse({'note': assistant.add_text_note(store, data.get('chat_jid'), data.get('text'))})
    except (ValueError, AttributeError, json.JSONDecodeError) as error:
        return JSONResponse({'error': str(error) or 'Dados inválidos'}, status_code=400)


async def note_audio_upload(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    if request.headers.get('origin') != ORIGIN:
        return JSONResponse({'error': 'Origem inválida'}, status_code=403)
    try:
        size = int(request.headers.get('content-length', '0'))
        if size <= 0 or size > assistant.NOTE_MAX_BYTES + 65536:
            return JSONResponse({'error': 'Áudio maior que 10 MiB'}, status_code=413)
        form = await request.form(max_files=1, max_fields=2)
        jid, upload = form.get('chat_jid'), form.get('file')
        if not isinstance(jid, str) or not upload or not hasattr(upload, 'read'):
            raise ValueError('Dados inválidos')
        content = await upload.read(assistant.NOTE_MAX_BYTES + 1)
        note = await asyncio.to_thread(assistant.add_audio_note, agent_store(), STORE, jid, content, upload.content_type or '')
        return JSONResponse({'note': note})
    except ValueError as error:
        return JSONResponse({'error': str(error) or 'Dados inválidos'}, status_code=400)


async def note_audio_file(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    found = assistant.note_audio(agent_store(), STORE, request.path_params['note_id'])
    if not found:
        return Response(status_code=404)
    return FileResponse(found[0], media_type=found[1])


async def note_delete(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    if request.headers.get('origin') != ORIGIN:
        return JSONResponse({'error': 'Origem inválida'}, status_code=403)
    if not assistant.delete_note(agent_store(), STORE, request.path_params['note_id']):
        return JSONResponse({'error': 'Instrução não encontrada'}, status_code=404)
    return Response(status_code=204)


async def schedules_endpoint(request: Request) -> Response:
    """Envios programados criados pelo dono (enviam direto, como o envio manual)."""
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    store = agent_store()
    if request.method == 'GET':
        return JSONResponse({'schedules': await asyncio.to_thread(schedules.list_all, store, STORE / 'messages.db'), 'recurrences': schedules.RECURRENCES})
    if request.headers.get('origin') != ORIGIN:
        return JSONResponse({'error': 'Origem inválida'}, status_code=403)
    try:
        if int(request.headers.get('content-length', '0')) > 12000:
            raise ValueError('Dados inválidos')
        data = await request.json()
        created = await asyncio.to_thread(schedules.create, store, STORE / 'messages.db', data.get('chat_jid'), data.get('message'), data.get('first_run_at'),
                                          data.get('recurrence', 'once'), data.get('tz_offset', 0), data.get('end_after'))
        return JSONResponse({'schedule': created})
    except (ValueError, AttributeError, json.JSONDecodeError) as error:
        return JSONResponse({'error': str(error) or 'Dados inválidos'}, status_code=400)


async def schedule_action(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    if request.headers.get('origin') != ORIGIN:
        return JSONResponse({'error': 'Origem inválida'}, status_code=403)
    schedule_id, action = request.path_params['schedule_id'], request.path_params['action']
    try:
        if action == 'run':
            return JSONResponse({'status': await schedules.send_now(agent_store(), STORE / 'messages.db', schedule_id, lambda *args: send_via_bridge(*args))})
        return JSONResponse({'schedule': schedules.set_status(agent_store(), schedule_id, action)})
    except ValueError as error:
        return JSONResponse({'error': str(error)}, status_code=400)


def _runner_token(request: Request) -> bool:
    authorization = request.headers.get('authorization', '')
    return authorization.startswith('Bearer ') and assistant.runner_agent(agent_store(), authorization[7:])


async def assistant_job_claim(request: Request) -> Response:
    """Executor no host (runner/assistant_runner.py) pega a próxima tarefa de CLI. Autentica com o token do agente assistente."""
    if not _runner_token(request):
        return JSONResponse({'error': 'Token inválido'}, status_code=401)
    try:
        if int(request.headers.get('content-length', '0')) > 500:
            raise ValueError('Dados inválidos')
        job = await asyncio.to_thread(assistant.claim_job, agent_store(), (await request.json()).get('runner'))
    except (ValueError, AttributeError, json.JSONDecodeError) as error:
        return JSONResponse({'error': str(error) or 'Dados inválidos'}, status_code=400)
    return JSONResponse({'job': job})


async def assistant_job_finish(request: Request) -> Response:
    if not _runner_token(request):
        return JSONResponse({'error': 'Token inválido'}, status_code=401)
    try:
        if int(request.headers.get('content-length', '0')) > 20000:
            raise ValueError('Dados inválidos')
        data = await request.json()
        ok = data.get('ok') is True
        done = await asyncio.to_thread(assistant.finish_job, agent_store(), request.path_params['job_id'], ok, data.get('output', ''))
    except (ValueError, AttributeError, json.JSONDecodeError) as error:
        return JSONResponse({'error': str(error) or 'Dados inválidos'}, status_code=400)
    if not done:
        return JSONResponse({'error': 'Tarefa não está em execução'}, status_code=409)
    if not ok:
        takeover = assistant.get_takeover(agent_store(), done['chat_jid'])
        if takeover:
            output = str(data.get('output', ''))[-300:]
            await assistant.notify_owner(agent_store(), STORE, takeover, assistant.contact_name(STORE / 'messages.db', done['chat_jid']), 'O executor falhou ao responder: ' + output, assistant.get_settings(agent_store()))
    return JSONResponse({'status': 'ok'})


async def personality_endpoint(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    if request.method == 'GET':
        return JSONResponse(personality.get(agent_store()))
    if request.headers.get('origin') != ORIGIN:
        return JSONResponse({'error': 'Origem inválida'}, status_code=403)
    try:
        if int(request.headers.get('content-length', '0')) > personality.MAX_CHARS * 4 + 1000:
            raise ValueError('Texto muito longo')
        data = await request.json()
        return JSONResponse(personality.save(agent_store(), data.get('text'), data.get('enabled', True)))
    except (ValueError, AttributeError, json.JSONDecodeError) as error:
        return JSONResponse({'error': str(error) or 'Dados inválidos'}, status_code=400)


async def service_worker(request: Request) -> Response:
    return FileResponse(STATIC / 'sw.js', media_type='application/javascript')


async def push_settings(request: Request) -> Response:
    if not authenticated(request):
        return Response(status_code=401)
    if request.method == 'GET':
        return JSONResponse({'public_key': push.public_key(STORE)})
    if request.headers.get('origin') != ORIGIN:
        return Response(status_code=403)
    try:
        if int(request.headers.get('content-length', '0')) > 4096:
            return Response(status_code=413)
        raw = await request.body()
        if len(raw) > 4096:
            return Response(status_code=413)
        data = json.loads(raw)
        if request.method == 'POST':
            push.subscribe(STORE, data)
        else:
            push.unsubscribe(STORE, data.get('endpoint'))
        return Response(status_code=204)
    except (ValueError, TypeError, AttributeError):
        return JSONResponse({'error': 'Inscrição inválida'}, status_code=400)


def password_digest(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode('utf-8'), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024 * 1024)


def ensure_admin() -> None:
    with agent_store().connect() as db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('SELECT 1 FROM admin_users LIMIT 1').fetchone():
            salt = secrets.token_bytes(16)
            db.execute('INSERT INTO admin_users (username, salt, password_hash) VALUES (?, ?, ?)', (USERNAME, salt, password_digest(PASSWORD, salt)))


def valid_admin(username: str, password: str) -> bool:
    if len(username) > 100 or len(password) > 256:
        return False
    username = username.strip().lower()
    ensure_admin()
    with agent_store().connect() as db:
        row = db.execute('SELECT salt, password_hash FROM admin_users WHERE username = ? COLLATE NOCASE', (username,)).fetchone()
    salt, expected = row if row else (b'\0' * 16, b'\0' * 32)
    return hmac.compare_digest(password_digest(password, salt), expected) and row is not None


async def change_password(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    if request.headers.get('origin') != ORIGIN:
        return JSONResponse({'error': 'Origem inválida'}, status_code=403)
    now = time.monotonic()
    failures[:] = [x for x in failures if now - x < 60]
    if len(failures) >= 10:
        return JSONResponse({'error': 'Aguarde um minuto e tente novamente.'}, status_code=429)
    try:
        if int(request.headers.get('content-length', '0')) > 4096:
            raise ValueError()
        body = await request.json()
        current, new = body.get('current_password'), body.get('new_password')
        if not isinstance(current, str) or not isinstance(new, str) or not 16 <= len(new) <= 256 or len(current) > 256:
            raise ValueError()
        ensure_admin()
        with agent_store().connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT username, salt, password_hash FROM admin_users LIMIT 1').fetchone()
            if not row or not hmac.compare_digest(password_digest(current, row[1]), row[2]):
                failures.append(now)
                db.execute("INSERT INTO audit_events (actor, action, status) VALUES ('admin', 'auth.change_password', 'denied')")
                return JSONResponse({'error': 'Senha atual incorreta'}, status_code=403)
            salt = secrets.token_bytes(16)
            db.execute("UPDATE admin_users SET salt = ?, password_hash = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE username = ?", (salt, password_digest(new, salt), row[0]))
            db.execute('DELETE FROM admin_sessions WHERE token_hash != ?', (session_hash(request.cookies.get('manager_session', '')),))
            db.execute("INSERT INTO audit_events (actor, action, status) VALUES ('admin', 'auth.change_password', 'success')")
        return JSONResponse({'status': 'updated'})
    except (ValueError, AttributeError):
        return JSONResponse({'error': 'A nova senha deve ter entre 16 e 256 caracteres.'}, status_code=400)


async def login(request: Request) -> Response:
    if request.headers.get('origin') != ORIGIN:
        return Response(status_code=403)
    now = time.monotonic()
    failures[:] = [x for x in failures if now - x < 60]
    if len(failures) >= 10:
        return Response('Aguarde um minuto e tente novamente.', status_code=429)
    if int(request.headers.get('content-length', '0')) > 2048:
        return Response(status_code=413)
    if login_lock.is_locked(agent_store()):
        return RedirectResponse('/?erro=bloqueado', status_code=303)  # nem verifica a senha
    form = await request.form()
    supplied = str(form.get('password', ''))
    username = str(form.get('username', 'admin'))
    valid_password = valid_admin(username, supplied)
    with agent_store().connect() as db:
        db.execute("INSERT INTO audit_events (actor, action, status) VALUES ('admin', 'auth.login', ?)", ('success' if valid_password else 'denied',))
    if not valid_password:
        failures.append(now)
        result = login_lock.register_failure(agent_store())
        return RedirectResponse('/?erro=bloqueado' if result['locked'] else f"/?erro=1&restam={result['remaining']}", status_code=303)
    login_lock.register_success(agent_store())
    token = secrets.token_urlsafe(32)
    with agent_store().connect() as db:
        db.execute('DELETE FROM admin_sessions WHERE expires_at <= ?', (int(time.time()),))
        db.execute('INSERT INTO admin_sessions (token_hash, expires_at) VALUES (?, ?)', (session_hash(token), int(time.time()) + SESSION_LIFETIME))
    response = RedirectResponse('/', status_code=303)
    response.set_cookie('manager_session', token, httponly=True, samesite='lax', secure=request.url.scheme == 'https', max_age=SESSION_LIFETIME, path='/')
    return response


async def logout(request: Request) -> Response:
    if request.headers.get('origin') != ORIGIN:
        return Response(status_code=403)
    token = request.cookies.get('manager_session', '')
    if token and len(token) <= 256:
        with agent_store().connect() as db:
            db.execute('DELETE FROM admin_sessions WHERE token_hash = ?', (session_hash(token),))
            db.execute("INSERT INTO audit_events (actor, action, status) VALUES ('admin', 'auth.logout', 'success')")
    response = RedirectResponse('/', status_code=303)
    response.delete_cookie('manager_session', path='/')
    return response


def system_metrics() -> dict:
    global last_cpu
    result = {'cpu_percent': None, 'memory_percent': None, 'storage_percent': None, 'uptime_seconds': int(time.monotonic() - started_at)}
    try:
        fields = Path('/proc/stat').read_text().splitlines()[0].split()[1:]
        values = [int(value) for value in fields]
        total, idle = sum(values), values[3] + values[4]
        if last_cpu and total > last_cpu[0]:
            result['cpu_percent'] = round(100 * (1 - (idle - last_cpu[1]) / (total - last_cpu[0])), 1)
        last_cpu = total, idle
        info = {}
        for line in Path('/proc/meminfo').read_text().splitlines():
            key, _, value = line.partition(':')
            if key in ('MemTotal', 'MemAvailable'):
                info[key] = int(value.split()[0])
        if info.get('MemTotal'):
            result['memory_percent'] = round(100 * (1 - info['MemAvailable'] / info['MemTotal']), 1)
        usage = shutil.disk_usage(STORE)
        if usage.total:
            result['storage_percent'] = round(100 * usage.used / usage.total, 1)
    except (OSError, ValueError, IndexError, KeyError):
        pass
    return result


def metrics(days: int = 7) -> dict:
    path = STORE / 'messages.db'
    if not path.is_file():
        return {'available': False}
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        total, sent, received, audio, documents, today = db.execute("SELECT COUNT(*), COALESCE(SUM(is_from_me = 1),0), COALESCE(SUM(is_from_me = 0),0), COALESCE(SUM(media_type = 'audio'),0), COALESCE(SUM(media_type = 'document'),0), COALESCE(SUM(date(timestamp, 'localtime') = date('now','localtime')),0) FROM messages").fetchone()
        chats, groups = db.execute("SELECT COUNT(*), COALESCE(SUM(jid LIKE '%@g.us'),0) FROM chats").fetchone()
        if days == 1:  # 24 h: um ponto por hora (agrupar por dia daria só 1 ou 2 barras)
            graph = db.execute("SELECT strftime('%Y-%m-%d %H:00', timestamp, 'localtime') AS bucket, COALESCE(SUM(is_from_me=0),0), COALESCE(SUM(is_from_me=1),0) FROM messages WHERE julianday(timestamp) >= julianday('now', '-1 day') GROUP BY bucket ORDER BY bucket").fetchall()
        else:  # dias civis, hoje incluído
            graph = db.execute("SELECT date(timestamp, 'localtime') AS bucket, COALESCE(SUM(is_from_me=0),0), COALESCE(SUM(is_from_me=1),0) FROM messages WHERE date(timestamp, 'localtime') >= date('now', 'localtime', ?) GROUP BY bucket ORDER BY bucket", (f'-{days - 1} days',)).fetchall()
    result = {'available': True, 'messages': total, 'sent': sent, 'received': received, 'chats': chats, 'groups': groups, 'audio': audio, 'documents': documents, 'today': today, 'contacts': None, 'graph_unit': 'hour' if days == 1 else 'day', 'graph': [{'date': day, 'received': inbound, 'sent': outbound_count} for day, inbound, outbound_count in graph]}
    contacts = STORE / 'whatsapp.db'
    if contacts.is_file():
        try:
            with closing(sqlite3.connect(contacts.resolve().as_uri() + '?mode=ro', uri=True)) as db:
                result['contacts'] = db.execute('SELECT COUNT(DISTINCT their_jid) FROM whatsmeow_contacts').fetchone()[0]
        except sqlite3.Error:
            pass
    with agent_store().connect() as db:
        agents, active = db.execute('SELECT COUNT(*), COALESCE(SUM(active=1),0) FROM agents').fetchone()
        calls, success, errors, returned = db.execute("SELECT COUNT(*), COALESCE(SUM(status='success'),0), COALESCE(SUM(status IN ('error','denied')),0), COALESCE(SUM(CASE WHEN tool IN ('list_messages','search_messages','get_conversation_by_date_range','get_message_context','get_unread_messages','view_media','download_media','search_transcriptions') THEN result_count ELSE 0 END),0) FROM mcp_calls").fetchone()
        unique = db.execute('SELECT COUNT(*) FROM (SELECT DISTINCT chat_jid, message_id FROM mcp_message_access)').fetchone()[0]
        transcripts = db.execute("SELECT COUNT(*) FROM transcriptions WHERE status='done'").fetchone()[0]
        sent_by_agents = db.execute("SELECT COUNT(*) FROM send_requests WHERE agent_id IS NOT NULL AND status='sent'").fetchone()[0]
    result.update({'agents': agents, 'agents_active': active, 'calls': calls, 'calls_success': success, 'calls_errors': errors, 'messages_consulted': returned, 'messages_unique': unique, 'transcribed': transcripts, 'sent_by_agents': sent_by_agents})
    return result


def approval_counts() -> dict | None:
    """Pedidos de envio que precisam do dono. 'sending' só conta como incerto depois de 2 min (o bridge expira em 65 s)."""
    try:
        with agent_store().connect() as db:
            pending, uncertain = db.execute("SELECT COALESCE(SUM(status = 'pending'), 0), COALESCE(SUM(status = 'unknown' OR (status = 'sending' AND updated_at < strftime('%Y-%m-%dT%H:%M:%fZ', 'now', '-2 minutes'))), 0) FROM send_requests").fetchone()
    except sqlite3.Error:
        return None
    return {'pending': pending, 'uncertain': uncertain}


async def health(request: Request) -> Response:
    return JSONResponse({'status': 'ok'})


def own_account() -> dict:
    """Conta do WhatsApp vinculada a este bridge (o próprio dono), lida do banco do whatsmeow em modo somente leitura."""
    path = STORE / 'whatsapp.db'
    if not path.is_file():
        return {'jid': None, 'lid': None, 'name': None}
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
            row = db.execute('SELECT jid, lid, push_name FROM whatsmeow_device LIMIT 1').fetchone()
    except sqlite3.Error:
        row = None
    if not row:
        return {'jid': None, 'lid': None, 'name': None}
    def bare(jid):  # "5566...:12@s.whatsapp.net" (aparelho) -> "5566...@s.whatsapp.net" (conversa)
        if not jid or '@' not in jid:
            return None
        user, server = jid.split('@', 1)
        return user.split(':', 1)[0].split('.', 1)[0] + '@' + server
    return {'jid': bare(row[0]), 'lid': bare(row[1]), 'name': row[2] or None}


async def me(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    return JSONResponse(own_account())


async def status(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    state = {'state': 'unavailable', 'connected': False, 'paired': False}
    try:
        token = (STORE / '.bridge-token').read_text().strip()
        async with httpx.AsyncClient(trust_env=False, timeout=2) as client:
            result = await client.get('http://127.0.0.1:8080/api/connection', headers={'Authorization': f'Bearer {token}'})
            result.raise_for_status()
            data = result.json()
            state = {k: data.get(k) for k in ('state', 'connected', 'paired', 'updatedAt')}
            state['qrAvailable'] = bool(data.get('qrCode'))
    except (OSError, httpx.HTTPError, ValueError):
        pass
    try:
        days = int(request.query_params.get('days', '7'))
        if days not in (1, 7, 30):
            raise ValueError()
        counts = metrics(days)
    except ValueError:
        return JSONResponse({'error': 'Período inválido'}, status_code=400)
    except sqlite3.Error:
        counts = {'available': False}
    return JSONResponse({'connection': state, 'metrics': counts, 'system': system_metrics(), 'approvals': approval_counts()})


def open_messages():
    return sqlite3.connect((STORE / 'messages.db').resolve().as_uri() + '?mode=ro', uri=True)


async def chats(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    query = request.query_params.get('q', '')
    try:
        page = int(request.query_params.get('page', '0'))
        if len(query) > 200 or not 0 <= page <= 10000:
            raise ValueError()
        kind = request.query_params.get('kind', '')
        if kind not in ('', 'group', 'direct'):  # direct = conversas individuais (sem grupos, canais e status)
            raise ValueError()
        with closing(open_messages()) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT jid, name, last_message_time FROM chats WHERE (? = '' OR (? = 'group' AND jid LIKE '%@g.us') OR (? = 'direct' AND (jid LIKE '%@s.whatsapp.net' OR jid LIKE '%@lid'))) AND (instr(lower(coalesce(name, '')), lower(?)) > 0 OR instr(jid, ?) > 0) ORDER BY last_message_time DESC, jid LIMIT 50 OFFSET ?", (kind, kind, kind, query, query, page * 50)).fetchall()
            chats = [dict(row) for row in rows]
            names = catalog().display_names([chat['jid'] for chat in chats], {chat['jid']: chat.get('name') for chat in chats})
            for chat in chats:
                chat['name'] = names.get(chat['jid']) or chat['jid'].split('@')[0]
            return JSONResponse({'chats': chats})
    except ValueError:
        return JSONResponse({'error': 'Filtro inválido'}, status_code=400)
    except sqlite3.Error:
        return JSONResponse({'error': 'Banco indisponível'}, status_code=503)


def conversation_filter(request: Request) -> tuple[str, list]:
    jid, query = request.query_params.get('chat_jid', ''), request.query_params.get('q', '')
    after, before = request.query_params.get('after', ''), request.query_params.get('before', '')
    kind = request.query_params.get('type', '')
    if not jid or len(jid) > 120 or len(query) > 200 or kind not in ('', 'text', 'audio', 'image', 'sticker', 'video', 'document'):
        raise ValueError()
    for value in (after, before):
        if value and (len(value) != 10 or date.fromisoformat(value).isoformat() != value):
            raise ValueError()
    if after and before and after > before:
        raise ValueError()
    where = ["m.chat_jid = ?", "(instr(lower(coalesce(m.content, '')), lower(?)) > 0 OR instr(coalesce(m.content, ''), ?) > 0)"]
    params = [jid, query, query]
    if after:
        where.append("date(m.timestamp, 'localtime') >= ?")
        params.append(after)
    if before:
        where.append("date(m.timestamp, 'localtime') <= ?")
        params.append(before)
    if kind == 'text':
        where.append("coalesce(m.media_type, '') = ''")
    elif kind:
        where.append('m.media_type = ?')
        params.append(kind)
    return ' AND '.join(where), params


async def messages(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    jid = request.query_params.get('chat_jid', '')
    try:
        page = int(request.query_params.get('page', '0'))
        if not 0 <= page <= 10000:
            raise ValueError()
        where, params = conversation_filter(request)
        with closing(open_messages()) as db:
            db.row_factory = sqlite3.Row
            sql = "SELECT m.id,m.sender,m.content,m.timestamp,m.is_from_me,m.media_type,m.quoted_message_id,m.filename,q.content AS quoted_content FROM messages m LEFT JOIN messages q ON q.chat_jid=m.chat_jid AND q.id=m.quoted_message_id WHERE " + where + " ORDER BY m.timestamp DESC,m.id DESC LIMIT 50 OFFSET ?"
            rows = db.execute(sql, [*params,page * 50]).fetchall()
        messages = [dict(row) for row in rows]
        if messages:
            placeholders = ','.join('?' for _ in messages)
            with agent_store().connect() as control:
                sent = dict(control.execute('SELECT r.message_id, a.name FROM send_requests r JOIN agents a ON a.id = r.agent_id WHERE r.chat_jid = ? AND r.status = ? AND r.message_id IN (' + placeholders + ')', (jid, 'sent', *[row['id'] for row in messages])).fetchall())
                transcripts = {row[0]: {'status': row[1], 'text': row[2]} for row in control.execute('SELECT message_id, status, text FROM transcriptions WHERE chat_jid = ? AND message_id IN (' + placeholders + ')', (jid, *[row['id'] for row in messages])).fetchall()}
            for message in messages:
                message['agent_name'] = sent.get(message['id'])
                message['transcription'] = transcripts.get(message['id'])
        return JSONResponse({'messages': messages})
    except ValueError:
        return JSONResponse({'error': 'Filtro inválido'}, status_code=400)
    except sqlite3.Error:
        return JSONResponse({'error': 'Banco indisponível'}, status_code=503)


async def export_chat(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    fmt = request.query_params.get('format', '')
    if fmt not in ('txt', 'json', 'md'):
        return JSONResponse({'error': 'Formato inválido'}, status_code=400)
    try:
        where, params = conversation_filter(request)
        with closing(open_messages()) as db:
            count, size = db.execute("SELECT COUNT(*),COALESCE(SUM(length(CAST(coalesce(m.content,'') AS BLOB))),0) FROM messages m WHERE " + where, params).fetchone()
            if count > 5000 or size > 5 * 1024 * 1024:
                return JSONResponse({'error': 'A exportação excede o limite; filtre por período.'}, status_code=413)
            db.row_factory = sqlite3.Row
            rows = [dict(row) for row in db.execute('SELECT m.id,m.chat_jid,m.sender,m.content,m.timestamp,m.is_from_me,m.media_type,m.quoted_message_id FROM messages m WHERE ' + where + ' ORDER BY m.timestamp,m.id', params).fetchall()]
        if fmt == 'json':
            output = json.dumps(rows, ensure_ascii=False, indent=2)
            mime = 'application/json'
        else:
            output = '\n'.join((f"[{row['timestamp']}] {'Você' if row['is_from_me'] else row['sender']}: {row['content'] or '[' + str(row['media_type'] or 'conteúdo indisponível') + ']'}" if fmt == 'txt' else f"**{row['timestamp']} · {'Você' if row['is_from_me'] else row['sender']}**\n\n{row['content'] or '[' + str(row['media_type'] or 'conteúdo indisponível') + ']'}\n") for row in rows)
            mime = 'text/plain'
        return Response(output, media_type=mime, headers={'Content-Disposition': f'attachment; filename="conversa.{fmt}"'})
    except (ValueError, sqlite3.Error):
        return JSONResponse({'error': 'Filtro ou banco inválido'}, status_code=400)


def agent_store() -> AccessStore:
    return AccessStore(STORE / 'manager.db')


async def agents(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    if request.method == 'GET':
        with agent_store().connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute('SELECT id, name, active, paused, created_at, last_access_at FROM agents ORDER BY created_at DESC').fetchall()
            grants = db.execute('SELECT agent_id, permission, chat_jid FROM agent_permissions ORDER BY chat_jid').fetchall()
        return JSONResponse({'agents': [dict(row) for row in rows], 'grants': [dict(row) for row in grants]})
    if request.headers.get('origin') != ORIGIN:
        return JSONResponse({'error': 'Origem inválida'}, status_code=403)
    try:
        if int(request.headers.get('content-length', '0')) > 4096:
            raise ValueError()
        body = await request.json()
        name = body.get('name')
        if not isinstance(name, str):
            raise ValueError()
        agent_id, token = agent_store().create_agent(name)
        return JSONResponse({'id': agent_id, 'token': token}, status_code=201)
    except (ValueError, AttributeError):
        return JSONResponse({'error': 'Nome inválido'}, status_code=400)


async def agent_action(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    if request.headers.get('origin') != ORIGIN:
        return JSONResponse({'error': 'Origem inválida'}, status_code=403)
    agent_id, action = request.path_params['agent_id'], request.path_params['action']
    try:
        store = agent_store()
        if action == 'revoke':
            store.revoke(agent_id)
        elif action in ('pause', 'resume'):
            store.set_paused(agent_id, action == 'pause')
        elif action == 'rotate':
            return JSONResponse({'token': store.rotate_token(agent_id)})
        elif action in ('grant', 'ungrant'):
            if int(request.headers.get('content-length', '0')) > 4096:
                raise ValueError()
            body = await request.json()
            permission, jid = body.get('permission'), body.get('chat_jid')
            if permission not in ('read_contacts', 'read_groups', 'read_chats', 'read_messages', 'read_media', 'transcribe_audio', 'send_text', 'send_image', 'send_audio', 'send_document', 'send_video') or not isinstance(jid, str):
                raise ValueError()
            if action == 'grant':
                store.grant(agent_id, permission, jid)
            else:
                store.ungrant(agent_id, permission, jid)
        else:
            return JSONResponse({'error': 'Ação não encontrada'}, status_code=404)
        return Response(status_code=204)
    except (ValueError, AttributeError):
        return JSONResponse({'error': 'Solicitação inválida'}, status_code=400)


async def activity(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    agent_id = request.query_params.get('agent_id', '')
    tool = request.query_params.get('tool', '')
    state = request.query_params.get('status', '')
    if len(agent_id) > 100 or len(tool) > 100 or state not in ('', 'success', 'denied', 'error'):
        return JSONResponse({'error': 'Filtro inválido'}, status_code=400)
    with agent_store().connect() as db:
        db.row_factory = sqlite3.Row
        calls = db.execute("SELECT request_id, occurred_at, agent_id, tool, chat_jid, result_count, new_unique_count, duration_ms, status FROM mcp_calls WHERE (? = '' OR agent_id = ?) AND (? = '' OR tool = ?) AND (? = '' OR status = ?) ORDER BY occurred_at DESC, rowid DESC LIMIT 100", (agent_id, agent_id, tool, tool, state, state)).fetchall()
        admin = db.execute('SELECT occurred_at, actor, action, target, permission, chat_jid, status FROM audit_events ORDER BY occurred_at DESC, id DESC LIMIT 100').fetchall()
    return JSONResponse({'calls': [dict(row) for row in calls], 'admin': [dict(row) for row in admin]})


async def send_via_bridge(jid: str, body: str, media_path: str | None = None) -> tuple[bool, str | None]:
    return await sending.bridge_send(STORE, jid, body, media_path)


async def execute_approval(request_id: str, action: str) -> tuple[int, str]:
    # Lambda resolve send_via_bridge na hora da chamada (os testes o substituem).
    return await sending.execute(agent_store(), request_id, action, lambda *args: send_via_bridge(*args))


async def approvals(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    with agent_store().connect() as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("""SELECT r.id, r.agent_id, a.name AS agent_name, r.chat_jid, r.body,
            r.status, r.created_at, r.updated_at, r.media_name, r.media_kind, f.status AS failure_reason
            FROM send_requests r LEFT JOIN agents a ON a.id = r.agent_id
            LEFT JOIN audit_events f ON r.status = 'rejected' AND f.target = r.id AND f.action = 'send.result'
            ORDER BY r.status = 'pending' DESC, r.created_at DESC LIMIT 100""").fetchall()
    names = await asyncio.to_thread(access_requests.chat_names, STORE / 'messages.db', {row['chat_jid'] for row in rows})
    return JSONResponse({'requests': [{**dict(row), 'chat_name': names.get(row['chat_jid'], ''), 'failure': sending.FAILURE_MESSAGES.get(row['failure_reason'])} for row in rows]})


async def approval_action(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    if request.headers.get('origin') != ORIGIN:
        return JSONResponse({'error': 'Origem inválida'}, status_code=403)
    action = request.path_params['action']
    if action not in ('approve', 'reject'):
        return JSONResponse({'error': 'Ação inválida'}, status_code=404)
    code, status = await execute_approval(request.path_params['request_id'], action)
    return JSONResponse({'status': status}, status_code=code)


async def manual_send(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    if request.headers.get('origin') != ORIGIN:
        return JSONResponse({'error': 'Origem inválida'}, status_code=403)
    try:
        if int(request.headers.get('content-length', '0')) > 12000:
            raise ValueError()
        payload = await request.json()
        jid, body = payload.get('chat_jid'), payload.get('message')
        from access import JID
        if not isinstance(jid, str) or len(jid) > 120 or not JID.fullmatch(jid) or not isinstance(body, str) or not body.strip() or len(body) > 4096:
            raise ValueError()
        with closing(open_messages()) as db:
            if not db.execute('SELECT 1 FROM chats WHERE jid = ?', (jid,)).fetchone():
                raise ValueError()
        request_id = str(uuid.uuid4())
        with agent_store().connect() as db:
            db.execute("INSERT INTO send_requests (id, agent_id, chat_jid, body, status) VALUES (?, NULL, ?, ?, 'pending')", (request_id, jid, body))
            db.execute("INSERT INTO audit_events (actor, action, target, chat_jid, status) VALUES ('admin', 'send.manual', ?, ?, 'success')", (request_id, jid))
        code, status = await execute_approval(request_id, 'approve')
        return JSONResponse({'id': request_id, 'status': status}, status_code=code)
    except (ValueError, AttributeError, sqlite3.Error):
        return JSONResponse({'error': 'Mensagem ou conversa inválida'}, status_code=400)


async def manual_attachment(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    if request.headers.get('origin') != ORIGIN:
        return JSONResponse({'error': 'Origem inválida'}, status_code=403)
    snapshot_path = None
    try:
        size = int(request.headers.get('content-length', '0'))
        if size <= 0 or size > outbound.MAX_BYTES + 65536:
            return JSONResponse({'error': 'Anexo excede o limite de 20 MiB'}, status_code=413)
        form = await request.form(max_files=1, max_fields=3)
        jid, caption, upload = form.get('chat_jid'), form.get('message', ''), form.get('file')
        from access import JID
        if not isinstance(jid, str) or len(jid) > 120 or not JID.fullmatch(jid) or not isinstance(caption, str) or len(caption) > 4096 or not upload or not getattr(upload, 'filename', None):
            raise ValueError('Dados inválidos')
        kind = outbound.classify(upload.filename)
        if kind == 'audio' and caption.strip():
            raise ValueError('Áudios não aceitam legenda; envie o texto separadamente')
        with closing(open_messages()) as db:
            if not db.execute('SELECT 1 FROM chats WHERE jid = ?', (jid,)).fetchone():
                raise ValueError('Conversa não encontrada')
        content = await upload.read(outbound.MAX_BYTES + 1)
        if len(content) > outbound.MAX_BYTES:
            return JSONResponse({'error': 'Anexo excede o limite de 20 MiB'}, status_code=413)
        snapshot_path, name, digest, kind = await asyncio.to_thread(outbound.snapshot, io.BytesIO(content), upload.filename, kind)
        request_id = str(uuid.uuid4())
        with agent_store().connect() as db:
            db.execute("INSERT INTO send_requests (id, agent_id, chat_jid, body, status, media_path, media_name, media_sha256, media_kind) VALUES (?, NULL, ?, ?, 'pending', ?, ?, ?, ?)", (request_id, jid, caption, snapshot_path, name, digest, kind))
            db.execute("INSERT INTO audit_events (actor, action, target, chat_jid, status) VALUES ('admin', 'send.manual', ?, ?, 'success')", (request_id, jid))
        snapshot_path = None
        code, status = await execute_approval(request_id, 'approve')
        return JSONResponse({'id': request_id, 'status': status}, status_code=code)
    except (ValueError, AttributeError, sqlite3.Error, OSError) as exc:
        return JSONResponse({'error': str(exc) or 'Anexo inválido'}, status_code=400)
    finally:
        if snapshot_path:
            Path(snapshot_path).unlink(missing_ok=True)


async def approval_attachment(request: Request) -> Response:
    if not authenticated(request):
        return Response(status_code=401)
    with agent_store().connect() as db:
        row = db.execute('SELECT media_path, media_sha256, media_kind, media_name FROM send_requests WHERE id = ?', (request.path_params['request_id'],)).fetchone()
    if not row or not row[0]:
        return Response(status_code=404)
    try:
        path = await asyncio.to_thread(outbound.verify_snapshot, row[0], row[1])
        from media import media_mime, content_disposition, stream_file
        from starlette.responses import StreamingResponse
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
        file = os.fdopen(fd, 'rb')
        try:
            info = os.fstat(file.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > outbound.MAX_BYTES or hashlib.file_digest(file, 'sha256').hexdigest() != row[1]:
                raise ValueError('Anexo alterado')
            file.seek(0)
            mime = media_mime(row[2], file.read(32))
            return StreamingResponse(stream_file(file, 0, info.st_size), media_type=mime, headers={'Content-Disposition': content_disposition(row[2], mime, row[3]), 'Content-Length': str(info.st_size), 'Content-Security-Policy': "default-src 'none'; sandbox"})
        except BaseException:
            file.close()
            raise
    except (OSError, ValueError):
        return Response(status_code=404)


async def models_endpoint(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    if request.method == 'GET':
        try:
            selected = transcriptions.selected_model(agent_store()).name
        except ValueError:
            selected = None
        return JSONResponse({'models': transcriptions.available_models(), 'selected': selected})
    if request.headers.get('origin') != ORIGIN:
        return JSONResponse({'error': 'Origem inválida'}, status_code=403)
    try:
        if int(request.headers.get('content-length', '0')) > 1024:
            raise ValueError()
        body = await request.json()
        transcriptions.set_model(agent_store(), body.get('model'))
        return Response(status_code=204)
    except (ValueError, AttributeError):
        return JSONResponse({'error': 'Modelo inválido'}, status_code=400)


async def transcription_endpoint(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    try:
        if request.method == 'POST':
            if request.headers.get('origin') != ORIGIN:
                return JSONResponse({'error': 'Origem inválida'}, status_code=403)
            data = await request.json()
            jid, message_id = data.get('chat_jid', ''), data.get('message_id', '')
            if not isinstance(jid, str) or not isinstance(message_id, str):
                raise ValueError('Dados inválidos')
            result = transcriptions.enqueue(agent_store(), MediaService(STORE), jid, message_id)
            with agent_store().connect() as db:
                db.execute("INSERT INTO audit_events (actor, action, target, chat_jid, status) VALUES ('admin', 'transcription.request', ?, ?, 'success')", (message_id, jid))
        else:
            jid, message_id = request.query_params.get('chat_jid', ''), request.query_params.get('message_id', '')
            result = transcriptions.get(agent_store(), jid, message_id)
            if not result:
                return JSONResponse({'status': 'none'})
        return JSONResponse(result)
    except (ValueError, AttributeError, transcriptions.MediaError):
        return JSONResponse({'error': 'Áudio inválido ou indisponível'}, status_code=400)


async def transcription_list(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    try:
        rows = transcriptions.search(agent_store(), request.query_params.get('q', ''), status=request.query_params.get('status', ''), page=int(request.query_params.get('page', '0')))
        names = catalog().display_names([row['chat_jid'] for row in rows])
        for row in rows:
            row['contact_name'] = names.get(row['chat_jid']) or row['chat_jid'].split('@')[0]
        return JSONResponse({'transcriptions': rows})
    except ValueError:
        return JSONResponse({'error': 'Filtro inválido'}, status_code=400)


async def access_requests_endpoint(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    store = agent_store()
    rows = await asyncio.to_thread(access_requests.list_requests, store, STORE / 'messages.db')
    return JSONResponse({'requests': rows, 'settings': access_requests.get_settings(store), 'desktop_available': access_requests.DesktopNotifier().available()})


async def access_request_action(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    if request.headers.get('origin') != ORIGIN:
        return JSONResponse({'error': 'Origem inválida'}, status_code=403)
    action = request.path_params['action']
    if action not in ('approve', 'reject'):
        return JSONResponse({'error': 'Ação inválida'}, status_code=404)
    code, status = await asyncio.to_thread(access_requests.decide, agent_store(), request.path_params['request_id'], action == 'approve', 'admin')
    return JSONResponse({'status': status}, status_code=code)


async def access_settings_endpoint(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    if request.headers.get('origin') != ORIGIN:
        return JSONResponse({'error': 'Origem inválida'}, status_code=403)
    try:
        if int(request.headers.get('content-length', '0')) > 2000:
            raise ValueError('Dados inválidos')
        return JSONResponse({'settings': access_requests.save_settings(agent_store(), await request.json())})
    except (ValueError, json.JSONDecodeError) as error:
        return JSONResponse({'error': str(error) or 'Dados inválidos'}, status_code=400)


@asynccontextmanager
async def lifespan(application):
    task = asyncio.create_task(transcriptions.worker(agent_store(), MediaService(STORE)))
    access_task = asyncio.create_task(access_requests.worker(agent_store(), STORE / 'messages.db'))
    push_task = asyncio.create_task(push.worker(STORE, agent_store()))
    assistant_task = asyncio.create_task(assistant.worker(agent_store(), STORE / 'messages.db'))
    schedule_task = asyncio.create_task(schedules.worker(agent_store(), STORE / 'messages.db'))
    try:
        async with http_mcp.session_manager.run():
            yield
    finally:
        task.cancel()
        access_task.cancel()
        push_task.cancel()
        assistant_task.cancel()
        schedule_task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        with suppress(asyncio.CancelledError):
            await access_task
        with suppress(asyncio.CancelledError):
            await push_task
        with suppress(asyncio.CancelledError):
            await assistant_task
        with suppress(asyncio.CancelledError):
            await schedule_task


def catalog() -> Catalog:
    return Catalog(agent_store(), STORE / 'messages.db', STORE / 'whatsapp.db')


async def contacts_endpoint(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    try:
        if request.method == 'GET':
            return JSONResponse({'contacts': catalog().contacts_page(request.query_params.get('q', ''), int(request.query_params.get('page', '0')))})
        if request.headers.get('origin') != ORIGIN:
            return JSONResponse({'error': 'Origem inválida'}, status_code=403)
        if int(request.headers.get('content-length', '0')) > 8000:
            raise ValueError('Dados inválidos')
        body = await request.json()
        catalog().update_contact(body.get('chat_jid'), body.get('category'), body.get('notes'), body.get('tags'), body.get('auto_transcribe'))
        return Response(status_code=204)
    except (ValueError, TypeError, AttributeError):
        return JSONResponse({'error': 'Dados inválidos'}, status_code=400)
    except (sqlite3.Error, OSError):
        return JSONResponse({'error': 'Banco de contatos indisponível'}, status_code=503)


async def projects_endpoint(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    if request.method == 'GET':
        return JSONResponse({'projects': catalog().projects()})
    if request.headers.get('origin') != ORIGIN:
        return JSONResponse({'error': 'Origem inválida'}, status_code=403)
    try:
        if int(request.headers.get('content-length', '0')) > 8000:
            raise ValueError()
        body = await request.json()
        project_id = catalog().create_project(body.get('name'), body.get('github_repo', ''), body.get('notes', ''))
        return JSONResponse({'id': project_id}, status_code=201)
    except (ValueError, TypeError, AttributeError):
        return JSONResponse({'error': 'Dados inválidos'}, status_code=400)


async def project_action(request: Request) -> Response:
    if not authenticated(request):
        return JSONResponse({'error': 'Não autenticado'}, status_code=401)
    if request.headers.get('origin') != ORIGIN:
        return JSONResponse({'error': 'Origem inválida'}, status_code=403)
    action = request.path_params['action']
    if action not in ('assign', 'unassign', 'grant', 'revoke'):
        return Response(status_code=404)
    try:
        if int(request.headers.get('content-length', '0')) > 4096:
            raise ValueError()
        body = await request.json()
        project_id = request.path_params['project_id']
        if action in ('assign', 'unassign'):
            catalog().associate(project_id, body.get('chat_jid'), remove=action == 'unassign')
        else:
            agent_id = body.get('agent_id')
            if not isinstance(agent_id, str) or len(agent_id) > 100:
                raise ValueError()
            catalog().grant_project(agent_id, project_id, remove=action == 'revoke')
        return Response(status_code=204)
    except (ValueError, TypeError, AttributeError, sqlite3.Error):
        return JSONResponse({'error': 'Dados inválidos'}, status_code=400)


async def qr(request: Request) -> Response:
    if not authenticated(request):
        return Response(status_code=401)
    try:
        token = (STORE / '.bridge-token').read_text().strip()
        async with httpx.AsyncClient(trust_env=False, timeout=2) as client:
            result = await client.get('http://127.0.0.1:8080/api/connection', headers={'Authorization': f'Bearer {token}'})
            result.raise_for_status()
            code = result.json().get('qrCode')
        if not isinstance(code, str) or not code:
            return Response(status_code=404)
        image = qrcode.make(code, image_factory=qrcode.image.svg.SvgPathImage)
        output = io.BytesIO()
        image.save(output)
        return Response(output.getvalue(), media_type='image/svg+xml')
    except (OSError, httpx.HTTPError, ValueError):
        return Response(status_code=503)


async def reconnect(request: Request) -> Response:
    if not authenticated(request):
        return Response(status_code=401)
    if request.headers.get('origin') != ORIGIN:
        return Response(status_code=403)
    try:
        token = (STORE / '.bridge-token').read_text().strip()
        async with httpx.AsyncClient(trust_env=False, timeout=2) as client:
            result = await client.post('http://127.0.0.1:8080/api/connection/reconnect', headers={'Authorization': f'Bearer {token}'})
            result.raise_for_status()
        return Response(status_code=204)
    except (OSError, httpx.HTTPError):
        return Response(status_code=503)


async def protect(request: Request, call_next):
    if request.headers.get('host') != f'127.0.0.1:{PORT}':
        return Response(status_code=400)
    if request.url.path == '/mcp':
        authorization = request.headers.get('authorization', '')
        agent_id = agent_store().authenticate(authorization[7:]) if authorization.startswith('Bearer ') else None
        if not agent_id:
            return JSONResponse({'error': 'Token inválido, revogado ou agente pausado'}, status_code=401, headers={'WWW-Authenticate': 'Bearer'})
        now = time.monotonic()
        calls = mcp_calls_by_agent.setdefault(agent_id, deque())
        while calls and now - calls[0] >= 60:
            calls.popleft()
        if len(calls) >= 120:
            return JSONResponse({'error': 'Limite de chamadas atingido'}, status_code=429, headers={'Retry-After': '60'})
        calls.append(now)
    response = await call_next(request)
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers.setdefault('Content-Security-Policy', "default-src 'self'; media-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")  # blob: só para ouvir a gravação antes de enviar
    return response


http_mcp = secure_mcp.create_http_mcp()
http_mcp_app = http_mcp.streamable_http_app()

app = Starlette(
    routes=[Route('/api/push', push_settings, methods=['GET', 'POST', 'DELETE']), Route('/api/personality', personality_endpoint, methods=['GET', 'POST']), Route('/api/assistant', assistant_endpoint, methods=['GET', 'POST']), Route('/api/assistant/chat', assistant_chat_endpoint, methods=['GET', 'POST']), Route('/api/assistant/notes', notes_endpoint, methods=['GET', 'POST']), Route('/api/assistant/notes/audio', note_audio_upload, methods=['POST']), Route('/api/assistant/notes/{note_id}/audio', note_audio_file), Route('/api/assistant/notes/{note_id}/delete', note_delete, methods=['POST']), Route('/api/assistant/jobs/claim', assistant_job_claim, methods=['POST']), Route('/api/assistant/jobs/{job_id}/finish', assistant_job_finish, methods=['POST']), Route('/sw.js', service_worker), Route('/', page), Route('/chats', page), Route('/agents', page), Route('/activity', page), Route('/approvals', page), Route('/schedules', page), Route('/api/schedules', schedules_endpoint, methods=['GET', 'POST']), Route('/api/schedules/{schedule_id}/{action}', schedule_action, methods=['POST']), Route('/settings', page), Route('/transcriptions', page), Route('/contacts', page), Route('/groups', page), Route('/projects', page), Route('/login', login, methods=['POST']), Route('/logout', logout, methods=['POST']), Route('/api/status', status), Route('/api/health', health), Route('/api/me', me), Route('/api/password', change_password, methods=['POST']), Route('/api/media', make_media_endpoint(MediaService(STORE), authenticated)), Route('/api/chats', chats), Route('/api/chats/export', export_chat), Route('/api/activity', activity), Route('/api/contacts', contacts_endpoint, methods=['GET', 'POST']), Route('/api/projects', projects_endpoint, methods=['GET', 'POST']), Route('/api/projects/{project_id}/{action}', project_action, methods=['POST']), Route('/api/transcriptions', transcription_endpoint, methods=['GET', 'POST']), Route('/api/models', models_endpoint, methods=['GET', 'POST']), Route('/api/transcriptions/list', transcription_list), Route('/api/approvals', approvals), Route('/api/access-requests', access_requests_endpoint), Route('/api/access-requests/settings', access_settings_endpoint, methods=['POST']), Route('/api/access-requests/{request_id}/{action}', access_request_action, methods=['POST']), Route('/api/approvals/{request_id}/attachment', approval_attachment), Route('/api/approvals/{request_id}/{action}', approval_action, methods=['POST']), Route('/api/messages/send', manual_send, methods=['POST']), Route('/api/attachments/send', manual_attachment, methods=['POST']), Route('/api/agents', agents, methods=['GET', 'POST']), Route('/api/agents/{agent_id}/{action}', agent_action, methods=['POST']), Route('/api/messages', messages), Route('/api/qr', qr), Route('/api/reconnect', reconnect, methods=['POST']), Route('/static/{name}', static), Mount('/', app=http_mcp_app)],
    middleware=[Middleware(BaseHTTPMiddleware, dispatch=protect)],
    lifespan=lifespan,
)
