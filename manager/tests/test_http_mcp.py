import asyncio
import os
import socket
import sqlite3
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

sys.path.insert(0, str(Path(__file__).parents[1]))
from access import AccessStore


@pytest.mark.asyncio
async def test_http_auth_isolation_and_revocation(tmp_path):
    store = AccessStore(tmp_path / 'manager.db')
    a, token_a = store.create_agent('Agent A')
    b, token_b = store.create_agent('Agent B')
    jid_a, jid_b = '111@s.whatsapp.net', '222@s.whatsapp.net'
    store.grant(a, 'read_messages', jid_a)
    store.grant(b, 'read_messages', jid_b)
    with sqlite3.connect(tmp_path / 'messages.db') as db:
        db.execute('CREATE TABLE messages (id TEXT, chat_jid TEXT, sender TEXT, content TEXT, timestamp TEXT, is_from_me INTEGER, media_type TEXT, quoted_message_id TEXT, filename TEXT)')
        db.executemany('INSERT INTO messages VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)', [('1',jid_a,'111','A','2026-11-27',0,None,None,None), ('2',jid_b,'222','B','2026-11-27',0,None,None,None)])
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
    root = Path(__file__).parents[1]
    env = dict(os.environ, MANAGER_PASSWORD='synthetic-http-password-12345', MANAGER_DATA_DIR=str(tmp_path), MANAGER_PORT=str(port))
    process = subprocess.Popen([sys.executable, '-m', 'uvicorn', '--app-dir', str(root), 'app:app', '--host', '127.0.0.1', '--port', str(port), '--no-access-log'], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f'http://127.0.0.1:{port}'
    try:
        async with httpx.AsyncClient(base_url=base, trust_env=False) as probe:
            for _ in range(50):
                try:
                    if (await probe.get('/')).status_code == 200: break
                except httpx.ConnectError: pass
                await asyncio.sleep(.1)
            else: pytest.fail('Servidor HTTP não iniciou')
            assert (await probe.post('/mcp', json={})).status_code == 401
            assert (await probe.post('/mcp', json={}, headers={'Authorization': 'Bearer invalid'})).status_code == 401
            assert (await probe.get('/', headers={'host': 'attacker.example'})).status_code == 400

        async def run_agent(token, allowed, blocked, expected):
            async with httpx.AsyncClient(headers={'Authorization': 'Bearer ' + token}, trust_env=False, timeout=10) as client:
                async with streamable_http_client(base + '/mcp', http_client=client) as (read, write, _):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        assert 'list_messages' in [tool.name for tool in (await session.list_tools()).tools]
                        result = await session.call_tool('list_messages', {'chat_jid': allowed})
                        assert not result.isError, result
                        assert result.structuredContent['result'][0]['content'] == expected
                        assert (await session.call_tool('list_messages', {'chat_jid': blocked})).isError
        await asyncio.gather(run_agent(token_a, jid_a, jid_b, 'A'), run_agent(token_b, jid_b, jid_a, 'B'))
        store.revoke(a)
        async with httpx.AsyncClient(base_url=base, trust_env=False) as probe:
            assert (await probe.post('/mcp', json={}, headers={'Authorization': 'Bearer ' + token_a})).status_code == 401
    finally:
        process.terminate()
        await asyncio.to_thread(process.wait, 10)
