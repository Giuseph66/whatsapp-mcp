"""Fila persistente de transcrição local, sem provedores externos."""
import asyncio
import os
import re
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
            if row[0] in ('pending', 'processing'):
                db.execute("UPDATE transcriptions SET origin='manual',auto_since=NULL WHERE chat_jid=? AND message_id=?", (jid, message_id))
            return {'status': row[0], 'text': row[1]}
        db.execute("INSERT INTO transcriptions (chat_jid, message_id, status) VALUES (?, ?, 'pending') ON CONFLICT(chat_jid, message_id) DO UPDATE SET status='pending', text=NULL, origin='manual', auto_since=NULL, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')", (jid, message_id))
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


def available_models() -> list[str]:
    directory = MODEL.parent
    if not directory.is_dir():
        return []
    return sorted(path.name for path in directory.glob('ggml-*.bin') if re.fullmatch(r'ggml-[a-zA-Z0-9_.-]+\.bin', path.name) and not path.is_symlink() and path.is_file())


def selected_model(store: AccessStore) -> Path:
    with store.connect() as db:
        row = db.execute("SELECT value FROM settings WHERE key='transcription_model'").fetchone()
    name = row[0] if row else MODEL.name
    if name not in available_models():
        raise ValueError('Modelo local indisponível')
    return MODEL.parent / name


def set_model(store: AccessStore, name: str) -> None:
    if not isinstance(name, str) or name not in available_models():
        raise ValueError('Modelo local inválido')
    with store.connect() as db:
        db.execute("INSERT INTO settings(key,value) VALUES ('transcription_model',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (name,))
        db.execute("INSERT INTO audit_events(actor,action,target,status) VALUES ('admin','transcription.model',?,'success')", (name,))


def recognize(source: Path, work: Path, model: Path = MODEL) -> str:
    if not WHISPER.is_file() or not model.is_file() or not shutil.which('ffmpeg'):
        raise RuntimeError('Transcrição local indisponível')
    wav = work / 'decoded.wav'
    command = upstream.decode_command(source, wav)
    index = command.index('-i')
    command[index:index] = ['-protocol_whitelist', 'file,pipe']
    decoded = upstream.run_command(command, timeout=60)
    if decoded.returncode or not wav.is_file():
        raise RuntimeError('Não foi possível decodificar o áudio')
    command = [str(WHISPER), '-m', str(model), '-l', 'pt', '-nt', '-t', '2', '-f', str(wav)]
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
                model = selected_model(store)
                text = await asyncio.to_thread(recognize, source, Path(tmp), model)
        with store.connect() as db:
            current = db.execute('SELECT t.origin,coalesce(p.auto_transcribe,0),t.auto_since,p.auto_since FROM transcriptions t LEFT JOIN contact_profiles p ON p.chat_jid=t.chat_jid WHERE t.chat_jid=? AND t.message_id=?', (jid,message_id)).fetchone()
            if current and current[0] == 'automatic' and (not current[1] or current[2] != current[3]):
                db.execute('DELETE FROM transcriptions WHERE chat_jid=? AND message_id=?', (jid,message_id))
            else:
                db.execute("UPDATE transcriptions SET status='done', text=?, model=?, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE chat_jid=? AND message_id=?", (text, model.name, jid, message_id))
    except (OSError, ValueError, RuntimeError, upstream.TranscriptionError, MediaError):
        with store.connect() as db:
            db.execute("UPDATE transcriptions SET status='error', updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE chat_jid=? AND message_id=?", (jid, message_id))
    return True


def scan_auto(store: AccessStore, media: MediaService) -> int:
    """Enfileira somente áudios recebidos após a ativação explícita do contato."""
    with store.connect() as db:
        profiles = db.execute('SELECT chat_jid,auto_after_rowid,auto_since FROM contact_profiles WHERE auto_transcribe=1').fetchall()
    if not profiles or not (media.store / 'messages.db').is_file():
        return 0
    queued = 0
    with sqlite3.connect((media.store / 'messages.db').resolve().as_uri() + '?mode=ro', uri=True) as source:
        for jid, cursor, since in profiles:
            rows = source.execute("SELECT rowid,id,media_type,is_from_me,coalesce(julianday(timestamp)>=julianday(?),0) FROM messages WHERE chat_jid=? AND rowid>? ORDER BY rowid LIMIT 100", (since, jid, cursor)).fetchall()
            if not rows:
                continue
            with store.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                current = db.execute('SELECT auto_transcribe,auto_after_rowid,auto_since FROM contact_profiles WHERE chat_jid=?', (jid,)).fetchone()
                if not current or not current[0] or current[1] != cursor or current[2] != since:
                    continue
                for _, message_id, kind, from_me, is_new in rows:
                    if kind == 'audio' and not from_me and is_new and isinstance(message_id, str) and MESSAGE_ID.fullmatch(message_id):
                        queued += db.execute("INSERT OR IGNORE INTO transcriptions(chat_jid,message_id,status,origin,auto_since) VALUES (?,?,'pending','automatic',?)", (jid, message_id, since)).rowcount
                db.execute('UPDATE contact_profiles SET auto_after_rowid=? WHERE chat_jid=?', (rows[-1][0], jid))
    return queued


async def worker(store: AccessStore, media: MediaService) -> None:
    with store.connect() as db:
        db.execute("UPDATE transcriptions SET status='pending' WHERE status='processing'")
    while True:
        try:
            if not await process_one(store, media):
                scan_auto(store, media)
                await asyncio.sleep(3)
        except sqlite3.Error:
            await asyncio.sleep(3)
