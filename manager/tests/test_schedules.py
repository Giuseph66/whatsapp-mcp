import importlib.util
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from starlette.testclient import TestClient

manager = Path(__file__).parents[1]
sys.path.insert(0, str(manager))
import access_requests  # noqa: E402
import schedules  # noqa: E402
from access import AccessStore  # noqa: E402

CHAT = '556699086599@s.whatsapp.net'


def make_store(tmp_path):
    with sqlite3.connect(tmp_path / 'messages.db') as db:
        db.execute('CREATE TABLE chats (jid TEXT PRIMARY KEY, name TEXT, last_message_time TIMESTAMP)')
        db.execute('CREATE TABLE messages (id TEXT, chat_jid TEXT, sender TEXT, content TEXT, timestamp TIMESTAMP, is_from_me BOOLEAN, media_type TEXT, quoted_message_id TEXT)')
        db.execute("INSERT INTO chats VALUES (?, 'Giuseph', '2026-11-28')", (CHAT,))
    return AccessStore(tmp_path / 'manager.db')


def iso(minutes: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()


def test_recurrence_keeps_local_time():
    base = datetime(2026, 11, 28, 19, 30, tzinfo=timezone.utc)  # 15:30 em -04:00, sábado
    assert schedules.advance(base, 'once', -240) is None
    assert schedules.advance(base, 'daily', -240) == base + timedelta(days=1)
    assert schedules.advance(base, 'weekdays', -240) == base + timedelta(days=2)  # pula domingo -> segunda
    assert schedules.advance(base, 'weekly', -240) == base + timedelta(days=7)
    jan31 = datetime(2027, 1, 31, 12, tzinfo=timezone.utc)
    assert schedules.advance(jan31, 'monthly', 0) == datetime(2027, 2, 28, 12, tzinfo=timezone.utc)
    late = datetime(2026, 11, 29, 2, 30, tzinfo=timezone.utc)  # 22:30 de sábado em -04:00
    assert schedules.advance(late, 'weekdays', -240) == late + timedelta(days=2)  # segunda 22:30 local


def test_create_validates(tmp_path):
    store = make_store(tmp_path)
    for kwargs in ({'chat_jid': 'x'}, {'body': ''}, {'first_run': iso(-10)}, {'first_run': '2026-11-28T10:00:00'}, {'recurrence': 'hourly'}, {'end_after': 0}, {'chat_jid': '5511@s.whatsapp.net'}):
        args = {'chat_jid': CHAT, 'body': 'oi', 'first_run': iso(5), 'recurrence': 'once'} | kwargs
        with pytest.raises(ValueError):
            schedules.create(store, tmp_path / 'messages.db', args['chat_jid'], args['body'], args['first_run'], args['recurrence'], end_after=args.get('end_after'))
    agent, _ = store.create_agent('Agente')
    with pytest.raises(PermissionError):
        schedules.create(store, tmp_path / 'messages.db', CHAT, 'oi', iso(5), agent_id=agent)


@pytest.mark.asyncio
async def test_due_messages_send_once_and_recur(tmp_path):
    store = make_store(tmp_path)
    once = schedules.create(store, tmp_path / 'messages.db', CHAT, 'lembrete', iso(5))
    daily = schedules.create(store, tmp_path / 'messages.db', CHAT, 'bom dia', iso(5), 'daily', -240, end_after=2)
    with store.connect() as db:
        db.execute("UPDATE scheduled_messages SET next_run_at = '2000-01-01T00:00:00.000Z'")  # vencidos (servidor ficou fora)
    sent = []

    async def sender(jid, body, media_path=None):
        sent.append(body)
        return True, 'ID'
    assert await schedules.run_due(store, tmp_path / 'messages.db', sender) == 2
    assert sorted(sent) == ['bom dia', 'lembrete']
    assert schedules.get(store, once['id'])['status'] == 'finished'
    after = schedules.get(store, daily['id'])
    assert after['status'] == 'active' and after['run_count'] == 1 and after['last_status'] == 'sent'
    assert after['next_run_at'] > datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M')  # perdidos são pulados, sem rajada
    await schedules.run_due(store, tmp_path / 'messages.db', sender)
    assert len(sent) == 2  # próximo ainda não venceu
    with store.connect() as db:
        db.execute("UPDATE scheduled_messages SET next_run_at = '2000-01-01T00:00:00.000Z' WHERE id = ?", (daily['id'],))
    await schedules.run_due(store, tmp_path / 'messages.db', sender)
    assert schedules.get(store, daily['id'])['status'] == 'finished'  # end_after=2


@pytest.mark.asyncio
async def test_agent_schedule_follows_agent_permissions(tmp_path):
    store = make_store(tmp_path)
    agent, _ = store.create_agent('Agente')
    store.grant(agent, 'send_text', CHAT)
    created = schedules.create(store, tmp_path / 'messages.db', CHAT, 'oi do agente', iso(5), 'daily', agent_id=agent)
    with store.connect() as db:
        db.execute("UPDATE scheduled_messages SET next_run_at = '2000-01-01T00:00:00.000Z'")
    sent = []

    async def sender(jid, body, media_path=None):
        sent.append(body)
        return True, 'ID'
    await schedules.run_due(store, tmp_path / 'messages.db', sender)
    assert sent == [] and schedules.get(store, created['id'])['last_status'] == 'aguardando aprovação'
    store.grant(agent, 'send_auto', CHAT)
    assert await schedules.send_now(store, tmp_path / 'messages.db', created['id'], sender) == 'sent'
    assert schedules.set_status(store, created['id'], 'pause', agent_id=agent)['status'] == 'paused'
    other, _ = store.create_agent('Outro')
    with pytest.raises(ValueError):
        schedules.set_status(store, created['id'], 'delete', agent_id=other)


@pytest.mark.asyncio
async def test_mcp_schedule_tools(tmp_path):
    spec = importlib.util.spec_from_file_location('secure_mcp_sched', manager / 'secure_mcp.py')
    secure = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(secure)
    store = make_store(tmp_path)
    agent, token = store.create_agent('Agente')
    service = secure.SecureService(store, token, tmp_path / 'messages.db')
    when = (datetime.now(timezone(timedelta(hours=-4))) + timedelta(minutes=5)).isoformat()
    with pytest.raises(PermissionError):
        service.schedule_message(CHAT, 'oi', when)
    store.grant(agent, 'send_text', CHAT)
    created = service.schedule_message(CHAT, 'oi', when, 'weekly')
    assert created['recurrence'] == 'weekly' and schedules.get(store, created['id'])['tz_offset'] == -240
    assert [s['id'] for s in service.list_scheduled_messages()] == [created['id']]
    assert service.cancel_scheduled_message(created['id']) == {'status': 'cancelado'}
    assert service.list_scheduled_messages() == []


@pytest.mark.asyncio
async def test_mcp_schedule_with_brazilian_alias_and_grant_revocation(tmp_path):
    import secure_mcp

    store = make_store(tmp_path)
    messages = tmp_path / 'messages.db'
    alias = '5566999086599@s.whatsapp.net'
    with sqlite3.connect(tmp_path / 'whatsapp.db') as db:
        db.execute('CREATE TABLE whatsmeow_lid_map (pn TEXT, lid TEXT)')
    agent, token = store.create_agent('Agente')
    service = secure_mcp.SecureService(store, token, messages)
    store.grant(agent, 'send_text', alias)
    store.grant(agent, 'send_auto', alias)

    created = service.schedule_message(alias, 'oi pelo alias', iso(5))
    by_canonical = service.schedule_message(CHAT, 'oi pelo canônico', iso(5))
    assert created['chat_jid'] == by_canonical['chat_jid'] == CHAT

    sent = []

    async def sender(jid, body):
        sent.append((jid, body))
        return True, 'ID'

    assert await schedules.send_now(store, messages, created['id'], sender) == 'sent'
    store.ungrant(agent, 'send_text', alias)
    assert 'não possui mais permissão' in await schedules.send_now(store, messages, by_canonical['id'], sender)
    assert sent == [(alias, 'oi pelo alias')]


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv('MANAGER_PASSWORD', 'sufficiently-long-test-password-123')
    make_store(tmp_path)
    spec = importlib.util.spec_from_file_location('manager_app_sched', manager / 'app.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, 'STORE', tmp_path)
    monkeypatch.setattr(module.secure_mcp, 'STORE', tmp_path)
    access_requests.save_settings(module.agent_store(), {'notify_desktop': False})
    with TestClient(module.app, base_url=module.ORIGIN) as test_client:
        yield module, test_client


def test_panel_endpoints(client, monkeypatch):
    module, http = client
    assert http.get('/api/schedules').status_code == 401
    http.post('/login', headers={'origin': module.ORIGIN}, data={'password': module.PASSWORD})
    origin = {'origin': module.ORIGIN}
    body = {'chat_jid': CHAT, 'message': 'teste', 'first_run_at': iso(10), 'recurrence': 'daily', 'tz_offset': -240}
    assert http.post('/api/schedules', json=body).status_code == 403
    created = http.post('/api/schedules', headers=origin, json=body).json()['schedule']
    listed = http.get('/api/schedules').json()['schedules']
    assert listed[0]['id'] == created['id'] and listed[0]['chat_name'] == 'Giuseph' and listed[0]['recurrence_label'] == 'Todo dia'
    assert http.post(f"/api/schedules/{created['id']}/pause", headers=origin).json()['schedule']['status'] == 'paused'
    assert http.post(f"/api/schedules/{created['id']}/resume", headers=origin).json()['schedule']['status'] == 'active'
    sent = []

    async def fake_send(jid, body, media_path=None):
        sent.append(body)
        return True, 'ID'
    monkeypatch.setattr(module, 'send_via_bridge', fake_send)
    assert http.post(f"/api/schedules/{created['id']}/run", headers=origin).json() == {'status': 'sent'} and sent == ['teste']
    assert http.post(f"/api/schedules/{created['id']}/delete", headers=origin).json() == {'schedule': None}
    assert http.get('/schedules').status_code == 200 and http.get('/static/schedules.js').status_code == 200
