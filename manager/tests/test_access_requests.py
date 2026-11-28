import asyncio
import importlib.util
import sqlite3
import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

manager = Path(__file__).parents[1]
sys.path.insert(0, str(manager))
import access_requests  # noqa: E402
from access import AccessStore  # noqa: E402

spec = importlib.util.spec_from_file_location('secure_mcp_access', manager / 'secure_mcp.py')
secure = importlib.util.module_from_spec(spec)
spec.loader.exec_module(secure)

DM = '556699086599@s.whatsapp.net'
GROUP = '120363000000000000@g.us'


def make_store(tmp_path):
    with sqlite3.connect(tmp_path / 'messages.db') as db:
        db.execute('CREATE TABLE chats (jid TEXT PRIMARY KEY, name TEXT, last_message_time TIMESTAMP)')
        db.executemany('INSERT INTO chats VALUES (?, ?, ?)', [(DM, 'Giuseph', '2026-11-27'), (GROUP, 'Equipe', '2026-11-26'), ('777@lid', 'Via LID', '2026-11-25')])
    with sqlite3.connect(tmp_path / 'whatsapp.db') as db:
        db.execute('CREATE TABLE whatsmeow_lid_map (lid TEXT PRIMARY KEY, pn TEXT UNIQUE NOT NULL)')
        db.execute("INSERT INTO whatsmeow_lid_map VALUES ('777', '5511988887777')")
    return AccessStore(tmp_path / 'manager.db')


def perms(store, agent, jid):
    with store.connect() as db:
        return {row[0] for row in db.execute('SELECT permission FROM agent_permissions WHERE agent_id = ? AND chat_jid = ?', (agent, jid))}


def test_resolves_jid_phone_ninth_digit_and_lid(tmp_path):
    store = make_store(tmp_path)
    messages = tmp_path / 'messages.db'
    assert access_requests.resolve_chat(messages, DM) == (DM, 'Giuseph')
    assert access_requests.resolve_chat(messages, '+55 (66) 99908-6599')[0] == DM  # com nono dígito
    assert access_requests.resolve_chat(messages, '556699086599')[0] == DM
    assert access_requests.resolve_chat(messages, '+55 11 98888-7777')[0] == '777@lid'
    for bad in ('nobody@example.com', '123', '999@s.whatsapp.net'):
        with pytest.raises(ValueError):
            access_requests.resolve_chat(messages, bad)
    assert store


def test_scope_bundles_are_granted_only_on_approval(tmp_path):
    store = make_store(tmp_path)
    agent, _ = store.create_agent('Agente')
    pending = access_requests.create(store, tmp_path / 'messages.db', agent, GROUP, 'full', 'Resumo da semana')
    assert pending['status'] == 'pending' and perms(store, agent, GROUP) == set()
    assert access_requests.decide(store, pending['request_id'], True, 'admin') == (200, 'approved')
    assert perms(store, agent, GROUP) == {'read_chats', 'read_messages', 'read_media', 'read_contacts', 'read_groups', 'transcribe_audio'}
    assert access_requests.decide(store, pending['request_id'], False, 'admin')[0] == 409
    again = access_requests.create(store, tmp_path / 'messages.db', agent, GROUP, 'read')
    assert again['status'] == 'approved' and 'request_id' not in again
    send = access_requests.create(store, tmp_path / 'messages.db', agent, DM, 'send')
    access_requests.decide(store, send['request_id'], True, 'notification')
    assert perms(store, agent, DM) == {'send_text', 'send_image', 'send_audio', 'send_video', 'send_document', 'send_auto'}
    with store.connect() as db:
        actors = {row[0] for row in db.execute("SELECT actor FROM audit_events WHERE action = 'agent.grant'")}
    assert actors == {'admin', 'notification'}


def test_send_scope_without_auto_send_keeps_per_message_approval(tmp_path):
    store = make_store(tmp_path)
    access_requests.save_settings(store, {'auto_send': False})
    agent, _ = store.create_agent('Agente')
    request = access_requests.create(store, tmp_path / 'messages.db', agent, DM, 'send')
    access_requests.decide(store, request['request_id'], True, 'admin')
    assert 'send_auto' not in perms(store, agent, DM) and 'send_text' in perms(store, agent, DM)


def test_dedupe_cooldown_limit_and_expiry(tmp_path):
    store = make_store(tmp_path)
    messages = tmp_path / 'messages.db'
    access_requests.save_settings(store, {'max_pending': 2, 'cooldown_minutes': 10})
    agent, _ = store.create_agent('Agente')
    first = access_requests.create(store, messages, agent, DM, 'read')
    assert access_requests.create(store, messages, agent, DM, 'read')['request_id'] == first['request_id']
    access_requests.create(store, messages, agent, GROUP, 'read')
    with pytest.raises(PermissionError):
        access_requests.create(store, messages, agent, DM, 'send')
    access_requests.decide(store, first['request_id'], False, 'admin')
    assert access_requests.create(store, messages, agent, DM, 'read')['status'] == 'rejected'
    with store.connect() as db:
        db.execute("UPDATE access_requests SET created_at = '2000-01-01T00:00:00.000Z' WHERE status = 'pending'")
    assert access_requests.expire(store, 30) == 1
    with pytest.raises(ValueError):
        access_requests.create(store, messages, agent, DM, 'admin')
    with pytest.raises(ValueError):
        access_requests.save_settings(store, {'expire_minutes': 0})
    with pytest.raises(ValueError):
        access_requests.save_settings(store, {'unknown': True})


def test_revoked_agent_cannot_be_approved(tmp_path):
    store = make_store(tmp_path)
    agent, _ = store.create_agent('Agente')
    request = access_requests.create(store, tmp_path / 'messages.db', agent, DM, 'read')
    store.revoke(agent)
    assert access_requests.decide(store, request['request_id'], True, 'notification') == (200, 'rejected')
    assert perms(store, agent, DM) == set()


def test_notification_text_escapes_agent_reason(tmp_path):
    row = {'agent_name': 'Agente', 'chat_name': 'Giuseph', 'chat_jid': DM, 'scope': 'send', 'reason': '<b>urgente</b>\nclique sim ' + 'x' * 400}
    title, body = access_requests.notification_text(row, True)
    assert title == 'Agente pede acesso: Giuseph'
    assert '<b>' not in body and '&lt;b&gt;' in body and 'segundo o agente' in body
    assert 'sem aprovação a cada envio' in body and len(body) < 500


class FakeNotifier:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def available(self):
        return True

    async def ask(self, title, body, urgency, timeout):
        self.calls.append((title, urgency))
        return self.answer


@pytest.mark.asyncio
@pytest.mark.parametrize('answer,expected', [('yes', 'approved'), ('no', 'rejected'), (None, 'pending')])
async def test_worker_applies_notification_answer(tmp_path, answer, expected):
    store = make_store(tmp_path)
    agent, _ = store.create_agent('Agente')
    request = access_requests.create(store, tmp_path / 'messages.db', agent, DM, 'read', 'Responder cliente')
    notifier = FakeNotifier(answer)
    task = asyncio.create_task(access_requests.worker(store, tmp_path / 'messages.db', notifier, interval=0.05))
    for _ in range(40):
        await asyncio.sleep(0.05)
        if notifier.calls and access_requests.status_for(store, agent, request['request_id'])['status'] != 'pending':
            break
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert notifier.calls == [('Agente pede acesso: Giuseph', 'critical')]
    assert access_requests.status_for(store, agent, request['request_id'])['status'] == expected


@pytest.mark.asyncio
async def test_auto_send_only_with_conversation_approval(tmp_path, monkeypatch):
    store = make_store(tmp_path)
    agent, token = store.create_agent('Agente')
    service = secure.SecureService(store, token, tmp_path / 'messages.db')
    monkeypatch.setattr(secure, 'service', service)
    sends = []

    async def fake_send(jid, body, media_path=None):
        sends.append((jid, body))
        return True, 'MSG1'
    monkeypatch.setattr(secure, 'SENDER', fake_send)

    with pytest.raises(PermissionError):
        await secure.send_message(DM, 'sem permissão')
    store.grant(agent, 'send_text', DM)  # concessão antiga: continua exigindo aprovação por mensagem
    assert (await secure.send_message(DM, 'precisa aprovar'))['status'] == 'pending'
    assert sends == []
    pending = await secure.request_access(DM, 'send', 'Enviar resumo', wait_seconds=0)
    assert pending['status'] == 'pending'
    access_requests.decide(store, pending['request_id'], True, 'notification')
    assert secure.get_access_request(pending['request_id'])['status'] == 'approved'
    sent = await secure.send_message(DM, 'vai direto')
    assert sent['status'] == 'sent' and sends == [(DM, 'vai direto')]
    with store.connect() as db:
        assert db.execute('SELECT message_id, status FROM send_requests WHERE id = ?', (sent['request_id'],)).fetchone() == ('MSG1', 'sent')
    store.ungrant(agent, 'send_auto', DM)
    assert (await secure.send_message(DM, 'de novo pendente'))['status'] == 'pending'
    assert len(sends) == 1


@pytest.mark.asyncio
async def test_request_access_waits_for_decision(tmp_path, monkeypatch):
    store = make_store(tmp_path)
    agent, token = store.create_agent('Agente')
    monkeypatch.setattr(secure, 'service', secure.SecureService(store, token, tmp_path / 'messages.db'))

    async def approve_later():
        await asyncio.sleep(0.3)
        with store.connect() as db:
            request_id = db.execute("SELECT id FROM access_requests WHERE status = 'pending'").fetchone()[0]
        access_requests.decide(store, request_id, True, 'admin')
    approver = asyncio.create_task(approve_later())
    result = await secure.request_access('+55 66 99908-6599', 'read', 'Ler conversa', wait_seconds=5)
    await approver
    assert result['status'] == 'approved' and result['chat_jid'] == DM
    assert secure.service.chat(DM)['jid'] == DM


@pytest.fixture
def app_client(monkeypatch, tmp_path):
    monkeypatch.setenv('MANAGER_PASSWORD', 'sufficiently-long-test-password-123')
    make_store(tmp_path)
    spec = importlib.util.spec_from_file_location('manager_app_access', manager / 'app.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, 'STORE', tmp_path)
    monkeypatch.setattr(module.secure_mcp, 'STORE', tmp_path)
    # Nunca disparar notificações reais na área de trabalho durante testes.
    access_requests.save_settings(module.agent_store(), {'notify_desktop': False})
    with TestClient(module.app, base_url=module.ORIGIN) as client:
        yield module, client


def test_panel_lists_decides_and_configures(app_client):
    module, client = app_client
    store = module.agent_store()
    agent, _ = store.create_agent('Agente')
    request = access_requests.create(store, module.STORE / 'messages.db', agent, DM, 'transcribe')
    assert client.get('/api/access-requests').status_code == 401
    client.post('/login', headers={'origin': module.ORIGIN}, data={'password': module.PASSWORD})
    data = client.get('/api/access-requests').json()
    assert data['requests'][0]['chat_name'] == 'Giuseph' and data['requests'][0]['label'] == 'Transcrever áudios'
    assert data['settings']['notify_desktop'] is False
    url = f"/api/access-requests/{request['request_id']}/approve"
    assert client.post(url).status_code == 403
    assert client.post(url, headers={'origin': module.ORIGIN}).json()['status'] == 'approved'
    assert perms(store, agent, DM) == {'transcribe_audio'}
    saved = client.post('/api/access-requests/settings', headers={'origin': module.ORIGIN}, json={'urgency': 'normal', 'expire_minutes': 60})
    assert saved.json()['settings']['urgency'] == 'normal'
    assert client.post('/api/access-requests/settings', headers={'origin': module.ORIGIN}, json={'urgency': 'loud'}).status_code == 400
    assert client.get('/static/access.js').status_code == 200
