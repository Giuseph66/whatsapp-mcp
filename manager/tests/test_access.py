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
        assert db.execute('PRAGMA user_version').fetchone()[0] == 19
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


def test_prospecting_migration_preserves_legacy_manual_approval(tmp_path):
    path = tmp_path / 'manager.db'
    with sqlite3.connect(path) as db:
        for migration in sorted(access.MIGRATIONS.glob('*.sql')):
            if int(migration.name.split('_', 1)[0]) <= 18:
                db.executescript(migration.read_text(encoding='utf-8'))
        db.execute('PRAGMA user_version = 18')
        db.execute("INSERT INTO agents (id, name, token_hash) VALUES ('agent', 'Agente', 'test-hash')")
        db.execute("INSERT INTO settings (key, value) VALUES ('access.auto_send', '0')")
        db.execute("INSERT INTO agent_permissions VALUES ('agent', 'send_text', '12025550137@s.whatsapp.net')")
        db.execute("""INSERT INTO access_requests (id, agent_id, chat_jid, scope, reason, status, decided_via, notified_at)
            VALUES ('old', 'agent', '12025550137@s.whatsapp.net', 'send', 'Histórico', 'approved', 'admin', '2026-12-04'),
                   ('pending', 'agent', '12025550137@s.whatsapp.net', 'send', 'Pendente', 'pending', NULL, NULL)""")

    store = access.AccessStore(path)
    with store.connect() as db:
        assert db.execute('SELECT id, status, reason, decided_via, notified_at, direct_send FROM access_requests ORDER BY id').fetchall() == [
            ('old', 'approved', 'Histórico', 'admin', '2026-12-04', 0),
            ('pending', 'pending', 'Pendente', None, None, 0),
        ]
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
    assert store.allowed('agent', 'send_text', '12025550137@s.whatsapp.net')
    assert not store.allowed('agent', 'send_auto', '12025550137@s.whatsapp.net')
