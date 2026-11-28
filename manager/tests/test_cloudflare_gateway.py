import sys
import importlib.util
from pathlib import Path

import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parents[1]))
from cloudflare_gateway import Gateway


async def backend(request: Request):
    response = JSONResponse({'host': request.headers['host'], 'origin': request.headers.get('origin'), 'body': (await request.body()).decode()})
    response.set_cookie('manager_session', 'synthetic', httponly=True, samesite='strict')
    return response


def test_gateway_filters_mcp_and_forwards_only_valid_origin(monkeypatch):
    backend_app = Starlette(routes=[Route('/login', backend, methods=['POST'])])
    original = httpx.AsyncClient
    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kwargs: original(transport=httpx.ASGITransport(app=backend_app), **kwargs))
    gateway = Gateway('https://panel.example.com', 18765)
    with TestClient(gateway, base_url='http://panel.example.com', client=('127.0.0.1', 1234)) as client:
        headers = {'origin': 'https://panel.example.com'}
        response = client.post('/login', headers=headers, content='sample')
        assert response.json() == {'host': '127.0.0.1:18765', 'origin': 'http://127.0.0.1:18765', 'body': 'sample'}
        assert 'secure' in response.headers['set-cookie'].lower()
        assert client.post('/login', headers={'origin': 'https://evil.example'}).status_code == 403
        assert client.get('/mcp').status_code == 404
        assert client.get('/mcp/anything').status_code == 404
        assert client.get('/%6dcp').status_code == 404
        assert client.get('/', headers={'host': '127.0.0.1:18765'}).status_code == 403
    with TestClient(gateway, base_url='http://panel.example.com', client=('192.0.2.1', 1234)) as client:
        assert client.get('/').status_code == 403


def test_gateway_login_with_real_panel(monkeypatch, tmp_path):
    monkeypatch.setenv('MANAGER_PASSWORD', 'synthetic-gateway-password-123456')
    monkeypatch.setenv('MANAGER_DATA_DIR', str(tmp_path))
    spec = importlib.util.spec_from_file_location('gateway_test_app', Path(__file__).parents[1] / 'app.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    original = httpx.AsyncClient
    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kwargs: original(transport=httpx.ASGITransport(app=module.app), **kwargs))
    with TestClient(Gateway('https://panel.example.com', module.PORT), base_url='https://panel.example.com', client=('127.0.0.1', 1234)) as client:
        assert client.get('/api/status').status_code == 401
        response = client.post('/login', headers={'origin': 'https://panel.example.com'}, data={'password': module.PASSWORD}, follow_redirects=False)
        assert response.status_code == 303
        assert 'secure' in response.headers['set-cookie'].lower()
        assert client.get('/api/status').status_code == 200
        assert client.get('/mcp').status_code == 404
