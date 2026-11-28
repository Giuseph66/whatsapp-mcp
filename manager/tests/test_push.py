import base64
import importlib.util
import json
import sys
from pathlib import Path

from starlette.testclient import TestClient
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from requests import Response

sys.path.insert(0, str(Path(__file__).parents[1]))
import push
from access import AccessStore


def sample():
    encode = lambda b: base64.urlsafe_b64encode(b).rstrip(b'=').decode()
    public = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return {'endpoint': 'https://fcm.googleapis.com/fcm/send/synthetic', 'keys': {'p256dh': encode(public), 'auth': encode(b'y' * 16)}}


def test_subscription_authentication_and_origin(monkeypatch, tmp_path):
    monkeypatch.setenv('MANAGER_PASSWORD', 'synthetic-push-password-123456')
    monkeypatch.setenv('MANAGER_DATA_DIR', str(tmp_path))
    spec = importlib.util.spec_from_file_location('push_test_app', Path(__file__).parents[1] / 'app.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with TestClient(module.app, base_url=module.ORIGIN) as client:
        assert client.get('/api/push').status_code == 401
        assert client.get('/sw.js').status_code == 200
        assert client.get('/static/manifest.webmanifest').status_code == 200
        client.post('/login', headers={'origin': module.ORIGIN}, data={'password': module.PASSWORD})
        assert client.get('/api/push').status_code == 200
        assert client.post('/api/push', json=sample()).status_code == 403
        invalid = dict(sample(), endpoint='https://127.0.0.1/private')
        assert client.post('/api/push', headers={'origin': module.ORIGIN}, json=invalid).status_code == 400
        assert client.post('/api/push', headers={'origin': module.ORIGIN}, json=sample()).status_code == 204
        assert client.request('DELETE', '/api/push', headers={'origin': module.ORIGIN}, json={'endpoint': sample()['endpoint']}).status_code == 204


def test_pending_events_sent_once_without_sensitive_content(monkeypatch, tmp_path):
    access = AccessStore(tmp_path / 'manager.db')
    agent, _ = access.create_agent('Synthetic agent')
    with access.connect() as db:
        db.execute("INSERT INTO send_requests(id, agent_id, chat_jid, body, status) VALUES ('s1', ?, '123@s.whatsapp.net', 'private content', 'pending')", (agent,))
    push.public_key(tmp_path)
    push.subscribe(tmp_path, sample())
    sent = []
    monkeypatch.setattr(push, 'webpush', lambda *args, **kwargs: sent.append(json.loads(args[1])))
    push.notify_pending(tmp_path, access)
    push.notify_pending(tmp_path, access)
    assert sent == [{'body': '1 envio aguardando aprovação.', 'tag': 'whatsapp-mcp-manager', 'url': '/approvals'}]


def test_many_pending_events_become_one_summary_push(monkeypatch, tmp_path):
    access = AccessStore(tmp_path / 'manager.db')
    agent, _ = access.create_agent('Synthetic agent')
    with access.connect() as db:
        for n in range(100):
            db.execute("INSERT INTO send_requests(id, agent_id, chat_jid, body, status) VALUES (?, ?, '123@s.whatsapp.net', 'private', 'pending')", (f's{n}', agent))
        db.execute("INSERT INTO access_requests(id, agent_id, chat_jid, scope, status) VALUES ('a1', ?, '123@s.whatsapp.net', 'read', 'pending')", (agent,))
    push.public_key(tmp_path)
    push.subscribe(tmp_path, sample())
    sent = []
    monkeypatch.setattr(push, 'webpush', lambda *args, **kwargs: sent.append(json.loads(args[1])))
    push.notify_pending(tmp_path, access)
    assert [m['body'] for m in sent] == ['100 envios e 1 pedido de acesso aguardando aprovação.']
    access.set_paused(agent, True)
    push.notify_pending(tmp_path, access)
    assert sent[-1]['body'] == '100 envios e 1 pedido de acesso aguardando aprovação. Um agente foi pausado ou bloqueado.'
    assert len({m['tag'] for m in sent}) == 1
    push.notify_pending(tmp_path, access)
    assert len(sent) == 2


def test_webpush_encrypts_and_signs_without_real_network(monkeypatch, tmp_path):
    access = AccessStore(tmp_path / 'manager.db')
    with access.connect() as db:
        db.execute("INSERT INTO send_requests(id, chat_jid, body, status) VALUES ('s1', '123@s.whatsapp.net', 'secret', 'pending')")
    push.public_key(tmp_path)
    push.subscribe(tmp_path, sample())
    sent = []
    def fake_post(url, **kwargs):
        sent.append((url, kwargs))
        response = Response()
        response.status_code = 201
        return response
    monkeypatch.setattr('requests.post', fake_post)
    push.notify_pending(tmp_path, access)
    assert len(sent) == 1
    assert sent[0][1]['headers']['Content-Encoding'] == 'aes128gcm'
    assert 'vapid' in sent[0][1]['headers']['Authorization'].lower()
    assert sent[0][1]['headers']['Urgency'] == 'high'  # sem isso o Android segura o aviso até abrir o app
    assert b'secret' not in sent[0][1]['data']
