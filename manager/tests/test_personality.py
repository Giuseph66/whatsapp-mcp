import importlib.util
import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

manager = Path(__file__).parents[1]
sys.path.insert(0, str(manager))
import personality  # noqa: E402
from access import AccessStore  # noqa: E402

spec = importlib.util.spec_from_file_location('secure_mcp_personality', manager / 'secure_mcp.py')
secure = importlib.util.module_from_spec(spec)
spec.loader.exec_module(secure)


def test_save_validates_and_agents_only_get_enabled_guide(tmp_path):
    store = AccessStore(tmp_path / 'manager.db')
    assert personality.get(store) == {'text': '', 'enabled': True, 'updated_at': None}
    assert personality.for_agent(store)['enabled'] is False
    saved = personality.save(store, '  Responda curto.\r\nUse "kkk".  ', True)
    assert saved['text'] == 'Responda curto.\nUse "kkk".' and saved['updated_at']
    with pytest.raises(ValueError):
        personality.save(store, 'x' * (personality.MAX_CHARS + 1), True)
    with pytest.raises(ValueError):
        personality.save(store, 'ok', 'sim')
    agent, token = store.create_agent('Agente')
    service = secure.SecureService(store, token, tmp_path / 'messages.db')
    guide = service.personality()
    assert guide['enabled'] and guide['guide'].startswith('Responda curto') and 'não negue' in guide['message']
    personality.save(store, 'Responda curto.', False)
    assert service.personality()['guide'] == ''
    store.revoke(agent)
    with pytest.raises(PermissionError):
        service.personality()
    with store.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM audit_events WHERE action = 'personality.save'").fetchone()[0] == 2
        assert db.execute("SELECT COUNT(*) FROM mcp_calls WHERE tool = 'get_personality'").fetchone()[0] == 3


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv('MANAGER_PASSWORD', 'sufficiently-long-test-password-123')
    app_spec = importlib.util.spec_from_file_location('manager_app_personality', manager / 'app.py')
    module = importlib.util.module_from_spec(app_spec)
    app_spec.loader.exec_module(module)
    monkeypatch.setattr(module, 'STORE', tmp_path)
    monkeypatch.setattr(module.secure_mcp, 'STORE', tmp_path)
    with TestClient(module.app, base_url=module.ORIGIN) as test_client:
        yield module, test_client


def test_panel_endpoint_requires_login_and_origin(client):
    module, test_client = client
    assert test_client.get('/api/personality').status_code == 401
    test_client.post('/login', headers={'origin': module.ORIGIN}, data={'password': module.PASSWORD})
    assert test_client.get('/api/personality').json()['text'] == ''
    assert test_client.post('/api/personality', json={'text': 'Oi', 'enabled': True}).status_code == 403
    saved = test_client.post('/api/personality', headers={'origin': module.ORIGIN}, json={'text': 'Seja direto.', 'enabled': True})
    assert saved.status_code == 200 and saved.json()['text'] == 'Seja direto.'
    assert test_client.post('/api/personality', headers={'origin': module.ORIGIN}, json={'text': 123}).status_code == 400
    assert test_client.get('/static/personality.js').status_code == 200
