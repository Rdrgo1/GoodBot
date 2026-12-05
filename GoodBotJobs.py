"""Admit narrow development jobs and independently verify exact candidate patches."""

import difflib
import hashlib
import os
import re
import resource
import signal
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from GoodBotTerminal import TIMEOUT_SECONDS, build_command

ROOT = Path(__file__).resolve().parent
PATH_PATTERN = r'^examples/[a-z][a-z0-9_]{0,47}\.py$'


class AttemptStopped(RuntimeError):
    """Signal cancellation or exhaustion of an attempt's wall-clock budget."""


class Contract(BaseModel):
    """Reject extra fields and implicit coercion at job boundaries."""

    model_config = ConfigDict(strict=True, extra='forbid', frozen=True)


class Case(Contract):
    """Define a trusted command-line input and its expected standard output."""

    args: tuple[Annotated[str, Field(max_length=256)], ...] = Field(max_length=12)
    stdout: str = Field(max_length=1000)


class Budget(Contract):
    """Bound generation, attempt count, and each subprocess wall-clock run."""

    attempts: int = Field(default=1, ge=1, le=3)
    inference_seconds: float = Field(default=90.0, gt=0, le=180)
    case_seconds: float = Field(default=3.0, gt=0, le=TIMEOUT_SECONDS)
    tokens: int = Field(default=768, ge=64, le=2048)
    context: int = Field(default=4096, ge=2048, le=8192)


class Task(Contract):
    """Authorize a single fresh Python entry point and nonempty external checks."""

    objective: str = Field(min_length=1, max_length=4000)
    base: str = Field(pattern=r'^[a-f0-9]{40}$')
    path: str = Field(pattern=PATH_PATTERN)
    cases: tuple[Case, ...] = Field(min_length=1, max_length=12)
    budget: Budget = Field(default_factory=Budget)


class Proposal(Contract):
    """Describe the exact path and UTF-8 source the worker wants to create."""

    path: str = Field(max_length=256)
    source: str = Field(min_length=1, max_length=10000)


@dataclass(frozen=True)
class Execution:
    """Capture bounded process output, elapsed time, and child CPU consumption."""

    status: int
    stdout: bytes
    stderr: bytes
    elapsed_seconds: float
    cpu_seconds: float


@dataclass(frozen=True)
class Receipt:
    """Bind independently observed acceptance outcomes to task and artifact bytes."""

    base: str
    task_sha256: str
    patch_sha256: str
    outcomes: tuple[dict, ...]

    def status(self, task: Task, patch: bytes) -> str:
        """Compute verified success only from matching evidence and passing checks."""
        if (
            self.base == task.base
            and self.task_sha256 == digest(task.model_dump_json().encode())
            and self.patch_sha256 == digest(patch)
            and self.outcomes
            and len(self.outcomes) == len(task.cases)
            and all(item['status'] == 'passed' for item in self.outcomes)
        ):
            return 'verified_success'
        return 'unverified'


def digest(data: bytes) -> str:
    """Return the SHA-256 hex digest of immutable artifact bytes."""
    return hashlib.sha256(data).hexdigest()


def check_base(task: Task) -> None:
    """Require a local commit and a new path under a real or absent examples tree."""
    def git(*args):
        return subprocess.check_output(
            ['/usr/bin/git', *args], cwd=ROOT, env={'PATH': '/usr/bin:/bin'},
            stderr=subprocess.DEVNULL, timeout=5,
        )

    if git('cat-file', '-t', task.base).strip() != b'commit':
        raise ValueError('Base must name a commit.')
    if git('ls-tree', task.base, '--', task.path):
        raise PermissionError('The permitted file already exists at this base.')
    parent = git('ls-tree', task.base, '--', 'examples')
    if parent and not parent.startswith(b'040000 tree '):
        raise PermissionError('The examples path must be a directory.')


def run_process(command: list[str], timeout: float, cancelled: Event, *,
                output_limit: int = 4096) -> Execution:
    """Wait for a bounded child and kill its process group on stop or interruption."""
    if cancelled.is_set():
        raise AttemptStopped('cancelled')
    started = time.monotonic()
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    with tempfile.TemporaryFile(dir=ROOT / 'logs') as out, tempfile.TemporaryFile(dir=ROOT / 'logs') as err:
        with subprocess.Popen(
            command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=out, stderr=err,
            start_new_session=True, env={'PATH': '/usr/bin:/bin', 'PYTHONNOUSERSITE': '1'},
        ) as child:
            try:
                while True:
                    if cancelled.is_set():
                        raise AttemptStopped('cancelled')
                    remaining = timeout - (time.monotonic() - started)
                    if remaining <= 0:
                        raise AttemptStopped('timeout')
                    try:
                        status = child.wait(timeout=min(remaining, 0.05))
                        break
                    except subprocess.TimeoutExpired:
                        continue
                if cancelled.is_set():
                    raise AttemptStopped('cancelled')
            except BaseException:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.wait()
                raise
        out.seek(0)
        err.seek(0)
        after = resource.getrusage(resource.RUSAGE_CHILDREN)
        return Execution(
            status, out.read(output_limit + 1), err.read(output_limit + 1),
            time.monotonic() - started,
            after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime,
        )


def _new_file_diff(path: str, source: str) -> bytes:
    # Git patch lines are LF delimited, even when source contains Unicode separators.
    lines = [line + '\n' for line in source.split('\n')[:-1]]
    hunk = difflib.unified_diff([], lines, fromfile='/dev/null', tofile=f'b/{path}')
    header = f'diff --git a/{path} b/{path}\nnew file mode 100644\n'
    return (header + ''.join(hunk)).encode()


def candidate_patch(task: Task, proposal: Proposal) -> bytes:
    """Create a canonical new-file diff in a private, scoped checkout projection."""
    if proposal.path != task.path or not re.fullmatch(PATH_PATTERN, proposal.path):
        raise PermissionError('Proposal is outside the authorized path.')
    check_base(task)
    source = proposal.source
    if not source.endswith('\n'):
        source += '\n'
    if '\r' in source or '\x00' in source or len(source.encode()) > 10000:
        raise ValueError('Source must be bounded UTF-8 text with LF line endings.')
    compile(source, task.path, 'exec')
    with tempfile.TemporaryDirectory(prefix='job-worker-', dir=ROOT / 'logs') as work:
        target = Path(work) / task.path
        target.parent.mkdir()
        target.write_text(source, encoding='utf-8')
        return _new_file_diff(task.path, target.read_text(encoding='utf-8'))


def verify(task: Task, patch: bytes, cancelled: Event) -> Receipt:
    """Apply the canonical patch in a separate checkout and compare sandbox output externally."""
    check_base(task)
    # Decode only the supported new-file diff. External callers cannot pass Git options,
    # unsupported patch records or additional paths to a parser with write capability.
    if len(patch) > 12000:
        raise ValueError('Candidate patch exceeds the size limit.')
    text = patch.decode('utf-8')
    lines = text.split('\n')[:-1]
    if len(lines) < 6 or any(not line.startswith('+') for line in lines[5:]):
        raise ValueError('Expected a canonical one-file addition.')
    source = ''.join(line[1:] + '\n' for line in lines[5:])
    if ('\r' in source or '\x00' in source or len(source.encode()) > 10000
            or _new_file_diff(task.path, source) != patch):
        raise ValueError('Candidate patch is outside the authorized format.')

    outcomes = []
    for case in task.cases:
        started = time.monotonic()
        try:
            with tempfile.TemporaryDirectory(prefix='job-verify-', dir=ROOT / 'logs') as work:
                target = Path(work) / task.path
                target.parent.mkdir()
                target.write_bytes(source.encode())
                result = run_process(
                    build_command(task.path, workspace=work) + list(case.args),
                    task.budget.case_seconds, cancelled,
                )
        except AttemptStopped as stop:
            outcomes.append({'status': str(stop), 'elapsed_seconds': time.monotonic() - started})
            break
        setup_failed = result.status != 0 and result.stderr.lstrip().startswith((b'bwrap:', b'prlimit:'))
        passed = result.status == 0 and result.stdout == case.stdout.encode() and not result.stderr
        outcomes.append({
            'status': 'sandbox_error' if setup_failed else 'passed' if passed else 'failed',
            'exit_code': result.status,
            'elapsed_seconds': result.elapsed_seconds,
            'cpu_seconds': result.cpu_seconds,
        })
    if cancelled.is_set() and all(item['status'] != 'cancelled' for item in outcomes):
        outcomes.append({'status': 'cancelled'})
    return Receipt(task.base, digest(task.model_dump_json().encode()), digest(patch), tuple(outcomes))
