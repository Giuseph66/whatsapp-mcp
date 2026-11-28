"""Fila persistente de transcrição local, sem provedores externos."""
import asyncio
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

from access import AccessStore
from media import MediaService, MediaError, JID, MESSAGE_ID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'whatsapp-mcp-server'))
import transcription as upstream

WHISPER_DIR = Path.home() / '.local/share/whatsapp-mcp-whisper'
MODEL = WHISPER_DIR / 'models/ggml-base.bin'
WHISPER = WHISPER_DIR / 'build/bin/whisper-cli'
MAX_AUDIO = 20 * 1024 * 1024


def enqueue(store: AccessStore, media: MediaService, jid: str, message_id: str) -> dict:
    kind, _ = media._message(jid, message_id)
    if kind != 'audio':
        raise ValueError('A mensagem não é um áudio')
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT status, text FROM transcriptions WHERE chat_jid = ? AND message_id = ?', (jid, message_id)).fetchone()
        if row and row[0] != 'error':
            return {'status': row[0], 'text': row[1]}
        db.execute("INSERT INTO transcriptions (chat_jid, message_id, status) VALUES (?, ?, 'pending') ON CONFLICT(chat_jid, message_id) DO UPDATE SET status='pending', text=NULL, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')", (jid, message_id))
    return {'status': 'pending', 'text': None}


def get(store: AccessStore, jid: str, message_id: str) -> dict | None:
    if not isinstance(jid, str) or len(jid) > 120 or not JID.fullmatch(jid) or not isinstance(message_id, str) or not MESSAGE_ID.fullmatch(message_id):
        raise ValueError('Identificador inválido')
    with store.connect() as db:
        row = db.execute('SELECT status, text, model, updated_at FROM transcriptions WHERE chat_jid = ? AND message_id = ?', (jid, message_id)).fetchone()
    return dict(zip(('status', 'text', 'model', 'updated_at'), row)) if row else None


def search(store: AccessStore, query: str, jid: str = '', status: str = '', limit: int = 50, page: int = 0) -> list[dict]:
    if not isinstance(query, str) or len(query) > 200 or not isinstance(jid, str) or len(jid) > 120 or (jid and not JID.fullmatch(jid)) or status not in ('', 'pending', 'processing', 'done', 'error') or type(limit) is not int or not 1 <= limit <= 50 or type(page) is not int or not 0 <= page <= 10000:
        raise ValueError('Filtro inválido')
    with store.connect() as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("SELECT chat_jid, message_id, status, text, model, updated_at FROM transcriptions WHERE (? = '' OR chat_jid = ?) AND (? = '' OR status = ?) AND (? = '' OR instr(lower(coalesce(text,'')), lower(?)) > 0 OR instr(coalesce(text,''), ?) > 0) ORDER BY updated_at DESC LIMIT ? OFFSET ?", (jid, jid, status, status, query, query, query, limit, page * limit)).fetchall()
    return [dict(row) for row in rows]


def recognize(source: Path, work: Path) -> str:
    if not WHISPER.is_file() or not MODEL.is_file() or not shutil.which('ffmpeg'):
        raise RuntimeError('Transcrição local indisponível')
    wav = work / 'decoded.wav'
    command = upstream.decode_command(source, wav)
    index = command.index('-i')
    command[index:index] = ['-protocol_whitelist', 'file,pipe']
    decoded = upstream.run_command(command, timeout=60)
    if decoded.returncode or not wav.is_file():
        raise RuntimeError('Não foi possível decodificar o áudio')
    command = [str(WHISPER), '-m', str(MODEL), '-l', 'pt', '-nt', '-t', '2', '-f', str(wav)]
    result = upstream.run_command(command, timeout=300)
    text = upstream.normalise(result.stdout.decode(errors='replace'))
    if result.returncode or not text:
        raise RuntimeError('Não foi possível transcrever o áudio')
    return text


async def process_one(store: AccessStore, media: MediaService) -> bool:
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("SELECT chat_jid, message_id FROM transcriptions WHERE status = 'pending' ORDER BY created_at LIMIT 1").fetchone()
        if not row:
            return False
        jid, message_id = row
        db.execute("UPDATE transcriptions SET status='processing', updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE chat_jid=? AND message_id=?", (jid, message_id))
    try:
        file, kind, mime, _, size = await media.open(jid, message_id)
        with file:
            if kind != 'audio' or not mime.startswith('audio/') or size > MAX_AUDIO:
                raise ValueError('Áudio indisponível ou excede o limite')
            with tempfile.TemporaryDirectory(prefix='transcricao-', dir=media.store) as tmp:
                source = Path(tmp) / 'audio'
                fd = os.open(source, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, 'wb') as out:
                    shutil.copyfileobj(file, out, 64 * 1024)
                text = await asyncio.to_thread(recognize, source, Path(tmp))
        with store.connect() as db:
            db.execute("UPDATE transcriptions SET status='done', text=?, model=?, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE chat_jid=? AND message_id=?", (text, MODEL.name, jid, message_id))
    except (OSError, ValueError, RuntimeError, upstream.TranscriptionError, MediaError):
        with store.connect() as db:
            db.execute("UPDATE transcriptions SET status='error', updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE chat_jid=? AND message_id=?", (jid, message_id))
    return True


async def worker(store: AccessStore, media: MediaService) -> None:
    with store.connect() as db:
        db.execute("UPDATE transcriptions SET status='pending' WHERE status='processing'")
    while True:
        try:
            if not await process_one(store, media):
                await asyncio.sleep(3)
        except sqlite3.Error:
            await asyncio.sleep(3)
