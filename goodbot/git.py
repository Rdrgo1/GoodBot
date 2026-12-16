"""Simple Git operations for a project: status, diff, history, init and commit.

GoodBot never pushes, rewrites history, or changes remotes. Commits happen
only when the user asks for one in the interface.
"""

import shutil
import subprocess
from pathlib import Path

GIT_TIMEOUT = 30  # seconds
MAX_DIFF_CHARS = 400_000


class GitError(Exception):
    """A Git command failed; the message is Git's own error text."""


def available() -> bool:
    """Return True when the git executable is installed."""
    return shutil.which("git") is not None


def _git(project, *args, check=True) -> str:
    if not available():
        raise GitError("Git is not installed.")
    try:
        result = subprocess.run(["git", *args], cwd=project, capture_output=True, text=True,
                                errors="replace", timeout=GIT_TIMEOUT, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise GitError(f"git {args[0]} timed out.") from None
    if check and result.returncode != 0:
        raise GitError((result.stderr or result.stdout).strip() or f"git {args[0]} failed.")
    return result.stdout


def is_repo(project) -> bool:
    """Return True if the project folder is the top of a Git work tree."""
    if not available():
        return False
    try:
        top = _git(project, "rev-parse", "--show-toplevel").strip()
    except GitError:
        return False
    return Path(top).resolve() == Path(project).resolve()


def init(project) -> str:
    """Create a repository in the project folder."""
    return _git(project, "init", "-q") or "Initialized empty Git repository."


def status(project) -> str:
    """Return a short, human-readable status (branch line plus changed files)."""
    return _git(project, "status", "--short", "--branch").rstrip() or "Clean."


def has_commits(project) -> bool:
    """Return True if HEAD exists."""
    return _git(project, "rev-parse", "--verify", "-q", "HEAD", check=False).strip() != ""


def diff(project) -> str:
    """Return the full diff of uncommitted work, including new untracked files."""
    parts = []
    if has_commits(project):
        parts.append(_git(project, "diff", "HEAD", "--no-color"))
    else:
        parts.append(_git(project, "diff", "--cached", "--no-color"))
        parts.append(_git(project, "diff", "--no-color"))
    untracked = _git(project, "ls-files", "--others", "--exclude-standard", "-z").split("\0")
    for name in filter(None, untracked):
        # --no-index exits 1 when files differ, which is the normal case here.
        parts.append(_git(project, "diff", "--no-color", "--no-index", "--", "/dev/null", name, check=False))
    text = "".join(parts).strip()
    if len(text) > MAX_DIFF_CHARS:
        text = text[:MAX_DIFF_CHARS] + "\n... [diff truncated]"
    return text or "No uncommitted changes."


def diff_stat(project) -> str:
    """Return a one-line-per-file summary of uncommitted changes."""
    lines = []
    if has_commits(project):
        lines.append(_git(project, "diff", "HEAD", "--stat", "--no-color").rstrip())
    untracked = [n for n in _git(project, "ls-files", "--others", "--exclude-standard").splitlines() if n]
    if untracked:
        lines.append("New files: " + ", ".join(untracked[:30]) + (" ..." if len(untracked) > 30 else ""))
    return "\n".join(line for line in lines if line) or "No uncommitted changes."


def log(project, count=50) -> str:
    """Return recent history, one commit per line."""
    if not has_commits(project):
        return "No commits yet."
    return _git(project, "log", f"-{count}", "--date=short", "--pretty=format:%h %ad %an  %s").rstrip()


def commit(project, message: str) -> str:
    """Stage everything and commit it. Uses a local fallback identity if none is set."""
    message = message.strip()
    if not message:
        raise GitError("Commit message is empty.")
    _git(project, "add", "-A")
    identity = []
    if not _git(project, "config", "user.email", check=False).strip():
        identity = ["-c", "user.name=GoodBot user", "-c", "user.email=goodbot@localhost"]
    return _git(project, *identity, "commit", "-q", "-m", message) or _git(project, "log", "-1", "--oneline").strip()
