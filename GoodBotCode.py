"""Validated Python source updates; never execute source on the host."""
import hashlib
import os
import stat
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
import GoodBotHands as hands

class SourceError(ValueError):
    """Indicate invalid Python source or source line encoding."""
    pass


def source_bytes(lines):
    """Encode one string per physical line and check syntax within the size limit."""
    if not isinstance(lines, list) or not lines or not all(isinstance(x, str) for x in lines):
        raise SourceError('Supply source as an array of individual strings, one per physical line.')
    if any('\n' in x or '\r' in x for x in lines):
        raise SourceError('Each array element must contain exactly one physical line.')
    text = '\n'.join(lines) + '\n'
    data = text.encode('utf-8')
    if len(data) > hands.MAX_FILE_SIZE:
        raise SourceError('Source exceeds size limit.')
    try:
        compile(data, '<workspace source>', 'exec')
    except (SyntaxError, ValueError) as error:
        raise SourceError(f'Invalid Python source: {error}. Use separate array elements for physical lines; preserve escapes inside Python string literals.') from error
    return data


def source_target(path):
    """Resolve an authorized Python target and check backup preconditions."""
    target = hands.safe_path(path)
    if target.suffix != '.py':
        raise PermissionError('Source tool only supports .py files.')
    # Refuse symlink components and multiply-linked existing files.
    current = hands.WORKSPACE
    for part in Path(path).parts:
        current = current / part
        if current.is_symlink():
            raise PermissionError('Symlink source paths are not allowed.')
    if target.exists():
        info = target.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise PermissionError('Source must be a regular, single-link file.')
        if info.st_size > hands.MAX_FILE_SIZE:
            raise ValueError('Existing source exceeds size limit.')
    if not target.parent.is_dir():
        raise FileNotFoundError('Create the parent directory first.')
    return target


def write_python(path, lines):
    """Back up changed source and atomically replace it with validated bytes."""
    data = source_bytes(lines)
    target = source_target(path)
    backup = None
    if target.exists():
        old = target.read_bytes()
        if old == data:
            return 'Source unchanged; no backup needed.'
        folder = hands.LOG_DIR / 'source_backups'
        folder.mkdir(mode=0o700, exist_ok=True)
        backup = folder / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S') + '-' + uuid4().hex + '-' + target.name + '.bak')
        with backup.open('xb') as f:
            f.write(old)
        hands.log_action('BACKUP_SOURCE', f'{path} -> {backup.name}')
    fd, tmp = tempfile.mkstemp(prefix='.goodbot-', dir=target.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    hands.log_action('WRITE_PYTHON', path)
    return f'Source saved: {path}; SHA256={hashlib.sha256(data).hexdigest()}; backup={backup.name if backup else "none"}'
