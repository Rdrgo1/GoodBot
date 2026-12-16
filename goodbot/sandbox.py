"""Run shell commands inside a project folder, isolated with Bubblewrap when possible.

Isolation (when Bubblewrap works on this host):
- the whole filesystem is mounted read-only;
- /home, /root, /tmp and /run are replaced by empty temporary filesystems, so
  personal files and other projects are invisible;
- only the project folder is mounted back read-write;
- the network is unshared (no network access);
- the environment is cleared except PATH, LANG and a temporary HOME.

Without Bubblewrap commands run directly as the user. The agent then always
asks for approval before running a command, whatever the approval setting.
"""

import os
import shutil
import signal
import subprocess
import tempfile
import time
from functools import lru_cache
from pathlib import Path

MAX_OUTPUT_CHARS = 12000  # per command, split between head and tail


def bwrap_path():
    """Return the Bubblewrap executable path, or None if not installed."""
    return shutil.which("bwrap")


@lru_cache(maxsize=1)
def bwrap_works() -> bool:
    """Check once whether Bubblewrap can create a sandbox on this host.

    Some kernels or AppArmor policies forbid unprivileged user namespaces; in
    that case bwrap is installed but unusable, and GoodBot must know it.
    """
    exe = bwrap_path()
    if not exe:
        return False
    try:
        with tempfile.TemporaryDirectory() as probe:
            result = subprocess.run(build_bwrap(exe, Path(probe)) + ["true"],
                                    capture_output=True, timeout=10)
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def sandbox_active(mode: str) -> bool:
    """Return whether commands will be isolated for the configured mode."""
    if mode == "off":
        return False
    return bwrap_works()


def build_bwrap(exe, project: Path) -> list:
    """Build the Bubblewrap prefix that exposes only the project read-write."""
    project = str(project.resolve())
    command = [exe, "--die-with-parent", "--new-session", "--unshare-all",
               "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc"]
    for hidden in ("/home", "/root", "/tmp", "/run", "/var/tmp"):
        if os.path.isdir(hidden):
            command += ["--tmpfs", hidden]
    command += ["--bind", project, project, "--chdir", project, "--clearenv",
                "--setenv", "PATH", "/usr/local/bin:/usr/bin:/bin",
                "--setenv", "HOME", "/tmp", "--setenv", "LANG", "C.UTF-8",
                "--setenv", "TERM", "dumb", "--setenv", "PYTHONDONTWRITEBYTECODE", "1", "--"]
    return command


def clip(text: str, limit=MAX_OUTPUT_CHARS) -> str:
    """Keep the start and end of long output, marking what was cut."""
    if len(text) <= limit:
        return text
    half = limit // 2
    return f"{text[:half]}\n... [{len(text) - limit} characters omitted] ...\n{text[-half:]}"


def run(command: str, project: Path, timeout: int, isolate: bool, cancel=None) -> dict:
    """Run a shell command in the project folder and return a result report.

    The report has exit_code, output (combined stdout/stderr, clipped),
    timed_out, cancelled, sandboxed and seconds. `cancel` is an optional
    threading.Event checked while waiting; setting it kills the process group.
    """
    project = Path(project).resolve()
    argv = ["bash", "-c", command]
    if isolate:
        argv = build_bwrap(bwrap_path(), project) + argv
    started = time.monotonic()
    timed_out = cancelled = False
    with tempfile.TemporaryFile() as output:
        process = subprocess.Popen(argv, cwd=project, stdin=subprocess.DEVNULL, stdout=output,
                                   stderr=subprocess.STDOUT, start_new_session=True)
        while True:
            try:
                process.wait(timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                if cancel is not None and cancel.is_set():
                    cancelled = True
                elif time.monotonic() - started > timeout:
                    timed_out = True
                else:
                    continue
                # Kill the whole process group so children cannot linger.
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()
                break
        output.seek(0)
        text = output.read(4 * 1024 * 1024).decode("utf-8", "replace")
    return {"exit_code": process.returncode, "output": clip(text), "timed_out": timed_out,
            "cancelled": cancelled, "sandboxed": isolate,
            "seconds": round(time.monotonic() - started, 2)}


def detect_test_command(project: Path):
    """Guess how to run a project's tests; return a shell command or None."""
    project = Path(project)
    if (project / "package.json").is_file():
        return "npm test"
    makefile = project / "Makefile"
    if makefile.is_file() and "\ntest:" in "\n" + makefile.read_text("utf-8", "replace"):
        return "make test"
    if (project / "Cargo.toml").is_file():
        return "cargo test"
    if (project / "go.mod").is_file():
        return "go test ./..."
    has_python = any(project.glob("*.py")) or any(project.glob("*/*.py"))
    if has_python:
        uses_pytest = (project / "pytest.ini").is_file() or (project / "conftest.py").is_file() or \
            "pytest" in _read(project / "pyproject.toml") + _read(project / "setup.cfg")
        if uses_pytest and shutil.which("pytest"):
            return "python3 -m pytest -q"
        return "python3 -m unittest discover -v"
    return None


def _read(path: Path) -> str:
    try:
        return path.read_text("utf-8", "replace")
    except OSError:
        return ""
