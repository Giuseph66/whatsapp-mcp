import importlib.util
import sqlite3
import sys
from pathlib import Path

import pytest

manager = Path(__file__).parents[1]
sys.path.insert(0, str(manager))
spec = importlib.util.spec_from_file_location('secure_mcp', manager / 'secure_mcp.py')
secure = importlib.util.module_from_spec(spec)
spec.loader.exec_module(secure)


def test_read_scope_revocation_and_audit(tmp_path):
    store = secure.AccessStore(tmp_path / 'manager.db')
    agent, token = store.create_agent('Codex')
    chat, other = '123@s.whatsapp.net', '456@s.whatsapp.net'
    messages = tmp_path / 'messages.db'
    with sqlite3.connect(messages) as db:
        db.executescript('CREATE TABLE messages (id TEXT, chat_jid TEXT, sender TEXT, content TEXT, timestamp TEXT, is_from_me INTEGER, media_type TEXT, quoted_message_id TEXT);')
        db.executemany('INSERT INTO messages VALUES (?, ?, ?, ?, ?, ?, ?, ?)', [('1', chat, '123', 'requisito', '2026-11-25T12:00:00', 0, None, None), ('2', other, '456', 'segredo', '2026-11-26T12:00:00', 0, None, None)])
    svc = secure.SecureService(store, token, messages)
    with pytest.raises(PermissionError): svc.list_messages(chat)
    store.grant(agent, 'read_messages', chat)
    result = svc.list_messages(chat, query='requisito')
    assert len(result) == 1 and result[0]['chat_jid'] == chat
    assert svc.list_messages(chat, after='2026-11-26') == []
    assert len(svc.list_messages(chat, after='2026-11-25T11:00:00Z', before='2026-11-25T13:00:00Z')) == 1
    with pytest.raises(PermissionError): svc.list_messages(other)
    with pytest.raises(ValueError): svc.list_messages(chat, limit=101)
    store.revoke(agent)
    with pytest.raises(PermissionError): svc.list_messages(chat)
    with store.connect() as db:
        events = db.execute('SELECT status, result_count, new_unique_count FROM mcp_calls').fetchall()
    assert events == [('denied', 0, 0), ('success', 1, 1), ('success', 0, 0), ('success', 1, 0), ('denied', 0, 0), ('error', 0, 0), ('denied', 0, 0)]


@pytest.mark.asyncio
async def test_stdio_protocol(tmp_path):
    import os
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    store = secure.AccessStore(tmp_path / 'manager.db')
    agent, token = store.create_agent('Teste STDIO')
    chat = '123@s.whatsapp.net'
    store.grant(agent, 'read_messages', chat)
    with sqlite3.connect(tmp_path / 'messages.db') as db:
        db.execute('CREATE TABLE messages (id TEXT, chat_jid TEXT, sender TEXT, content TEXT, timestamp TEXT, is_from_me INTEGER, media_type TEXT, quoted_message_id TEXT)')
        db.execute('INSERT INTO messages VALUES (?, ?, ?, ?, ?, ?, ?, ?)', ('id', chat, '123', 'teste', '2026-11-25 12:00:00+00:00', 0, None, None))
    env = dict(os.environ, WHATSAPP_AGENT_TOKEN=token, MANAGER_DATA_DIR=str(tmp_path))
    parameters = StdioServerParameters(command=sys.executable, args=[str(manager / 'secure_mcp.py')], env=env)
    async with stdio_client(parameters) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            assert {tool.name for tool in (await session.list_tools()).tools} == {'list_chats', 'list_messages', 'send_message', 'download_media', 'send_file', 'send_audio_message', 'send_image', 'send_document', 'send_video', 'transcribe_audio', 'get_audio_transcription', 'search_transcriptions', 'get_project_conversations', 'get_client_context', 'list_contacts', 'search_contacts', 'list_groups', 'get_connection_status', 'get_chat', 'search_messages', 'get_conversation_by_date_range', 'get_message_context', 'get_unread_messages', 'list_projects', 'view_media', 'request_access', 'get_access_request', 'get_personality', 'notify_owner', 'end_takeover', 'schedule_message', 'list_scheduled_messages', 'cancel_scheduled_message'}
            response = await session.call_tool('list_messages', {'chat_jid': chat})
            assert not response.isError
            assert response.structuredContent['result'][0]['content'] == 'teste'
            denied = await session.call_tool('list_messages', {'chat_jid': '456@s.whatsapp.net'})
            assert denied.isError
            store.revoke(agent)
            revoked = await session.call_tool('list_messages', {'chat_jid': chat})
            assert revoked.isError


def test_chat_listing_never_leaks_unauthorized_chat(tmp_path):
    store = secure.AccessStore(tmp_path / 'manager.db')
    agent, token = store.create_agent('Agent')
    path = tmp_path / 'messages.db'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE chats (jid TEXT, name TEXT, last_message_time TEXT)')
        db.executemany('INSERT INTO chats VALUES (?, ?, ?)', [('123@s.whatsapp.net', 'Autorizado', '2026-01-01'), ('456@s.whatsapp.net', 'Privado', '2026-01-02')])
    svc = secure.SecureService(store, token, path)
    assert svc.list_chats() == []
    store.grant(agent, 'read_chats', '123@s.whatsapp.net')
    assert [chat['jid'] for chat in svc.list_chats()] == ['123@s.whatsapp.net']
    store.revoke(agent)
    with pytest.raises(PermissionError): svc.list_chats()


def test_send_is_pending_until_approval_and_respects_scope(tmp_path):
    store = secure.AccessStore(tmp_path / 'manager.db')
    agent, token = store.create_agent('Agent')
    svc = secure.SecureService(store, token, tmp_path / 'unused.db')
    chat = '123@s.whatsapp.net'
    with pytest.raises(PermissionError): svc.request_send_message(chat, 'Teste')
    store.grant(agent, 'send_text', chat)
    with pytest.raises(PermissionError): svc.request_send_message('456@s.whatsapp.net', 'Teste')
    pending = svc.request_send_message(chat, 'Olá')
    assert pending['status'] == 'pending'
    with store.connect() as db:
        assert db.execute('SELECT chat_jid, body, status FROM send_requests WHERE id = ?', (pending['request_id'],)).fetchone() == (chat, 'Olá', 'pending')
        assert 'Olá' not in str(db.execute('SELECT * FROM mcp_calls').fetchall())


@pytest.mark.asyncio
async def test_media_requires_scope_and_is_bounded(tmp_path, monkeypatch):
    import io
    store = secure.AccessStore(tmp_path / 'manager.db')
    agent, token = store.create_agent('Agent')
    chat = '123@s.whatsapp.net'
    svc = secure.SecureService(store, token, tmp_path / 'messages.db')
    with pytest.raises(PermissionError):
        await svc.download_media(chat, 'ABC')
    store.grant(agent, 'read_media', chat)
    async def fake_open(self, jid, message_id):
        return io.BytesIO(b'OggS'), 'audio', 'audio/ogg', 'a.ogg', 4
    monkeypatch.setattr(secure.MediaService, 'open', fake_open)
    result = await svc.download_media(chat, 'ABC')
    assert result['data'] == 'T2dnUw==' and result['mime_type'] == 'audio/ogg'
    with pytest.raises(PermissionError):
        await svc.download_media('456@s.whatsapp.net', 'ABC')
    async def too_large(self, jid, message_id):
        return io.BytesIO(), 'audio', 'audio/ogg', None, 1024 * 1024 + 1
    monkeypatch.setattr(secure.MediaService, 'open', too_large)
    with pytest.raises(ValueError):
        await svc.download_media(chat, 'ABC')


def test_context_stays_in_authorized_conversation(tmp_path):
    store = secure.AccessStore(tmp_path / 'manager.db')
    agent, token = store.create_agent('Agent')
    chat, other = '123@s.whatsapp.net', '456@s.whatsapp.net'
    path = tmp_path / 'messages.db'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE chats(jid TEXT,name TEXT,last_message_time TEXT)')
        db.execute('CREATE TABLE messages(id TEXT,chat_jid TEXT,sender TEXT,content TEXT,timestamp TEXT,is_from_me INTEGER,media_type TEXT,quoted_message_id TEXT)')
        db.executemany('INSERT INTO chats VALUES (?,?,?)', [(chat,'Autorizado','2026-11-27'),(other,'Privado','2026-11-27')])
        db.executemany('INSERT INTO messages VALUES (?,?,?,?,?,?,?,?)', [('1',chat,'123','antes','2026-11-27T10:00:00',0,None,None),('2',chat,'123','alvo','2026-11-27T10:01:00',0,None,None),('3',chat,'123','depois','2026-11-27T10:02:00',0,None,None),('2',other,'456','privado','2026-11-27T10:01:00',0,None,None)])
    svc = secure.SecureService(store, token, path)
    with pytest.raises(PermissionError): svc.message_context(chat, '2')
    store.grant(agent, 'read_messages', chat)
    assert [r['content'] for r in svc.message_context(chat, '2')['messages']] == ['antes','alvo','depois']
    with pytest.raises(PermissionError): svc.message_context(other, '2')
    with pytest.raises(PermissionError): svc.chat(chat)
    store.grant(agent, 'read_chats', chat)
    assert svc.chat(chat)['name'] == 'Autorizado'


def test_date_only_end_is_inclusive_and_read_marker_is_distinct(tmp_path):
    store = secure.AccessStore(tmp_path / 'manager.db')
    agent, token = store.create_agent('Agent')
    jid = '123@s.whatsapp.net'
    store.grant(agent, 'read_messages', jid)
    path = tmp_path / 'messages.db'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE chats(jid TEXT,last_read_time TEXT)')
        db.execute('CREATE TABLE messages(id TEXT,chat_jid TEXT,sender TEXT,content TEXT,timestamp TEXT,is_from_me INTEGER,media_type TEXT,quoted_message_id TEXT)')
        db.execute('INSERT INTO chats VALUES (?,?)',(jid,None))
        db.executemany('INSERT INTO messages VALUES (?,?,?,?,?,?,?,?)',[('1',jid,'123','primeira','2026-11-27T01:00:00Z',0,None,None),('2',jid,'123','segunda','2026-11-27T23:59:00Z',0,None,None),('3',jid,'self','enviada','2026-11-27T23:59:30Z',1,None,None),('4',jid,'123','fora','2026-11-28T00:00:00Z',0,None,None)])
    svc = secure.SecureService(store,token,path)
    assert {x['id'] for x in svc.list_messages(jid,after='2026-11-27',before='2026-11-27')} == {'1','2','3'}
    assert svc.unread(jid)['available'] is False
    with sqlite3.connect(path) as db: db.execute('UPDATE chats SET last_read_time=? WHERE jid=?',('2026-11-27T02:00:00Z',jid))
    unread = svc.unread(jid)
    assert unread['available'] is True and {x['id'] for x in unread['messages']} == {'2','4'}


@pytest.mark.asyncio
async def test_preview_requires_permission_and_returns_bounded_image(tmp_path, monkeypatch):
    import io
    store = secure.AccessStore(tmp_path / 'manager.db')
    agent, token = store.create_agent('Agent')
    jid='123@s.whatsapp.net'
    svc=secure.SecureService(store,token,tmp_path/'messages.db')
    with pytest.raises(PermissionError): await svc.preview_media(jid,'IMG1')
    store.grant(agent,'read_media',jid)
    ppm=b'P6\n2 2\n255\n'+bytes([255,0,0]*4)
    async def fake_open(self, chat, mid): return io.BytesIO(ppm),'image','image/png','x.png',len(ppm)
    monkeypatch.setattr(secure.MediaService,'open',fake_open)
    image=await svc.preview_media(jid,'IMG1',64)
    assert image.data.startswith(b'\xff\xd8') and len(image.data)<2*1024*1024
    with pytest.raises(PermissionError): await svc.preview_media('456@s.whatsapp.net','IMG1')
    with pytest.raises(ValueError): await svc.preview_media(jid,'IMG1',9999)
