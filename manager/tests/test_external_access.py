import sys
import importlib.util
from pathlib import Path

import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parents[1]))
from external_access import PrivateHTTPSProxy


async def inspect_request(request: Request):
    return JSONResponse({'host': request.headers['host'], 'origin': request.headers.get('origin'), 'scheme': request.url.scheme})


def test_private_proxy_checks_peer_host_and_origin():
    application = Starlette(routes=[Route('/', inspect_request, methods=['GET', 'POST']), Route('/api/health', inspect_request)])
    proxy = PrivateHTTPSProxy(application, 'https://manager.example.ts.net', 18765)
    client = TestClient(proxy, client=('127.0.0.1', 1234))
    good = {'host': 'manager.example.ts.net', 'origin': 'https://manager.example.ts.net'}
    result = client.post('/', headers=good)
    assert result.json() == {'host': '127.0.0.1:18765', 'origin': 'http://127.0.0.1:18765', 'scheme': 'https'}
    assert client.post('/', headers={**good, 'origin': 'https://attacker.example'}).status_code == 403
    assert client.get('/', headers={'host': 'attacker.example'}).status_code == 403
    assert client.get('/api/health', headers={'host': '127.0.0.1:18765'}).status_code == 200
    assert TestClient(proxy, client=('192.0.2.1', 1234)).get('/', headers=good).status_code == 400


@pytest.mark.parametrize('origin', ['http://example.com', 'https://user@example.com', 'https://example.com/path', 'https://example.com:bad'])
def test_private_proxy_rejects_invalid_origin(origin):
    with pytest.raises(ValueError):
        PrivateHTTPSProxy(None, origin, 18765)


def test_real_login_uses_secure_cookie(monkeypatch, tmp_path):
    monkeypatch.setenv('MANAGER_PASSWORD', 'synthetic-external-password-123456')
    monkeypatch.setenv('MANAGER_DATA_DIR', str(tmp_path))
    spec = importlib.util.spec_from_file_location('external_test_app', Path(__file__).parents[1] / 'app.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    origin = 'https://manager.example.ts.net'
    proxy = PrivateHTTPSProxy(module.app, origin, module.PORT)
    with TestClient(proxy, base_url=origin, client=('127.0.0.1', 1234)) as client:
        assert client.get('/api/status').status_code == 401
        result = client.post('/login', headers={'origin': origin}, data={'password': module.PASSWORD}, follow_redirects=False)
        assert result.status_code == 303
        assert 'secure' in result.headers['set-cookie'].lower()
        assert client.get('/api/status').status_code == 200
        assert client.post('/logout', headers={'origin': 'https://attacker.example'}).status_code == 403
        _, token = module.agent_store().create_agent('Synthetic')
        result = client.post('/mcp', headers={'authorization': 'Bearer ' + token, 'accept': 'application/json, text/event-stream', 'origin': origin}, json={'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-03-26', 'capabilities': {}, 'clientInfo': {'name': 'test', 'version': '1'}}})
        assert result.status_code == 200
        assert result.json()['result']['serverInfo']['name'] == 'WhatsApp Manager'
