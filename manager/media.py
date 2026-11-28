"""Acesso autenticado a mídias retornadas pelo bridge local."""
from __future__ import annotations

import os
import asyncio
import hashlib
import subprocess
import tempfile
import re
import sqlite3
import stat
from contextlib import closing
from pathlib import Path
from typing import BinaryIO, Callable
from urllib.parse import quote

import httpx
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse

JID = re.compile(r'^[0-9]+(?:-[0-9]+)?@(s\.whatsapp\.net|lid|g\.us)$')
MESSAGE_ID = re.compile(r'^[A-Za-z0-9_-]{1,160}$')
MEDIA_TYPES = frozenset({'image', 'video', 'audio', 'sticker', 'document'})
CHUNK_SIZE = 64 * 1024


class MediaError(Exception):
    def __init__(self, message: str, status_code: int = 404):
        super().__init__(message)
        self.status_code = status_code


def media_mime(kind: str, header: bytes) -> str:
    """Never render active content such as HTML or SVG inline."""
    if kind in ('image', 'sticker'):
        if header.startswith(b'\xff\xd8\xff'):
            return 'image/jpeg'
        if header.startswith(b'\x89PNG\r\n\x1a\n'):
            return 'image/png'
        if header.startswith((b'GIF87a', b'GIF89a')):
            return 'image/gif'
        if header.startswith(b'RIFF') and header[8:12] == b'WEBP':
            return 'image/webp'
    elif kind == 'audio':
        if header.startswith(b'OggS'):
            return 'audio/ogg'
        if header.startswith(b'RIFF') and header[8:12] == b'WAVE':
            return 'audio/wav'
        if header.startswith(b'fLaC'):
            return 'audio/flac'
        if header.startswith(b'ID3') or (len(header) > 1 and header[0] == 0xff and header[1] & 0xe0 == 0xe0):
            return 'audio/mpeg'
        if len(header) >= 12 and header[4:8] == b'ftyp':
            return 'audio/mp4'
        if header.startswith(b'\x1aE\xdf\xa3'):
            return 'audio/webm'
    elif kind == 'video':
        if header.startswith(b'RIFF') and header[8:12] == b'AVI ':
            return 'video/x-msvideo'
        if len(header) >= 12 and header[4:8] == b'ftyp':
            return 'video/mp4'
        if header.startswith(b'\x1aE\xdf\xa3'):
            return 'video/webm'
    return 'application/octet-stream'


def content_disposition(kind: str, mime: str, filename: str | None) -> str:
    if kind != 'document' and mime != 'application/octet-stream':
        return 'inline'
    # Sender-controlled names may contain paths, quotes, controls or Unicode.
    name = (filename or 'arquivo').replace('\\', '/').rsplit('/', 1)[-1]
    name = ''.join(c for c in name if c.isprintable() and c not in '\r\n').strip(' .')[:150] or 'arquivo'
    return "attachment; filename=\"arquivo\"; filename*=UTF-8''" + quote(name, safe='')


def byte_range(header: str | None, size: int) -> tuple[int, int, bool]:
    if header is None:
        return 0, size - 1, False
    if len(header) > 128:
        raise MediaError('Intervalo inválido', 416)
    match = re.fullmatch(r'bytes=(\d*)-(\d*)', header.strip())
    if not match or size == 0 or not any(match.groups()):
        raise MediaError('Intervalo inválido', 416)
    first, last = match.groups()
    if first:
        start = int(first)
        end = min(int(last), size - 1) if last else size - 1
        if start >= size or end < start:
            raise MediaError('Intervalo inválido', 416)
    else:
        length = int(last)
        if length <= 0:
            raise MediaError('Intervalo inválido', 416)
        start, end = max(0, size - length), size - 1
    return start, end, True


def stream_file(file: BinaryIO, start: int, count: int):
    try:
        file.seek(start)
        while count > 0:
            chunk = file.read(min(CHUNK_SIZE, count))
            if not chunk:
                break
            count -= len(chunk)
            yield chunk
    finally:
        file.close()


class MediaService:
    def __init__(self, store: Path, transport: httpx.AsyncBaseTransport | None = None):
        self.store = Path(store).absolute()
        self.transport = transport
        self._audio_lock = asyncio.Lock()

    def _message(self, jid: str, message_id: str) -> tuple[str, str | None]:
        if len(jid) > 120 or not JID.fullmatch(jid) or not MESSAGE_ID.fullmatch(message_id):
            raise MediaError('Mensagem inválida', 400)
        try:
            db_path = (self.store / 'messages.db').absolute()
            with closing(sqlite3.connect(db_path.as_uri() + '?mode=ro', uri=True)) as db:
                row = db.execute('SELECT media_type, filename FROM messages WHERE id = ? AND chat_jid = ?', (message_id, jid)).fetchone()
        except sqlite3.Error as exc:
            raise MediaError('Banco de mensagens indisponível', 503) from exc
        if not row or row[0] not in MEDIA_TYPES:
            raise MediaError('Mídia não encontrada')
        return row[0], row[1]

    def _root_fd(self) -> int:
        return os.open(self.store, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)

    async def open(self, jid: str, message_id: str) -> tuple[BinaryIO, str, str, str | None, int]:
        """Validate identity, ask bridge to retrieve, and open under store without following symlinks.

        Caller must enforce authorization for this exact conversation before invoking.
        """
        kind, name = self._message(jid, message_id)
        root_fd = chat_fd = None
        try:
            root_fd = self._root_fd()
            token_fd = os.open('.bridge-token', os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=root_fd)
            with os.fdopen(token_fd, 'r', encoding='utf-8') as token_file:
                token = token_file.read(1025).strip()
            if not token or len(token) > 1024:
                raise MediaError('Bridge indisponível', 503)
            async with httpx.AsyncClient(transport=self.transport, trust_env=False, timeout=60) as client:
                response = await client.post('http://127.0.0.1:8080/api/download', json={'message_id': message_id, 'chat_jid': jid}, headers={'Authorization': 'Bearer ' + token})
                response.raise_for_status()
                result = response.json()
            if not isinstance(result, dict) or not result.get('success') or not isinstance(result.get('path'), str):
                raise MediaError('Mídia indisponível no WhatsApp', 404)
            returned = Path(result['path'])
            if not returned.is_absolute():
                raise MediaError('Caminho de mídia inválido', 502)
            try:
                parts = returned.relative_to(self.store).parts
            except ValueError as exc:
                raise MediaError('Caminho de mídia inválido', 502) from exc
            pattern = re.compile(r'^' + re.escape(kind) + r'_\d{8}_\d{6}_' + re.escape(message_id) + r'(?:\.[A-Za-z0-9]+)?$')
            if len(parts) != 2 or parts[0] != jid or not pattern.fullmatch(parts[1]):
                raise MediaError('Caminho de mídia inválido', 502)
            chat_fd = os.open(parts[0], os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=root_fd)
            fd = os.open(parts[1], os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK, dir_fd=chat_fd)
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                os.close(fd)
                raise MediaError('Mídia inválida', 502)
            file = os.fdopen(fd, 'rb')
            try:
                size = os.fstat(file.fileno()).st_size
                mime = media_mime(kind, file.read(32))
                file.seek(0)
                return file, kind, mime, name, size
            except BaseException:
                file.close()
                raise
        except MediaError:
            raise
        except (OSError, httpx.HTTPError, ValueError, TypeError) as exc:
            raise MediaError('Mídia indisponível; tente novamente mais tarde', 503) from exc
        finally:
            if chat_fd is not None:
                os.close(chat_fd)
            if root_fd is not None:
                os.close(root_fd)


    async def compatible_audio(self, source: BinaryIO, jid: str, message_id: str) -> tuple[BinaryIO, int]:
        key = hashlib.sha256((jid + '\0' + message_id).encode()).hexdigest()
        try:
            async with self._audio_lock:
                return await asyncio.to_thread(self._convert_or_open, source, key)
        finally:
            source.close()

    def _convert_or_open(self, source: BinaryIO, key: str) -> tuple[BinaryIO, int]:
        cache = self.store / '.compatible-audio'
        cache.mkdir(mode=0o700, exist_ok=True)
        if cache.is_symlink() or not cache.is_dir() or cache.stat().st_mode & 0o077:
            raise MediaError('Cache de áudio indisponível', 503)
        path = cache / (key + '.mp3')
        def open_cache():
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size < 19 * 1024 * 1024:
                os.close(fd)
                raise MediaError('Áudio compatível inválido', 503)
            return os.fdopen(fd, 'rb'), info.st_size
        try:
            return open_cache()
        except FileNotFoundError:
            pass
        source.seek(0)
        os.lseek(source.fileno(), 0, os.SEEK_SET)
        fd, temp_name = tempfile.mkstemp(prefix='audio-', suffix='.mp3', dir=cache)
        os.close(fd)
        try:
            result = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-protocol_whitelist', 'file,pipe', '-i', 'pipe:0', '-vn', '-c:a', 'libmp3lame', '-q:a', '4', '-fs', str(20 * 1024 * 1024), '-y', temp_name], stdin=source, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90, check=False)
            size = os.stat(temp_name).st_size
            if result.returncode or not 0 < size < 19 * 1024 * 1024:
                raise MediaError('Não foi possível preparar áudio compatível', 503)
            os.replace(temp_name, path)
            return open_cache()
        except (OSError, subprocess.SubprocessError) as exc:
            raise MediaError('Não foi possível preparar áudio compatível', 503) from exc
        finally:
            try:
                os.unlink(temp_name)
            except FileNotFoundError:
                pass


def make_media_endpoint(service: MediaService, authenticated: Callable[[Request], bool]):
    async def endpoint(request: Request) -> Response:
        if not authenticated(request):
            return JSONResponse({'error': 'Não autenticado'}, status_code=401)
        try:
            jid, message_id = request.query_params.get('chat_jid', ''), request.query_params.get('message_id', '')
            file, kind, mime, name, size = await service.open(jid, message_id)
            audio_format = request.query_params.get('format', '')
            if audio_format:
                if audio_format != 'mp3' or kind != 'audio':
                    file.close()
                    raise MediaError('Formato solicitado inválido', 400)
                file, size = await service.compatible_audio(file, jid, message_id)
                mime = 'audio/mpeg'
            try:
                start, end, partial = byte_range(request.headers.get('range'), size)
            except MediaError as exc:
                file.close()
                return Response(status_code=exc.status_code, headers={'Content-Range': f'bytes */{size}'})
            headers = {
                'Accept-Ranges': 'bytes',
                'Content-Length': str(max(0, end - start + 1)),
                'Content-Disposition': content_disposition(kind, mime, name),
                'X-Content-Type-Options': 'nosniff',
                'Content-Security-Policy': "default-src 'none'; sandbox",
                'Cache-Control': 'no-store',
            }
            if partial:
                headers['Content-Range'] = f'bytes {start}-{end}/{size}'
            return StreamingResponse(stream_file(file, start, max(0, end - start + 1)), status_code=206 if partial else 200, headers=headers, media_type=mime)
        except MediaError as exc:
            return JSONResponse({'error': str(exc)}, status_code=exc.status_code)
    return endpoint
