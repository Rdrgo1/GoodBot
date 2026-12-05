"""Perform and log bounded workspace file operations."""


from pathlib import Path
from datetime import datetime

BASE_DIR = Path(__file__).resolve().parent
WORKSPACE = BASE_DIR / "workspace"
LOG_DIR = BASE_DIR / "logs"

WORKSPACE.mkdir(exist_ok=True)
LOG_DIR.mkdir(exist_ok=True)

MAX_FILE_SIZE = 1024 * 1024


def safe_path(relative_path):
    """Resolve a relative path and reject targets outside the workspace."""
    requested = Path(relative_path)

    if requested.is_absolute():
        raise PermissionError("Absolute paths are not allowed.")

    target = (WORKSPACE / requested).resolve()

    if not target.is_relative_to(WORKSPACE.resolve()):
        raise PermissionError("Access outside workspace denied.")

    return target


def log_action(action, path):
    """Append one action record to the workspace activity log."""
    timestamp = datetime.now().isoformat(timespec="seconds")

    with open(LOG_DIR / "actions.log", "a", encoding="utf-8") as log:
        log.write(f"{timestamp} | {action} | {str(path)!r}\n")


def create_folder(path):
    """Create a workspace directory and any missing parents."""
    target = safe_path(path)
    target.mkdir(parents=True, exist_ok=True)

    log_action("CREATE_FOLDER", target)

    return f"Folder created: {path}"


def create_file(path, content=""):
    """Create bounded UTF-8 text using exclusive creation to prevent overwrites."""
    target = safe_path(path)

    if len(content.encode("utf-8")) > MAX_FILE_SIZE:
        raise ValueError("File exceeds size limit.")

    with target.open("x", encoding="utf-8") as file:
        file.write(content)

    log_action("CREATE_FILE", target)

    return f"File created: {path}"


def read_file(path):
    """Read bounded UTF-8 text from a regular workspace file."""
    target = safe_path(path)

    if not target.is_file():
        raise ValueError("Not a regular file.")

    with target.open("rb") as file:
        data = file.read(MAX_FILE_SIZE + 1)

    if len(data) > MAX_FILE_SIZE:
        raise ValueError("File exceeds size limit.")

    content = data.decode("utf-8")

    log_action("READ_FILE", target)

    return content


def append_file(path, content):
    """Append UTF-8 text to an existing file within the byte limit."""
    target = safe_path(path)

    if not target.is_file():
        raise ValueError("Not an existing regular file.")

    added_size = len(content.encode("utf-8"))

    if target.stat().st_size + added_size > MAX_FILE_SIZE:
        raise ValueError("File would exceed size limit.")

    with target.open("a", encoding="utf-8") as file:
        file.write(content)

    log_action("APPEND_FILE", target)

    return f"File updated: {path}"


def list_files(path="."):
    """Return a sorted listing with entry kinds and opaque symlink labels."""
    target = safe_path(path)

    if not target.is_dir():
        raise ValueError("Not a directory.")

    results = []

    for item in sorted(target.iterdir()):
        if item.is_symlink():
            kind = "[LINK]"
        elif item.is_dir():
            kind = "[DIR]"
        else:
            kind = "[FILE]"

        results.append(f"{kind} {item.name}")

    log_action("LIST_FILES", target)

    return "\n".join(results) or "Directory is empty."
