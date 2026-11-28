import io
import os
import shutil
import subprocess
import wave
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import outbound
from secure_mcp import SecureService
from access import AccessStore


@pytest.fixture
def isolated_outbox(tmp_path, monkeypatch):
    root = tmp_path / 'outbox'
    monkeypatch.setattr(outbound, 'OUTBOX', root)
    monkeypatch.setattr(outbound, 'AGENT_INPUT', root / 'agent-input')
    monkeypatch.setattr(outbound, 'SNAPSHOTS', root / 'manager-snapshots')
    outbound.private_dirs()
    return root


def test_snapshot_integrity_and_type(isolated_outbox):
    png = b'\x89PNG\r\n\x1a\n' + b'test'
    path, name, digest, kind = outbound.snapshot(io.BytesIO(png), 'foto.png', 'image')
    assert name == 'foto.png' and kind == 'image'
    assert os.stat(path).st_mode & 0o077 == 0
    assert outbound.verify_snapshot(path, digest) == path
    with open(path, 'wb') as file:
        file.write(b'changed')
    with pytest.raises(ValueError): outbound.verify_snapshot(path, digest)
    with pytest.raises(ValueError): outbound.snapshot(io.BytesIO(b'not an image'), 'foto.png', 'image')
    with pytest.raises(ValueError): outbound.snapshot(io.BytesIO(b'test'), 'foto.png', 'document')


def test_agent_input_confined_and_symlinks_rejected(isolated_outbox, tmp_path):
    source = outbound.AGENT_INPUT / 'documento.pdf'
    source.write_bytes(b'%PDF-test')
    with outbound.open_agent_input(str(source))[0] as file:
        assert file.read() == b'%PDF-test'
    other = tmp_path / 'secret.pdf'
    other.write_bytes(b'secret')
    with pytest.raises(ValueError): outbound.open_agent_input(str(other))
    link = outbound.AGENT_INPUT / 'link.pdf'
    link.symlink_to(other)
    with pytest.raises(ValueError): outbound.open_agent_input(str(link))


def test_audio_converts_locally_to_opus(isolated_outbox):
    raw = io.BytesIO()
    with wave.open(raw, 'wb') as audio:
        audio.setnchannels(1); audio.setsampwidth(2); audio.setframerate(8000); audio.writeframes(b'\x00\x00' * 800)
    path, _, digest, kind = outbound.snapshot(io.BytesIO(raw.getvalue()), 'voz.wav', 'audio')
    assert kind == 'audio' and path.endswith('.ogg')
    assert open(path, 'rb').read(4) == b'OggS'
    assert outbound.verify_snapshot(path, digest) == path


@pytest.mark.skipif(not shutil.which('ffmpeg'), reason='ffmpeg ausente')
def test_browser_recording_webm_is_audio_and_converts(isolated_outbox, tmp_path):
    assert outbound.classify('gravacao.weba') == 'audio'
    source = tmp_path / 'gravacao.weba'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=1', '-c:a', 'libopus', '-f', 'webm', '-y', str(source)], check=True)
    path, name, _, kind = outbound.snapshot(io.BytesIO(source.read_bytes()), 'gravacao.weba', 'audio')
    assert kind == 'audio' and name == 'gravacao.weba' and path.endswith('.ogg')
    assert open(path, 'rb').read(4) == b'OggS'


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'), reason='ffmpeg ausente')
def test_chrome_recording_becomes_ogg_starting_at_zero(isolated_outbox):
    # Gravação real do MediaRecorder do Chrome (tom sintético de 440 Hz): sem CodecDelay e com tempos irregulares.
    # A conversão antiga gerava Ogg com início negativo (-96) e o WhatsApp do celular dizia "há algo errado com o arquivo".
    source = Path(__file__).parent / 'fixtures' / 'chrome-recording.weba'
    path, _, _, _ = outbound.snapshot(io.BytesIO(source.read_bytes()), 'gravacao.weba', 'audio')
    probe = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=start_pts,channels', '-of', 'csv=p=0', path], capture_output=True, text=True, check=True).stdout.split()
    assert probe == ['1,0'] or probe == ['0,1']


@pytest.mark.asyncio
async def test_agent_attachment_requires_grant_and_stays_pending(isolated_outbox, tmp_path):
    store = AccessStore(tmp_path / 'manager.db')
    agent, token = store.create_agent('Agent')
    jid = '123@s.whatsapp.net'
    source = outbound.AGENT_INPUT / 'proposta.pdf'
    source.write_bytes(b'%PDF-test')
    service = SecureService(store, token, tmp_path / 'messages.db')
    with pytest.raises(PermissionError): await service.request_file(jid, str(source), 'document')
    store.grant(agent, 'send_document', jid)
    response = await service.request_file(jid, str(source), 'document', 'Arquivo')
    with store.connect() as db:
        row = db.execute('SELECT status, media_path, media_sha256, media_kind FROM send_requests WHERE id = ?', (response['request_id'],)).fetchone()
    assert row[0] == 'pending' and row[3] == 'document'
    assert outbound.verify_snapshot(row[1], row[2]) == row[1]
