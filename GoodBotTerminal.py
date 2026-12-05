"""Run workspace Python under Linux isolation and collect bounded execution evidence."""

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import GoodBotHands as hands

TIMEOUT_SECONDS = 15
MAX_OUTPUT_BYTES = 65536
MEMORY_LIMIT = 1024 * 1024 * 1024
BWRAP = Path('/usr/bin/bwrap')
PRLIMIT = Path('/usr/bin/prlimit')
VENV = Path(sys.prefix).resolve()


def validate_environment():
    """Require the installed sandbox tools and an active virtual environment."""
    if not BWRAP.is_file() or not PRLIMIT.is_file():
        raise RuntimeError('Bubblewrap or prlimit is missing.')
    if sys.prefix == sys.base_prefix:
        raise RuntimeError('Activate the virtual environment.')
    if not (VENV / 'bin/python').exists():
        raise RuntimeError('Virtual environment Python not found.')


def build_command(path, *, workspace=None):
    """Build the sandbox command for a Python file under a trusted workspace root."""
    validate_environment()
    if workspace is None:
        workspace = hands.WORKSPACE
        target = hands.safe_path(path)
    else:
        workspace = Path(workspace).resolve(strict=True)
        requested = Path(path)
        if requested.is_absolute():
            raise PermissionError('Absolute paths are not allowed.')
        target = (workspace / requested).resolve(strict=True)
        if not target.is_relative_to(workspace):
            raise PermissionError('Access outside workspace denied.')
    if target.suffix != '.py':
        raise PermissionError('Only Python files may be executed.')
    if not target.is_file():
        raise FileNotFoundError('Python file does not exist.')
    if target.stat().st_size > hands.MAX_FILE_SIZE:
        raise ValueError('Python file exceeds size limit.')
    relative = target.relative_to(workspace.resolve())
    return [
        str(BWRAP),
        '--unshare-all', '--unshare-user', '--disable-userns',
        '--die-with-parent', '--new-session', '--cap-drop', 'ALL',
        '--clearenv',
        '--ro-bind', '/usr', '/usr',
        '--symlink', 'usr/lib', '/lib',
        '--symlink', 'usr/lib64', '/lib64',
        '--symlink', 'usr/bin', '/bin',
        '--proc', '/proc', '--dev', '/dev',
        '--size', '16777216', '--tmpfs', '/tmp',
        '--ro-bind', str(VENV), '/runtime',
        '--ro-bind', str(workspace.resolve()), '/work',
        '--setenv', 'HOME', '/tmp',
        '--setenv', 'PATH', '/runtime/bin:/usr/bin',
        '--setenv', 'LANG', 'C.UTF-8',
        '--setenv', 'SDL_VIDEODRIVER', 'dummy',
        '--setenv', 'SDL_AUDIODRIVER', 'dummy',
        '--setenv', 'PYGAME_HIDE_SUPPORT_PROMPT', '1',
        '--chdir', str(Path('/work') / relative.parent),
        '--remount-ro', '/', '--',
        '/usr/bin/prlimit',
        f'--as={MEMORY_LIMIT}', '--cpu=12',
        f'--fsize={MAX_OUTPUT_BYTES}', '--nofile=128',
        '--nproc=256', '--core=0', '--',
        '/runtime/bin/python', '-B', '-u',
        str(Path('/work') / relative),
    ]


def run_python(path):
    """Execute the sandbox command and return bounded stdout, stderr, and exit data."""
    command = build_command(path)
    started = time.monotonic()
    timed_out = False
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        process = subprocess.Popen(
            command, stdin=subprocess.DEVNULL,
            stdout=stdout, stderr=stderr, shell=False,
            start_new_session=True, close_fds=True,
        )
        try:
            process.wait(timeout=TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
        except BaseException:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            raise
        stdout.seek(0)
        stderr.seek(0)
        output = stdout.read(3000).decode('utf-8', errors='replace')
        errors = stderr.read(3000).decode('utf-8', errors='replace')
    report = {
        'path': path,
        'exit_code': process.returncode,
        'timed_out': timed_out,
        'stdout': output,
        'stderr': errors,
        'elapsed_seconds': round(time.monotonic() - started, 3),
    }
    hands.log_action('RUN_PYTHON', path)
    return json.dumps(report, ensure_ascii=True)
