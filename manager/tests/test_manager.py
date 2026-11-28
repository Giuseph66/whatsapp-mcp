import importlib.util
import sqlite3
import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parents[1]))


@pytest.fixture
def setup(monkeypatch, tmp_path):
    monkeypatch.setenv('MANAGER_PASSWORD', 'sufficiently-long-test-password-123')
    spec = importlib.util.spec_from_file_location('manager_app', Path(__file__).parents[1] / 'app.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, 'STORE', tmp_path)
    monkeypatch.setattr(module.secure_mcp, 'STORE', tmp_path)
    with TestClient(module.app, base_url=module.ORIGIN) as client:
        yield module, client


def test_auth_and_origin_are_required(setup):
    module, client = setup
    assert client.get('/api/status').status_code == 401
    assert client.post('/login', data={'password': module.PASSWORD}).status_code == 403
    assert client.get('/', headers={'host': 'attacker.example'}).status_code == 400
    assert client.post('/login', headers={'origin': module.ORIGIN}, data={'password': 'wrong'}, follow_redirects=False).status_code == 303
    assert client.get('/api/status').status_code == 401
    assert client.post('/login', headers={'origin': module.ORIGIN}, data={'password': module.PASSWORD}, follow_redirects=False).status_code == 303
    assert client.get('/api/status').json()['metrics'] == {'available': False}
    assert client.post('/logout', headers={'origin': module.ORIGIN}, follow_redirects=False).status_code == 303
    assert client.get('/api/status').status_code == 401


def test_login_page_serves_its_assets_without_auth(setup):
    module, client = setup
    page = client.get('/')
    assert page.status_code == 200
    assert '/static/login.css' in page.text
    for asset in ('login.css', 'login.js', 'theme.js', 'app.css'):
        assert client.get(f'/static/{asset}').status_code == 200
    assert client.get('/static/nope.css').status_code == 404


def test_pwa_is_installable_from_login_and_panel(setup):
    import struct
    module, client = setup
    manifest = client.get('/static/manifest.webmanifest')
    assert manifest.status_code == 200 and manifest.headers['content-type'].startswith('application/manifest+json')
    data = manifest.json()
    assert data['start_url'] == '/' and data['display'] == 'standalone'
    purposes = {(icon['sizes'], icon['purpose']) for icon in data['icons']}
    assert {('192x192', 'any'), ('512x512', 'any'), ('192x192', 'maskable'), ('512x512', 'maskable')} <= purposes
    for icon in data['icons'] + [{'src': '/static/apple-touch-icon.png', 'sizes': '180x180'}, {'src': '/static/favicon-32.png', 'sizes': '32x32'}]:
        response = client.get(icon['src'])
        assert response.status_code == 200, icon['src']
        assert response.content[:8] == b'\x89PNG\r\n\x1a\n' and '%dx%d' % struct.unpack('>II', response.content[16:24]) == icon['sizes']
    assert client.get('/sw.js').headers['content-type'].startswith('application/javascript')
    login_page = client.get('/').text
    assert 'rel="manifest" href="/static/manifest.webmanifest" crossorigin="use-credentials"' in login_page and '/static/pwa.js' in login_page
    client.post('/login', headers={'origin': module.ORIGIN}, data={'password': module.PASSWORD})
    assert 'crossorigin="use-credentials"' in client.get('/').text


def test_login_email_ignores_case_and_outer_spaces(setup):
    module, client = setup
    module.ensure_admin()
    with module.agent_store().connect() as db:
        db.execute("UPDATE admin_users SET username = 'Pessoa@Example.COM'")
    assert client.post('/login', headers={'origin': module.ORIGIN}, data={'username': '  PESSOA@example.com  ', 'password': 'incorrect'}, follow_redirects=False).headers['location'].startswith('/?erro=1')
    response = client.post('/login', headers={'origin': module.ORIGIN}, data={'username': '  PESSOA@example.com  ', 'password': module.PASSWORD}, follow_redirects=False)
    assert response.headers['location'] == '/'
    assert client.get('/api/status').status_code == 200


def test_metrics_read_real_data(setup):
    module, client = setup
    with sqlite3.connect(module.STORE / 'messages.db') as db:
        db.executescript('CREATE TABLE chats (jid TEXT); CREATE TABLE messages (is_from_me BOOLEAN, media_type TEXT, timestamp TEXT); INSERT INTO chats VALUES ("a"), ("b"); INSERT INTO messages VALUES (1, NULL, NULL), (0, NULL, NULL), (0, NULL, NULL);')
    client.post('/login', headers={'origin': module.ORIGIN}, data={'password': module.PASSWORD})
    metrics = client.get('/api/status').json()['metrics']
    assert (metrics['messages'], metrics['sent'], metrics['received'], metrics['chats']) == (3, 1, 2, 2)


def test_status_reports_approvals_that_need_the_owner(setup):
    module, client = setup
    client.post('/login', headers={'origin': module.ORIGIN}, data={'password': module.PASSWORD})
    assert client.get('/api/status').json()['approvals'] == {'pending': 0, 'uncertain': 0}
    stale = '2000-01-01T00:00:00.000Z'
    with module.agent_store().connect() as db:
        for request_id, status, updated_at in (('p1', 'pending', None), ('p2', 'pending', None), ('u1', 'unknown', None), ('s-fresh', 'sending', None), ('s-stale', 'sending', stale), ('ok', 'sent', None), ('no', 'rejected', None)):
            db.execute("INSERT INTO send_requests (id, chat_jid, body, status, updated_at) VALUES (?, '123@s.whatsapp.net', 'x', ?, COALESCE(?, strftime('%Y-%m-%dT%H:%M:%fZ', 'now')))", (request_id, status, updated_at))
    # fresh 'sending' is an in-flight send, not an alarm; a stale one means the result was lost
    assert client.get('/api/status').json()['approvals'] == {'pending': 2, 'uncertain': 2}


def test_me_identifies_the_linked_account_without_device_suffix(setup):
    module, client = setup
    assert client.get('/api/me').status_code == 401
    client.post('/login', headers={'origin': module.ORIGIN}, data={'password': module.PASSWORD})
    assert client.get('/api/me').json() == {'jid': None, 'lid': None, 'name': None}  # ainda não vinculado
    with sqlite3.connect(module.STORE / 'whatsapp.db') as db:
        db.execute('CREATE TABLE whatsmeow_device (jid TEXT PRIMARY KEY, lid TEXT, push_name TEXT)')
        db.execute("INSERT INTO whatsmeow_device VALUES ('5566999990000:12@s.whatsapp.net', '123456789:12@lid', 'Dono')")
    assert client.get('/api/me').json() == {'jid': '5566999990000@s.whatsapp.net', 'lid': '123456789@lid', 'name': 'Dono'}


def test_graph_is_hourly_for_24h_and_calendar_days_otherwise(setup):
    module, client = setup
    with sqlite3.connect(module.STORE / 'messages.db') as db:
        db.executescript("CREATE TABLE chats (jid TEXT); CREATE TABLE messages (is_from_me BOOLEAN, media_type TEXT, timestamp TEXT);")
        for offset, mine in (('-1 hours', 1), ('-2 hours', 0), ('-2 hours', 0), ('-3 days', 0), ('-40 days', 1)):
            db.execute("INSERT INTO messages VALUES (?, NULL, strftime('%Y-%m-%d %H:%M:%S+00:00', 'now', ?))", (mine, offset))
    client.post('/login', headers={'origin': module.ORIGIN}, data={'password': module.PASSWORD})
    day = client.get('/api/status?days=1').json()['metrics']
    assert day['graph_unit'] == 'hour' and sum(row['received'] + row['sent'] for row in day['graph']) == 3
    assert all(len(row['date']) == 16 and row['date'].endswith(':00') for row in day['graph'])
    week = client.get('/api/status?days=7').json()['metrics']
    assert week['graph_unit'] == 'day' and sum(row['received'] + row['sent'] for row in week['graph']) == 4
    month = client.get('/api/status?days=30').json()['metrics']
    assert sum(row['received'] + row['sent'] for row in month['graph']) == 4  # o de 40 dias fica de fora


def test_rate_limit(setup):
    module, client = setup
    import time
    module.failures.extend([time.monotonic()] * 10)  # trava por minuto (em memória), anterior ao bloqueio por 5 erros
    assert client.post('/login', headers={'origin': module.ORIGIN}, data={'password': module.PASSWORD}).status_code == 429


def test_chat_endpoints_require_login_and_paginate(setup):
    module, client = setup
    with sqlite3.connect(module.STORE / 'messages.db') as db:
        db.executescript('CREATE TABLE chats (jid TEXT, name TEXT, last_message_time TEXT); CREATE TABLE messages (id TEXT, chat_jid TEXT, sender TEXT, content TEXT, timestamp TEXT, is_from_me INTEGER, media_type TEXT, quoted_message_id TEXT, filename TEXT);')
        db.executemany('INSERT INTO chats VALUES (?, ?, ?)', [('1@s.whatsapp.net', 'Empresa', '2026-11-27'), ('2@s.whatsapp.net', 'Privado', '2026-11-26')])
        db.execute('INSERT INTO messages VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)', ('1', '1@s.whatsapp.net', '1', '<script>alert(1)</script>', '2026-11-27', 0, None, None, None))
    assert client.get('/api/chats').status_code == 401
    assert client.get('/api/messages?chat_jid=1@s.whatsapp.net').status_code == 401
    client.post('/login', headers={'origin': module.ORIGIN}, data={'password': module.PASSWORD})
    assert [row['jid'] for row in client.get('/api/chats?q=empresa').json()['chats']] == ['1@s.whatsapp.net']
    assert client.get('/api/messages', params={'chat_jid': '2@s.whatsapp.net'}).json()['messages'] == []
    assert client.get('/api/messages', params={'chat_jid': '1@s.whatsapp.net', 'page': -1}).status_code == 400
    assert client.get('/api/messages', params={'chat_jid': '1@s.whatsapp.net'}).json()['messages'][0]['content'] == '<script>alert(1)</script>'


def test_chat_list_filters_direct_conversations_or_groups(setup):
    module, client = setup
    with sqlite3.connect(module.STORE / 'messages.db') as db:
        db.execute('CREATE TABLE chats (jid TEXT, name TEXT, last_message_time TEXT)')
        db.executemany('INSERT INTO chats VALUES (?, ?, ?)', [('1@s.whatsapp.net', 'Pessoa', '2026-11-27'), ('9@lid', 'Pessoa LID', '2026-11-27'), ('5-6@g.us', 'Grupo', '2026-11-26'), ('1@newsletter', 'Canal', '2026-11-25'), ('status@broadcast', 'Status', '2026-11-24')])
    client.post('/login', headers={'origin': module.ORIGIN}, data={'password': module.PASSWORD})
    jids = lambda kind: sorted(row['jid'] for row in client.get('/api/chats', params={'kind': kind}).json()['chats'])
    assert jids('direct') == ['1@s.whatsapp.net', '9@lid']
    assert jids('group') == ['5-6@g.us']
    assert len(jids('')) == 5
    assert client.get('/api/chats', params={'kind': 'outro'}).status_code == 400


def test_agent_management_requires_auth_origin_and_scoped_grants(setup):
    module, client = setup
    assert client.get('/api/agents').status_code == 401
    assert client.post('/api/agents', json={'name': 'Codex'}).status_code == 401
    client.post('/login', headers={'origin': module.ORIGIN}, data={'password': module.PASSWORD})
    assert client.post('/api/agents', json={'name': 'Codex'}).status_code == 403
    created = client.post('/api/agents', json={'name': 'Codex'}, headers={'origin': module.ORIGIN})
    assert created.status_code == 201
    agent_id, token = created.json()['id'], created.json()['token']
    assert token not in str(client.get('/api/agents').json())
    url = f'/api/agents/{agent_id}/grant'
    assert client.post(url, json={'permission': 'read_messages', 'chat_jid': '123@s.whatsapp.net'}).status_code == 403
    assert client.post(url, json={'permission': 'unknown_permission', 'chat_jid': '123@s.whatsapp.net'}, headers={'origin': module.ORIGIN}).status_code == 400
    assert client.post(url, json={'permission': 'read_messages', 'chat_jid': '123@s.whatsapp.net'}, headers={'origin': module.ORIGIN}).status_code == 204
    assert module.agent_store().allowed(agent_id, 'read_messages', '123@s.whatsapp.net')
    assert not module.agent_store().allowed(agent_id, 'read_messages', '456@s.whatsapp.net')
    assert client.post(f'/api/agents/{agent_id}/revoke', json={}, headers={'origin': module.ORIGIN}).status_code == 204
    assert module.agent_store().authenticate(token) is None


def test_audit_endpoint_requires_login_and_filters(setup):
    module, client = setup
    assert client.get('/api/activity').status_code == 401
    store = module.agent_store()
    agent, _ = store.create_agent('Auditoria')
    with store.connect() as db:
        db.execute("INSERT INTO mcp_calls (request_id, agent_id, tool, duration_ms, status) VALUES ('req-1', ?, 'list_messages', 5, 'success')", (agent,))
        db.execute("INSERT INTO mcp_calls (request_id, agent_id, tool, duration_ms, status) VALUES ('req-2', ?, 'list_chats', 2, 'denied')", (agent,))
    client.post('/login', headers={'origin': module.ORIGIN}, data={'password': module.PASSWORD})
    data = client.get('/api/activity', params={'status': 'success'}).json()
    assert [event['request_id'] for event in data['calls']] == ['req-1']
    assert any(event['action'] == 'agent.create' for event in data['admin'])
    assert client.get('/api/activity?status=invalid').status_code == 400


def test_approval_sends_once_and_rejection_never_sends(setup, monkeypatch):
    module, client = setup
    store = module.agent_store()
    agent, token = store.create_agent('Agent')
    store.grant(agent, 'send_text', '123@s.whatsapp.net')
    from secure_mcp import SecureService
    service = SecureService(store, token, module.STORE / 'unused.db')
    approval = service.request_send_message('123@s.whatsapp.net', 'Texto de teste')
    rejected = service.request_send_message('123@s.whatsapp.net', 'Não enviar')
    sends = []
    async def mock_send(jid, body):
        sends.append((jid, body))
        return True
    monkeypatch.setattr(module, 'send_via_bridge', mock_send)
    client.post('/login', headers={'origin': module.ORIGIN}, data={'password': module.PASSWORD})
    url = f"/api/approvals/{approval['request_id']}/approve"
    assert client.post(url).status_code == 403
    assert not sends
    assert client.post(f"/api/approvals/{rejected['request_id']}/reject", headers={'origin': module.ORIGIN}).json()['status'] == 'rejected'
    assert not sends
    assert client.post(url, headers={'origin': module.ORIGIN}).json()['status'] == 'sent'
    assert sends == [('123@s.whatsapp.net', 'Texto de teste')]
    assert client.post(url, headers={'origin': module.ORIGIN}).status_code == 409
    assert len(sends) == 1


def test_approval_revocation_and_uncertain_result(setup, monkeypatch):
    module, client = setup
    store = module.agent_store()
    agent, token = store.create_agent('Agent')
    store.grant(agent, 'send_text', '123@s.whatsapp.net')
    from secure_mcp import SecureService
    service = SecureService(store, token, module.STORE / 'unused.db')
    denied = service.request_send_message('123@s.whatsapp.net', 'Não enviar')
    store.ungrant(agent, 'send_text', '123@s.whatsapp.net')
    client.post('/login', headers={'origin': module.ORIGIN}, data={'password': module.PASSWORD})
    assert client.post(f"/api/approvals/{denied['request_id']}/approve", headers={'origin': module.ORIGIN}).status_code == 403
    store.grant(agent, 'send_text', '123@s.whatsapp.net')
    uncertain = service.request_send_message('123@s.whatsapp.net', 'Teste')
    async def mock_send(jid, body):
        raise OSError('connection lost')
    monkeypatch.setattr(module, 'send_via_bridge', mock_send)
    url = f"/api/approvals/{uncertain['request_id']}/approve"
    assert client.post(url, headers={'origin': module.ORIGIN}).json()['status'] == 'unknown'
    assert client.post(url, headers={'origin': module.ORIGIN}).status_code == 409


def test_manual_send_requires_authenticated_origin_and_existing_chat(setup, monkeypatch):
    module, client = setup
    with sqlite3.connect(module.STORE / 'messages.db') as db:
        db.execute('CREATE TABLE chats (jid TEXT)')
        db.execute("INSERT INTO chats VALUES ('123@s.whatsapp.net')")
    calls = []
    async def mock_send(jid, body):
        calls.append((jid, body))
        return True
    monkeypatch.setattr(module, 'send_via_bridge', mock_send)
    payload = {'chat_jid': '123@s.whatsapp.net', 'message': 'Teste'}
    assert client.post('/api/messages/send', json=payload).status_code == 401
    client.post('/login', headers={'origin': module.ORIGIN}, data={'password': module.PASSWORD})
    assert client.post('/api/messages/send', json=payload).status_code == 403
    assert client.post('/api/messages/send', json={'chat_jid': '456@s.whatsapp.net', 'message': 'Teste'}, headers={'origin': module.ORIGIN}).status_code == 400
    assert calls == []
    assert client.post('/api/messages/send', json=payload, headers={'origin': module.ORIGIN}).json()['status'] == 'sent'
    assert calls == [('123@s.whatsapp.net', 'Teste')]


def test_manual_attachment_and_agent_approval_verify_snapshot(setup, monkeypatch, tmp_path):
    import outbound
    module, client = setup
    root = tmp_path / 'outbox'
    monkeypatch.setattr(outbound, 'OUTBOX', root)
    monkeypatch.setattr(outbound, 'AGENT_INPUT', root / 'agent-input')
    monkeypatch.setattr(outbound, 'SNAPSHOTS', root / 'manager-snapshots')
    with sqlite3.connect(module.STORE / 'messages.db') as db:
        db.execute('CREATE TABLE chats (jid TEXT)')
        db.execute("INSERT INTO chats VALUES ('123@s.whatsapp.net')")
    sends = []
    async def fake_bridge(jid, body, path=None):
        sends.append((jid, body, path))
        return True
    monkeypatch.setattr(module, 'send_via_bridge', fake_bridge)
    client.post('/login', headers={'origin': module.ORIGIN}, data={'password': module.PASSWORD})
    file = {'file': ('doc.pdf', b'%PDF-synthetic', 'application/pdf')}
    payload = {'chat_jid': '123@s.whatsapp.net', 'message': 'Olá'}
    assert client.post('/api/attachments/send', data=payload, files=file).status_code == 403
    response = client.post('/api/attachments/send', data=payload, files=file, headers={'origin': module.ORIGIN})
    assert response.json()['status'] == 'sent' and len(sends) == 1
    request_id = response.json()['id']
    preview = client.get(f'/api/approvals/{request_id}/attachment')
    assert preview.status_code == 200 and preview.content == b'%PDF-synthetic'
    assert preview.headers['content-disposition'].startswith('attachment;')
    assert preview.headers['content-security-policy'] == "default-src 'none'; sandbox"
    with open(sends[0][2], 'wb') as f: f.write(b'alterado')
    assert client.get(f'/api/approvals/{request_id}/attachment').status_code == 404


def test_agent_attachment_approval_detects_tampering(setup, monkeypatch, tmp_path):
    import asyncio
    import outbound
    from secure_mcp import SecureService
    module, client = setup
    root = tmp_path / 'outbox'
    monkeypatch.setattr(outbound, 'OUTBOX', root)
    monkeypatch.setattr(outbound, 'AGENT_INPUT', root / 'agent-input')
    monkeypatch.setattr(outbound, 'SNAPSHOTS', root / 'manager-snapshots')
    outbound.private_dirs()
    original = outbound.AGENT_INPUT / 'arquivo.pdf'
    original.write_bytes(b'%PDF-original')
    store = module.agent_store()
    agent, token = store.create_agent('Agent')
    store.grant(agent, 'send_document', '123@s.whatsapp.net')
    service = SecureService(store, token, module.STORE / 'messages.db')
    pending = asyncio.run(service.request_file('123@s.whatsapp.net', str(original), 'document'))
    with store.connect() as db:
        saved = db.execute('SELECT media_path FROM send_requests WHERE id = ?', (pending['request_id'],)).fetchone()[0]
    with open(saved, 'wb') as file:
        file.write(b'changed')
    sends = []
    async def mock_send(*args):
        sends.append(args)
        return True
    monkeypatch.setattr(module, 'send_via_bridge', mock_send)
    client.post('/login', headers={'origin': module.ORIGIN}, data={'password': module.PASSWORD})
    url = f"/api/approvals/{pending['request_id']}/approve"
    assert client.post(url, headers={'origin': module.ORIGIN}).json()['status'] == 'unknown'
    assert sends == []
    assert client.post(url, headers={'origin': module.ORIGIN}).status_code == 409


def test_agent_sent_message_is_identified_in_chat(setup, monkeypatch):
    from secure_mcp import SecureService
    module, client = setup
    store = module.agent_store()
    agent, token = store.create_agent('Agent Teste')
    jid = '123@s.whatsapp.net'
    store.grant(agent, 'send_text', jid)
    service = SecureService(store, token, module.STORE / 'messages.db')
    pending = service.request_send_message(jid, 'Conteúdo de teste')
    async def mock_send(*args): return True, 'MESSAGE-ID'
    monkeypatch.setattr(module, 'send_via_bridge', mock_send)
    with sqlite3.connect(module.STORE / 'messages.db') as db:
        db.execute('CREATE TABLE messages (id TEXT, chat_jid TEXT, sender TEXT, content TEXT, timestamp TEXT, is_from_me INTEGER, media_type TEXT, quoted_message_id TEXT, filename TEXT)')
        db.execute('INSERT INTO messages VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)', ('MESSAGE-ID', jid, 'self', 'Conteúdo de teste', '2026-11-27', 1, None, None, None))
    client.post('/login', headers={'origin': module.ORIGIN}, data={'password': module.PASSWORD})
    client.post(f"/api/approvals/{pending['request_id']}/approve", headers={'origin': module.ORIGIN})
    rows = client.get('/api/messages', params={'chat_jid': jid}).json()['messages']
    assert rows[0]['agent_name'] == 'Agent Teste'
    with store.connect() as db:
        assert db.execute('SELECT message_id FROM send_requests WHERE id=?', (pending['request_id'],)).fetchone()[0] == 'MESSAGE-ID'


def test_admin_cookie_persists_across_restart_and_logout(setup, monkeypatch):
    import importlib.util
    module, client = setup
    client.post('/login', headers={'origin': module.ORIGIN}, data={'username': 'admin', 'password': module.PASSWORD})
    cookie = client.cookies.get('manager_session')
    with module.agent_store().connect() as db:
        assert cookie not in str(db.execute('SELECT * FROM admin_sessions').fetchall())
    spec = importlib.util.spec_from_file_location('manager_restart', Path(__file__).parents[1] / 'app.py')
    restarted = importlib.util.module_from_spec(spec); spec.loader.exec_module(restarted)
    monkeypatch.setattr(restarted, 'STORE', module.STORE)
    with TestClient(restarted.app, base_url=restarted.ORIGIN) as second:
        second.cookies.set('manager_session', cookie)
        assert second.get('/api/status').status_code == 200
        second.post('/logout', headers={'origin': restarted.ORIGIN})
        assert second.get('/api/status').status_code == 401
        assert client.get('/api/status').status_code == 401


def test_password_change_revokes_other_sessions_and_uses_hash(setup):
    module, client = setup
    origin = {'origin': module.ORIGIN}
    client.post('/login', headers=origin, data={'username': 'admin', 'password': module.PASSWORD})
    old_cookie = client.cookies.get('manager_session')
    other = TestClient(module.app, base_url=module.ORIGIN)
    try:
        other.post('/login', headers=origin, data={'username': 'admin', 'password': module.PASSWORD})
        assert other.get('/api/status').status_code == 200
        payload = {'current_password': module.PASSWORD, 'new_password': 'new-strong-password-12345'}
        assert client.post('/api/password', json=payload).status_code == 403
        assert client.post('/api/password', json={**payload, 'current_password': 'wrong'}, headers=origin).status_code == 403
        assert client.post('/api/password', json=payload, headers=origin).status_code == 200
        assert client.get('/api/status').status_code == 200
        assert other.get('/api/status').status_code == 401
        with module.agent_store().connect() as db:
            raw = str(db.execute('SELECT * FROM admin_users').fetchall())
            assert payload['new_password'] not in raw and module.PASSWORD not in raw
        other.cookies.clear()
        other.post('/login', headers=origin, data={'username': 'admin', 'password': module.PASSWORD})
        assert other.get('/api/status').status_code == 401
        other.post('/login', headers=origin, data={'username': 'admin', 'password': payload['new_password']})
        assert other.get('/api/status').status_code == 200
        assert client.cookies.get('manager_session') == old_cookie
    finally:
        other.close()


def test_transcriptions_list_requires_login_and_filters(setup):
    module, client = setup
    assert client.get('/api/transcriptions/list').status_code == 401
    with module.agent_store().connect() as db:
        db.executemany('INSERT INTO transcriptions (chat_jid, message_id, status, text) VALUES (?, ?, ?, ?)', [('123@s.whatsapp.net','ABC','done','Um projeto solar'),('123@s.whatsapp.net','DEF','done','Outro assunto')])
    client.post('/login', headers={'origin': module.ORIGIN}, data={'password': module.PASSWORD})
    rows = client.get('/api/transcriptions/list', params={'q': 'solar'}).json()['transcriptions']
    assert len(rows) == 1 and rows[0]['message_id'] == 'ABC'
    assert client.get('/api/transcriptions/list?status=invalid').status_code == 400


def test_catalog_admin_routes_auth_origin_and_projects(setup):
    module, client = setup
    with sqlite3.connect(module.STORE / 'messages.db') as db:
        db.execute('CREATE TABLE chats(jid TEXT,name TEXT,last_message_time TEXT)')
        db.execute("INSERT INTO chats VALUES ('123@s.whatsapp.net','Teste','2026-01-01')")
    assert client.get('/api/contacts').status_code == 401
    assert client.post('/api/projects', json={'name':'Teste'}).status_code == 401
    client.post('/login', headers={'origin':module.ORIGIN}, data={'password':module.PASSWORD})
    assert client.get('/api/contacts').json()['contacts'][0]['name'] == 'Teste'
    assert client.post('/api/projects', json={'name':'Teste'}).status_code == 403
    result = client.post('/api/projects', headers={'origin':module.ORIGIN}, json={'name':'Teste','github_repo':'owner/repo'})
    assert result.status_code == 201
    project = result.json()['id']
    assert client.post(f'/api/projects/{project}/assign', headers={'origin':module.ORIGIN}, json={'chat_jid':'123@s.whatsapp.net'}).status_code == 204
    assert client.get('/api/projects').json()['projects'][0]['contacts'] == ['123@s.whatsapp.net']


def test_conversation_filters_quotes_and_exports(setup):
    module, client = setup
    jid = '123@s.whatsapp.net'
    with sqlite3.connect(module.STORE / 'messages.db') as db:
        db.execute('CREATE TABLE messages(id TEXT,chat_jid TEXT,sender TEXT,content TEXT,timestamp TEXT,is_from_me INTEGER,media_type TEXT,quoted_message_id TEXT,filename TEXT)')
        db.executemany('INSERT INTO messages VALUES (?,?,?,?,?,?,?,?,?)', [('1',jid,'123','Olá','2026-11-27T12:00:00Z',0,None,None,None),('2',jid,'123','Resposta','2026-11-27T13:00:00Z',0,'audio','1',None),('3','456@s.whatsapp.net','456','Privado','2026-11-27T13:00:00Z',0,None,None,None)])
    params={'chat_jid':jid,'after':'2026-11-27','before':'2026-11-27','type':'audio'}
    assert client.get('/api/chats/export',params={**params,'format':'json'}).status_code == 401
    client.post('/login',headers={'origin':module.ORIGIN},data={'password':module.PASSWORD})
    rows=client.get('/api/messages',params=params).json()['messages']
    assert len(rows)==1 and rows[0]['id']=='2' and rows[0]['quoted_content']=='Olá'
    exported=client.get('/api/chats/export',params={**params,'format':'json'})
    assert exported.status_code==200 and exported.json()[0]['id']=='2'
    assert 'attachment' in exported.headers['content-disposition']
    assert 'Resposta' in client.get('/api/chats/export',params={**params,'format':'md'}).text
    assert client.get('/api/messages',params={**params,'after':'invalid'}).status_code == 400
    assert client.get('/api/chats/export',params={**params,'format':'html'}).status_code == 400


def test_models_require_auth_and_origin(setup, monkeypatch, tmp_path):
    import transcriptions
    module, client = setup
    models = tmp_path / 'models'; models.mkdir()
    base = models / 'ggml-base.bin'; base.write_bytes(b'model')
    small = models / 'ggml-small.bin'; small.write_bytes(b'model')
    monkeypatch.setattr(transcriptions, 'MODEL', base)
    assert client.get('/api/models').status_code == 401
    client.post('/login', headers={'origin':module.ORIGIN}, data={'password':module.PASSWORD})
    assert client.get('/api/models').json()['selected'] == 'ggml-base.bin'
    assert client.post('/api/models', json={'model':'ggml-small.bin'}).status_code == 403
    assert client.post('/api/models', headers={'origin':module.ORIGIN}, json={'model':'../secret'}).status_code == 400
    assert client.post('/api/models', headers={'origin':module.ORIGIN}, json={'model':'ggml-small.bin'}).status_code == 204
    assert client.get('/api/models').json()['selected'] == 'ggml-small.bin'


def test_session_cookie_survives_navigation_from_outside_the_app(setup):
    module, client = setup
    response = client.post('/login', headers={'origin': module.ORIGIN}, data={'password': module.PASSWORD}, follow_redirects=False)
    cookie = response.headers['set-cookie'].lower()
    assert 'samesite=lax' in cookie and 'httponly' in cookie and 'max-age=2592000' in cookie  # 30 dias, sem Strict
    # Cookie derrubado pela origem cruzada só pode atingir leituras: mudanças continuam exigindo POST com Origin conferido.
    assert client.post('/api/agents', json={'name': 'x'}).status_code == 403
