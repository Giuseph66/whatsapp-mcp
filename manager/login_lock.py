"""Bloqueio do login após tentativas erradas seguidas; só o administrador libera (manage.py unlock-login).

O contador é global (todas as contas): atrás do túnel o endereço de origem é sempre o mesmo, então
por IP não distinguiria ninguém. Fica no banco, por isso sobrevive a reinícios. Enquanto bloqueado,
a senha nem é verificada (nem a correta entra).
"""
MAX_ATTEMPTS = 5


def _get(db, key: str) -> str | None:
    row = db.execute('SELECT value FROM settings WHERE key = ?', (key,)).fetchone()
    return row[0] if row else None


def _set(db, key: str, value: str) -> None:
    db.execute('INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value', (key, value))


def is_locked(store) -> bool:
    with store.connect() as db:
        return _get(db, 'login.locked_at') is not None


def status(store) -> dict:
    with store.connect() as db:
        failures = int(_get(db, 'login.failures') or 0)
        locked_at = _get(db, 'login.locked_at')
    return {'locked': locked_at is not None, 'failures': failures, 'locked_at': locked_at, 'remaining': max(0, MAX_ATTEMPTS - failures)}


def register_failure(store) -> dict:
    """Conta uma tentativa errada; ao chegar em 5 bloqueia. Devolve {'locked', 'remaining'}."""
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        if _get(db, 'login.locked_at') is not None:
            return {'locked': True, 'remaining': 0}
        failures = int(_get(db, 'login.failures') or 0) + 1
        _set(db, 'login.failures', str(failures))
        locked = failures >= MAX_ATTEMPTS
        if locked:
            db.execute("INSERT INTO settings(key, value) VALUES ('login.locked_at', strftime('%Y-%m-%dT%H:%M:%fZ', 'now')) ON CONFLICT(key) DO UPDATE SET value = excluded.value")
            db.execute("INSERT INTO audit_events (actor, action, status) VALUES ('system', 'auth.locked', 'denied')")
    return {'locked': locked, 'remaining': max(0, MAX_ATTEMPTS - failures)}


def register_success(store) -> None:
    with store.connect() as db:
        _set(db, 'login.failures', '0')


def unlock(store, actor: str = 'admin') -> bool:
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        was_locked = _get(db, 'login.locked_at') is not None
        db.execute("DELETE FROM settings WHERE key = 'login.locked_at'")
        _set(db, 'login.failures', '0')
        db.execute("INSERT INTO audit_events (actor, action, status) VALUES (?, 'auth.unlock', 'success')", (actor,))
    return was_locked
