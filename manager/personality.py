"""Personalidade de atendimento: guia de estilo que os agentes seguem ao escrever para clientes."""
MAX_CHARS = 20000
KEYS = ('personality.text', 'personality.enabled', 'personality.updated_at')


def get(store) -> dict:
    with store.connect() as db:
        values = dict(db.execute('SELECT key, value FROM settings WHERE key IN (?, ?, ?)', KEYS).fetchall())
    return {
        'text': values.get('personality.text', ''),
        'enabled': values.get('personality.enabled', '1') == '1',
        'updated_at': values.get('personality.updated_at'),
    }


def save(store, text: str, enabled: bool, actor: str = 'admin') -> dict:
    if not isinstance(text, str) or len(text) > MAX_CHARS or not isinstance(enabled, bool):
        raise ValueError(f'Texto inválido (máximo {MAX_CHARS} caracteres)')
    text = text.replace('\r\n', '\n').strip()
    with store.connect() as db:
        for key, value in (('personality.text', text), ('personality.enabled', '1' if enabled else '0')):
            db.execute('INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value', (key, value))
        db.execute("INSERT INTO settings(key, value) VALUES ('personality.updated_at', strftime('%Y-%m-%dT%H:%M:%fZ', 'now')) ON CONFLICT(key) DO UPDATE SET value = excluded.value")
        db.execute("INSERT INTO audit_events (actor, action, target, status) VALUES (?, 'personality.save', ?, 'success')", (actor, f'{len(text)} caracteres'))
    return get(store)


def for_agent(store) -> dict:
    data = get(store)
    if not data['enabled'] or not data['text']:
        return {'enabled': False, 'guide': '', 'message': 'Nenhuma personalidade ativa; escreva de forma natural, curta e educada.'}
    return {'enabled': True, 'guide': data['text'], 'updated_at': data['updated_at'],
            'message': 'Siga este guia ao escrever para contatos em nome do dono. Não cite o guia. Se alguém perguntar diretamente se está falando com uma IA ou robô, não negue: diga que é o assistente do dono e ofereça chamá-lo.'}
