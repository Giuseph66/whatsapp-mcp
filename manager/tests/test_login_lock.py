import importlib.util
import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

manager = Path(__file__).parents[1]
sys.path.insert(0, str(manager))
import login_lock  # noqa: E402
from access import AccessStore  # noqa: E402


def test_lock_after_five_failures_and_admin_unlock(tmp_path):
    store = AccessStore(tmp_path / 'manager.db')
    assert [login_lock.register_failure(store)['remaining'] for _ in range(4)] == [4, 3, 2, 1]
    assert not login_lock.is_locked(store)
    assert login_lock.register_failure(store) == {'locked': True, 'remaining': 0}
    assert login_lock.is_locked(store) and login_lock.status(store)['locked_at']
    assert login_lock.register_failure(store)['locked'] is True  # continua bloqueado
    assert login_lock.unlock(store, 'admin-cli') is True and not login_lock.is_locked(store)
    assert login_lock.unlock(store) is False
    with store.connect() as db:
        actions = [r[0] for r in db.execute("SELECT action FROM audit_events WHERE action LIKE 'auth.%' ORDER BY id")]
    assert actions[0] == 'auth.locked' and actions.count('auth.unlock') == 2


def test_success_resets_counter(tmp_path):
    store = AccessStore(tmp_path / 'manager.db')
    for _ in range(4):
        login_lock.register_failure(store)
    login_lock.register_success(store)
    assert login_lock.status(store)['remaining'] == 5


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv('MANAGER_PASSWORD', 'sufficiently-long-test-password-123')
    spec = importlib.util.spec_from_file_location('manager_app_lock', manager / 'app.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, 'STORE', tmp_path)
    monkeypatch.setattr(module.secure_mcp, 'STORE', tmp_path)
    with TestClient(module.app, base_url=module.ORIGIN) as test_client:
        yield module, test_client


def test_login_blocks_after_five_wrong_passwords_even_with_the_right_one(client):
    module, http = client
    origin = {'origin': module.ORIGIN}

    def attempt(password):
        return http.post('/login', headers=origin, data={'username': 'admin', 'password': password}, follow_redirects=False).headers['location']
    assert [attempt('errada') for _ in range(4)] == ['/?erro=1&restam=4', '/?erro=1&restam=3', '/?erro=1&restam=2', '/?erro=1&restam=1']
    assert attempt('errada') == '/?erro=bloqueado'  # 5ª tentativa errada bloqueia
    assert attempt(module.PASSWORD) == '/?erro=bloqueado'  # a senha certa também é recusada
    assert http.get('/api/status').status_code == 401
    # reiniciar o painel não libera: o bloqueio está no banco
    assert login_lock.is_locked(module.agent_store())
    login_lock.unlock(module.agent_store(), 'admin-cli')
    assert attempt(module.PASSWORD) == '/'
    assert http.get('/api/status').status_code == 200


def test_successful_login_before_limit_resets_attempts(client):
    module, http = client
    origin = {'origin': module.ORIGIN}
    for _ in range(3):
        http.post('/login', headers=origin, data={'password': 'errada'}, follow_redirects=False)
    assert http.post('/login', headers=origin, data={'password': module.PASSWORD}, follow_redirects=False).headers['location'] == '/'
    assert login_lock.status(module.agent_store())['remaining'] == 5
