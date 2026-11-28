"""Administração local temporária de agentes; não aceita tokens como argumentos."""
import argparse
import sqlite3
from pathlib import Path
from access import AccessStore

STORE = Path(__file__).resolve().parents[1] / 'whatsapp-bridge' / 'store' / 'manager.db'


def main():
    parser = argparse.ArgumentParser(description='Gerenciamento local de agentes MCP')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('list')
    sub.add_parser('chats')
    sub.add_parser('unlock-login', help='libera o login bloqueado por tentativas erradas')
    sub.add_parser('login-status')
    create = sub.add_parser('create')
    create.add_argument('name')
    for name in ('revoke', 'rotate'):
        p = sub.add_parser(name)
        p.add_argument('agent_id')
    for name in ('grant', 'ungrant'):
        p = sub.add_parser(name)
        p.add_argument('agent_id')
        p.add_argument('permission')
        p.add_argument('chat_jid')
    args = parser.parse_args()
    store = AccessStore(STORE)
    if args.command == 'list':
        with store.connect() as db:
            for agent_id, name, active, created in db.execute('SELECT id, name, active, created_at FROM agents ORDER BY created_at'):
                print(f'{agent_id}\t{name}\t{"ativo" if active else "revogado"}\t{created}')
    elif args.command == 'unlock-login':
        import login_lock
        print('Login liberado.' if login_lock.unlock(store, 'admin-cli') else 'O login não estava bloqueado.')
    elif args.command == 'login-status':
        import login_lock
        print(login_lock.status(store))
    elif args.command == 'chats':
        db_path = STORE.parent / 'messages.db'
        with sqlite3.connect(db_path.resolve().as_uri() + '?mode=ro', uri=True) as db:
            for jid, name in db.execute('SELECT jid, name FROM chats ORDER BY last_message_time DESC LIMIT 500'):
                print(f'{jid}\t{name or ""}')
    elif args.command == 'create':
        agent_id, token = store.create_agent(args.name)
        print(f'ID: {agent_id}\nToken (exibido uma vez): {token}')
    elif args.command == 'rotate':
        print('Token (exibido uma vez):', store.rotate_token(args.agent_id))
    elif args.command == 'revoke':
        store.revoke(args.agent_id)
    elif args.command == 'grant':
        store.grant(args.agent_id, args.permission, args.chat_jid)
    else:
        store.ungrant(args.agent_id, args.permission, args.chat_jid)


if __name__ == '__main__':
    main()
