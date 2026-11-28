"""Cópias privadas e limitadas de anexos a serem aprovados."""
import hashlib
import os
import re
import stat
import subprocess
import uuid
from pathlib import Path
from typing import BinaryIO

MAX_BYTES = 20 * 1024 * 1024
OUTBOX = Path.home() / '.local/share/whatsapp-mcp/outbox'
AGENT_INPUT = OUTBOX / 'agent-input'
SNAPSHOTS = OUTBOX / 'manager-snapshots'
KINDS = {
    'image': {'.jpg', '.jpeg', '.png', '.gif', '.webp'},
    'video': {'.mp4', '.mov', '.avi'},
    'audio': {'.ogg', '.mp3', '.wav', '.m4a', '.opus', '.aac', '.flac', '.weba'},  # .weba: gravação do navegador (webm/opus)
}


def classify(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    for kind, extensions in KINDS.items():
        if ext in extensions:
            return kind
    return 'document'


def private_dirs() -> None:
    for path in (OUTBOX, AGENT_INPUT, SNAPSHOTS):
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
        if path.is_symlink() or not path.is_dir() or path.stat().st_mode & 0o077:
            raise ValueError('Diretório de anexos deve ser privado e não pode ser um link simbólico')


def open_agent_input(path: str) -> tuple[BinaryIO, str]:
    private_dirs()
    candidate = Path(path)
    if not candidate.is_absolute() or candidate.is_symlink():
        raise ValueError('Arquivo deve estar no diretório de entrada autorizado')
    resolved = candidate.resolve(strict=True)
    if not resolved.is_relative_to(AGENT_INPUT.resolve()):
        raise ValueError('Arquivo fora do diretório de entrada autorizado')
    fd = os.open(candidate, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        opened = Path(f'/proc/self/fd/{fd}').resolve(strict=True)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES or not opened.is_relative_to(AGENT_INPUT.resolve()):
            raise ValueError('Arquivo inválido ou grande demais')
        return os.fdopen(fd, 'rb'), candidate.name
    except BaseException:
        os.close(fd)
        raise


def snapshot(source: BinaryIO, filename: str, kind: str) -> tuple[str, str, str, str]:
    private_dirs()
    clean = re.sub(r'[^\w. -]', '_', Path(filename).name, flags=re.UNICODE).strip(' .')[:100] or 'arquivo'
    extension = Path(clean).suffix.lower()
    if len(extension) > 12 or not re.fullmatch(r'(\.[a-z0-9]{1,11})?', extension):
        raise ValueError('Extensão inválida')
    actual = classify(clean)
    if kind != actual:
        raise ValueError('Tipo de arquivo incompatível com o envio escolhido')
    target = SNAPSHOTS / (uuid.uuid4().hex + '_' + clean)
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o600)
    try:
        total = 0
        with os.fdopen(fd, 'wb') as output:
            while chunk := source.read(64 * 1024):
                total += len(chunk)
                if total > MAX_BYTES:
                    raise ValueError('Anexo excede 20 MiB')
                output.write(chunk)
        if not total:
            raise ValueError('Anexo vazio')
        if kind in ('image', 'video'):
            from media import media_mime
            with target.open('rb') as image:
                if media_mime(kind, image.read(32)) == 'application/octet-stream':
                    raise ValueError('Conteúdo do anexo incompatível com a extensão')
        if kind == 'audio':
            converted = SNAPSHOTS / (uuid.uuid4().hex + '.ogg')
            try:
                secure_fd = os.open(converted, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_CLOEXEC, 0o600)
                os.close(secure_fd)
                # asetpts=N/SR/TB: gravações do navegador (WebM) começam fora do zero e têm tempos irregulares;
                # sem renumerar, o Ogg sai com início negativo/deslocado e o WhatsApp do celular recusa o áudio.
                subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-protocol_whitelist', 'file,pipe', '-i', str(target), '-vn', '-af', 'asetpts=N/SR/TB', '-ac', '1', '-c:a', 'libopus', '-b:a', '32k', '-ar', '24000', '-map_metadata', '-1', '-fs', str(MAX_BYTES), '-y', str(converted)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60, check=True)
                if not converted.is_file() or not 0 < converted.stat().st_size <= MAX_BYTES:
                    raise ValueError('Áudio convertido inválido')
                os.chmod(converted, 0o600)
                target.unlink()
                target = converted
            except (OSError, subprocess.SubprocessError):
                converted.unlink(missing_ok=True)
                raise ValueError('Não foi possível converter o áudio') from None
            except BaseException:
                converted.unlink(missing_ok=True)
                raise
        with target.open('rb') as data:
            digest = hashlib.file_digest(data, 'sha256').hexdigest()
        return str(target), clean, digest, kind
    except BaseException:
        target.unlink(missing_ok=True)
        raise


def verify_snapshot(path: str, expected: str) -> str:
    private_dirs()
    target = Path(path)
    if target.is_symlink() or not target.resolve(strict=True).is_relative_to(SNAPSHOTS.resolve()):
        raise ValueError('Anexo inválido')
    fd = os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as file:
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES or hashlib.file_digest(file, 'sha256').hexdigest() != expected:
            raise ValueError('Anexo foi alterado')
    return str(target)
