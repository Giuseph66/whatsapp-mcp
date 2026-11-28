import importlib.util
import os
import sqlite3
from pathlib import Path

import httpx
import pytest
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

spec = importlib.util.spec_from_file_location('manager_media', Path(__file__).parents[1] / 'media.py')
media = importlib.util.module_from_spec(spec)
spec.loader.exec_module(media)
JID = '123@s.whatsapp.net'
MID = 'ABC123'


@pytest.fixture
def fixture(tmp_path):
    store = tmp_path / 'store'
    store.mkdir()
    (store / '.bridge-token').write_text('test-token')
    with sqlite3.connect(store / 'messages.db') as db:
        db.execute('CREATE TABLE messages (id TEXT, chat_jid TEXT, media_type TEXT, filename TEXT)')
        db.execute('INSERT INTO messages VALUES (?, ?, ?, ?)', (MID, JID, 'audio', 'som.ogg'))
    folder = store / JID
    folder.mkdir()
    path = folder / f'audio_20260101_120000_{MID}.ogg'
    path.write_bytes(b'OggS0123456789')
    response_path = [str(path)]
    calls = []
    def bridge(request):
        calls.append(request)
        assert request.url.host == '127.0.0.1'
        assert request.headers['authorization'] == 'Bearer test-token'
        return httpx.Response(200, json={'success': True, 'path': response_path[0]})
    service = media.MediaService(store, httpx.MockTransport(bridge))
    route = Route('/api/media', media.make_media_endpoint(service, lambda request: request.headers.get('x-test-auth') == 'yes'))
    with TestClient(Starlette(routes=[route])) as client:
        yield store, path, response_path, calls, client


def call(client, **kwargs):
    return client.get('/api/media', params={'message_id': MID, 'chat_jid': JID}, headers={'x-test-auth': 'yes', **kwargs})


def test_auth_and_media_range(fixture):
    _, _, _, calls, client = fixture
    assert client.get('/api/media', params={'message_id': MID, 'chat_jid': JID}).status_code == 401
    assert not calls
    response = call(client)
    assert response.status_code == 200
    assert response.content == b'OggS0123456789'
    assert response.headers['content-type'] == 'audio/ogg'
    assert response.headers['x-content-type-options'] == 'nosniff'
    assert response.headers['content-security-policy'] == "default-src 'none'; sandbox"
    assert response.headers['cache-control'] == 'no-store'
    partial = call(client, range='bytes=4-7')
    assert partial.status_code == 206
    assert partial.content == b'0123'
    assert partial.headers['content-range'] == 'bytes 4-7/14'
    assert call(client, range='bytes=-3').content == b'789'
    assert call(client, range='bytes=999-').status_code == 416
    assert call(client, range='bytes=1-2,4-5').status_code == 416
    assert call(client, range='bytes=' + '9' * 5000 + '-').status_code == 416


def test_path_escape_and_unrelated_chat_rejected(fixture, tmp_path):
    store, _, response_path, calls, client = fixture
    secret = tmp_path / 'secret.ogg'
    secret.write_bytes(b'OggSsecret')
    response_path[0] = str(secret)
    assert call(client).status_code == 502
    assert client.get('/api/media', params={'message_id': MID, 'chat_jid': '../etc'}, headers={'x-test-auth': 'yes'}).status_code == 400
    assert client.get('/api/media', params={'message_id': '../messages.db', 'chat_jid': JID}, headers={'x-test-auth': 'yes'}).status_code == 400
    assert client.get('/api/media', params={'message_id': MID, 'chat_jid': '999@s.whatsapp.net'}, headers={'x-test-auth': 'yes'}).status_code == 404
    assert len(calls) == 1


def test_symlinks_not_followed(fixture, tmp_path):
    store, path, _, _, client = fixture
    secret = tmp_path / 'private'
    secret.write_bytes(b'OggSsecret')
    path.unlink()
    path.symlink_to(secret)
    assert call(client).status_code == 503
    path.unlink()
    path.parent.rmdir()
    path.parent.symlink_to(tmp_path, target_is_directory=True)
    assert call(client).status_code == 503


def test_document_always_download_and_no_active_types(fixture):
    store, path, response_path, _, client = fixture
    with sqlite3.connect(store / 'messages.db') as db:
        db.execute('UPDATE messages SET media_type = ?, filename = ?', ('document', '../../unsafe\r\n<script>.html'))
    document = path.parent / f'document_20260101_120000_{MID}'
    document.write_bytes(b'<html><script>alert(1)</script></html>')
    response_path[0] = str(document)
    response = call(client)
    assert response.status_code == 200
    assert response.headers['content-type'] == 'application/octet-stream'
    assert response.headers['content-disposition'].startswith('attachment;')
    assert '\r' not in response.headers['content-disposition']
    assert '\n' not in response.headers['content-disposition']
    assert media.media_mime('image', b'<svg onload="alert(1)">') == 'application/octet-stream'
    assert media.media_mime('sticker', b'RIFF0000WEBP') == 'image/webp'
    assert media.media_mime('video', b'0000ftypisom') == 'video/mp4'


def test_audio_compatibility_mp3_and_range(fixture, tmp_path):
    import subprocess
    import wave
    _, path, _, _, client = fixture
    wav = tmp_path / 'sample.wav'
    with wave.open(str(wav), 'wb') as audio:
        audio.setnchannels(1); audio.setsampwidth(2); audio.setframerate(16000); audio.writeframes(b'\0\0' * 16000)
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(wav), '-c:a', 'libopus', str(path)], check=True)
    params = {'message_id': MID, 'chat_jid': JID, 'format': 'mp3'}
    response = client.get('/api/media', params=params, headers={'x-test-auth': 'yes'})
    assert response.status_code == 200, response.text
    assert response.headers['content-type'] == 'audio/mpeg'
    result = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'a:0', '-show_entries', 'stream=codec_name', '-of', 'default=nw=1:nk=1', 'pipe:0'], input=response.content, capture_output=True, check=True)
    assert result.stdout.strip() == b'mp3'
    partial = client.get('/api/media', params=params, headers={'x-test-auth': 'yes', 'range': 'bytes=0-99'})
    assert partial.status_code == 206 and len(partial.content) == 100
    assert client.get('/api/media', params=params).status_code == 401
