import importlib.util
import sqlite3
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location('manager_access', Path(__file__).parents[1] / 'access.py')
access = importlib.util.module_from_spec(spec)
spec.loader.exec_module(access)


def test_default_deny_grant_and_revoke(tmp_path):
    path = tmp_path / 'manager.db'
    store = access.AccessStore(path)
    agent, token = store.create_agent('Codex')
    chat = '123456@s.whatsapp.net'
    assert path.stat().st_mode & 0o077 == 0
    assert store.authenticate(token) == agent
    assert store.authenticate('invalid') is None
    assert not store.allowed(agent, 'read_messages', chat)
    store.grant(agent, 'read_messages', chat)
    assert store.allowed(agent, 'read_messages', chat)
    assert not store.allowed(agent, 'send_text', chat)
    assert not store.allowed(agent, 'read_messages', '999@s.whatsapp.net')
    store.grant(agent, 'send_text', '999@s.whatsapp.net')
    assert not store.allowed(agent, 'send_text', chat)
    assert not store.allowed(agent, 'read_messages', '999@s.whatsapp.net')
    store.ungrant(agent, 'read_messages', chat)
    assert not store.allowed(agent, 'read_messages', chat)
    replacement = store.rotate_token(agent)
    assert store.authenticate(token) is None
    assert store.authenticate(replacement) == agent
    store.revoke(agent)
    assert store.authenticate(replacement) is None
    assert store.authenticate(token) is None
    assert not store.allowed(agent, 'read_messages', chat)
    with sqlite3.connect(path) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 14
        assert token not in str(db.execute('SELECT * FROM agents').fetchall())
        assert token not in str(db.execute('SELECT * FROM audit_events').fetchall())
        assert replacement not in str(db.execute('SELECT * FROM audit_events').fetchall())
    assert access.AccessStore(path).authenticate(token) is None


def test_invalid_grants_fail_closed(tmp_path):
    store = access.AccessStore(tmp_path / 'manager.db')
    agent, _ = store.create_agent('Agent')
    for perm, jid in [('unknown', '123@s.whatsapp.net'), ('read_messages', '*'), ('read_messages', '123@s.whatsapp.net OR 1=1')]:
        with pytest.raises(ValueError):
            store.grant(agent, perm, jid)
        assert not store.allowed(agent, perm, jid)
