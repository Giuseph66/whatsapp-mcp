import io
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
from access import AccessStore
from media import MediaService
import transcriptions
from secure_mcp import SecureService


@pytest.fixture
def audio_store(tmp_path):
    with sqlite3.connect(tmp_path / 'messages.db') as db:
        db.execute('CREATE TABLE messages (id TEXT, chat_jid TEXT, media_type TEXT, filename TEXT)')
        db.execute("INSERT INTO messages VALUES ('ABC', '123@s.whatsapp.net', 'audio', 'voice.ogg')")
    return AccessStore(tmp_path / 'manager.db'), MediaService(tmp_path)


@pytest.mark.asyncio
async def test_queue_is_manual_cached_and_retryable(audio_store, monkeypatch):
    store, media = audio_store
    jid, mid = '123@s.whatsapp.net', 'ABC'
    assert transcriptions.get(store, jid, mid) is None
    assert transcriptions.enqueue(store, media, jid, mid)['status'] == 'pending'
    assert transcriptions.enqueue(store, media, jid, mid)['status'] == 'pending'
    async def open_audio(jid, mid): return io.BytesIO(b'OggS'), 'audio', 'audio/ogg', 'voice.ogg', 4
    monkeypatch.setattr(media, 'open', open_audio)
    monkeypatch.setattr(transcriptions, 'recognize', lambda source, work, model: 'Texto de teste')
    monkeypatch.setattr(transcriptions, 'selected_model', lambda store: Path('mock-model.bin'))
    assert await transcriptions.process_one(store, media)
    assert transcriptions.get(store, jid, mid)['text'] == 'Texto de teste'
    assert transcriptions.enqueue(store, media, jid, mid)['status'] == 'done'
    assert not await transcriptions.process_one(store, media)
    with store.connect() as db: db.execute("UPDATE transcriptions SET status='error'")
    assert transcriptions.enqueue(store, media, jid, mid)['status'] == 'pending'


def test_agent_transcription_requires_explicit_grant(audio_store):
    store, media = audio_store
    agent, token = store.create_agent('Agent')
    svc = SecureService(store, token, media.store / 'messages.db')
    jid, mid = '123@s.whatsapp.net', 'ABC'
    with pytest.raises(PermissionError): svc.transcription(jid, mid, True)
    store.grant(agent, 'transcribe_audio', jid)
    assert svc.transcription(jid, mid, True)['status'] == 'pending'
    with pytest.raises(PermissionError): svc.transcription('456@s.whatsapp.net', mid, False)
    store.revoke(agent)
    with pytest.raises(PermissionError): svc.transcription(jid, mid, False)


def test_search_transcriptions_is_scoped(audio_store):
    store, media = audio_store
    agent, token = store.create_agent('Agent')
    svc = SecureService(store, token, media.store / 'messages.db')
    jid = '123@s.whatsapp.net'
    with store.connect() as db:
        db.executemany('INSERT INTO transcriptions (chat_jid, message_id, status, text) VALUES (?, ?, ?, ?)', [(jid, 'ABC', 'done', 'Requisitos do projeto'), ('456@s.whatsapp.net', 'DEF', 'done', 'Requisitos privados')])
    with pytest.raises(PermissionError): svc.search_transcriptions(jid, 'Requisitos')
    store.grant(agent, 'transcribe_audio', jid)
    rows = svc.search_transcriptions(jid, 'Requisitos')
    assert len(rows) == 1 and rows[0]['message_id'] == 'ABC'
    with pytest.raises(PermissionError): svc.search_transcriptions('456@s.whatsapp.net', 'Requisitos')


def test_model_selection_rejects_unknown_and_symlinks(audio_store, tmp_path, monkeypatch):
    store, _ = audio_store
    directory=tmp_path/'models';directory.mkdir()
    base=directory/'ggml-base.bin';base.write_bytes(b'model')
    other=directory/'ggml-small.bin';other.write_bytes(b'model')
    (directory/'ggml-link.bin').symlink_to(other)
    monkeypatch.setattr(transcriptions,'MODEL',base)
    assert transcriptions.selected_model(store).name == 'ggml-base.bin'
    assert 'ggml-link.bin' not in transcriptions.available_models()
    transcriptions.set_model(store,'ggml-small.bin')
    assert transcriptions.selected_model(store).name == 'ggml-small.bin'
    with pytest.raises(ValueError): transcriptions.set_model(store,'../secret')
    with pytest.raises(ValueError): transcriptions.set_model(store,'ggml-link.bin')
