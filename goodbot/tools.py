"""GoodBotHands: the tools the agent can use inside one project folder.

Every tool has a declared contract (TOOL_SPECS). `validate()` checks a model's
call against it before anything runs; problems become a ToolError whose
message is sent back to the model so it can correct the call. Tools never
touch paths outside the project root or inside its .git directory.
"""

import re
from pathlib import Path

from . import sandbox

MAX_READ_BYTES = 256 * 1024  # largest file read_file returns
MAX_WRITE_BYTES = 1024 * 1024  # largest content write_file accepts
MAX_LIST_ENTRIES = 400
MAX_SEARCH_MATCHES = 100
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache"}


class ToolError(Exception):
    """A recoverable problem with a tool call; the message goes back to the model."""


# name -> (description, {param: (type, required, description)}, kind)
# kind: "read" runs freely, "write" changes files, "command" runs programs.
TOOL_SPECS = {
    "list_dir": ("List files and folders in a project directory.",
                 {"path": ("string", False, "Directory relative to the project root. Default '.'.")}, "read"),
    "read_file": ("Read a text file from the project.",
                  {"path": ("string", True, "File path relative to the project root.")}, "read"),
    "write_file": ("Create a file or replace its whole content. Parent folders are created.",
                   {"path": ("string", True, "File path relative to the project root."),
                    "content": ("string", True, "The complete new file content.")}, "write"),
    "edit_file": ("Replace one exact, unique piece of text in an existing file.",
                  {"path": ("string", True, "File path relative to the project root."),
                   "old_text": ("string", True, "Exact text currently in the file; must occur once."),
                   "new_text": ("string", True, "Replacement text.")}, "write"),
    "search": ("Search project text files for a regular expression (case-insensitive).",
               {"pattern": ("string", True, "Regular expression or plain text."),
                "path": ("string", False, "Directory to search. Default '.'.")}, "read"),
    "run_command": ("Run a shell command in the project folder and return its exit code and output. "
                    "No network access. Commands must finish on their own (no interactive programs).",
                    {"command": ("string", True, "The shell command, e.g. 'python3 main.py'.")}, "command"),
    "run_tests": ("Run the project's test suite and return the result. Without a command the test runner "
                  "is detected automatically (unittest, pytest, npm, make, cargo, go).",
                  {"command": ("string", False, "Optional explicit test command.")}, "command"),
    "save_memory": ("Store one short fact about the user for future conversations. Use it only when the "
                    "user explicitly asks you to remember something; never to store answers or explanations.",
                    {"text": ("string", True, "The fact to remember, one sentence.")}, "memory"),
}

CHAT_TOOLS = ("save_memory",)


def schemas(names) -> list:
    """Return Ollama/OpenAI-style function schemas for the named tools."""
    result = []
    for name in names:
        description, params, _ = TOOL_SPECS[name]
        result.append({"type": "function", "function": {
            "name": name, "description": description,
            "parameters": {"type": "object",
                           "properties": {p: {"type": t, "description": d} for p, (t, _, d) in params.items()},
                           "required": [p for p, (_, req, _) in params.items() if req]}}})
    return result


def usage(name) -> str:
    """Describe a tool's expected arguments for error messages."""
    _, params, _ = TOOL_SPECS[name]
    args = ", ".join(f"{p}: {t}{'' if req else ' (optional)'}" for p, (t, req, _) in params.items())
    return f"{name}({args})"


def validate(name, arguments, allowed) -> dict:
    """Check a tool call against its contract and return clean arguments.

    Raises ToolError describing exactly what is wrong.
    """
    if name not in allowed:
        raise ToolError(f"Unknown tool {name!r}. Available tools: {', '.join(allowed)}.")
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        raise ToolError(f"Arguments must be a JSON object. Expected {usage(name)}.")
    _, params, _ = TOOL_SPECS[name]
    unknown = set(arguments) - set(params)
    if unknown:
        raise ToolError(f"Unexpected argument(s) {sorted(unknown)}. Expected {usage(name)}.")
    clean = {}
    for param, (kind, required, _) in params.items():
        if param not in arguments or arguments[param] is None:
            if required:
                raise ToolError(f"Missing argument {param!r}. Expected {usage(name)}.")
            continue
        value = arguments[param]
        if kind == "string" and not isinstance(value, str):
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                value = str(value)
            else:
                raise ToolError(f"Argument {param!r} must be a string. Expected {usage(name)}.")
        clean[param] = value
    return clean


class Workspace:
    """Tools bound to one project root. Records every file it changes."""

    def __init__(self, root, timeout=120, isolate=True, memory_saver=None, cancel=None):
        """Bind tools to a project folder; memory_saver stores save_memory facts."""
        self.root = Path(root).resolve() if root else None
        self.timeout = timeout
        self.isolate = isolate
        self.memory_saver = memory_saver
        self.cancel = cancel
        self.changed = {}  # relative path -> "created" | "modified"
        self.commands = []  # (command, exit_code)

    # Path safety -----------------------------------------------------------
    def resolve(self, relative, must_exist=False) -> Path:
        """Map a project-relative path to an absolute one, refusing escapes."""
        if self.root is None:
            raise ToolError("No project is open; file tools are unavailable.")
        if not isinstance(relative, str) or not relative.strip():
            raise ToolError("Path is empty.")
        candidate = Path(relative.strip())
        # Models sometimes repeat the project's absolute path without its leading "/".
        root_text = str(self.root).lstrip("/")
        if not candidate.is_absolute() and (str(candidate) == root_text or str(candidate).startswith(root_text + "/")):
            candidate = Path("/" + str(candidate))
        if candidate.is_absolute():
            # Accept absolute paths only when they already point inside the project.
            try:
                candidate = candidate.resolve().relative_to(self.root)
            except ValueError:
                raise ToolError("Paths must be inside the project folder; use a relative path.") from None
        target = (self.root / candidate).resolve()  # follows symlinks: escapes are caught below
        if target != self.root and not target.is_relative_to(self.root):
            raise ToolError("Path leaves the project folder; access denied.")
        if ".git" in target.relative_to(self.root).parts:
            raise ToolError("The .git directory is managed by Git and cannot be accessed directly.")
        if must_exist and not target.exists():
            raise ToolError(f"{relative!r} does not exist. Use list_dir to see what is there.")
        return target

    def rel(self, path: Path) -> str:
        """Return the project-relative form of an absolute path."""
        return str(path.relative_to(self.root)) if path != self.root else "."

    # Tools -------------------------------------------------------------------
    def run(self, name, args) -> str:
        """Execute a validated tool call and return its text result."""
        return getattr(self, "tool_" + name)(**args)

    def tool_list_dir(self, path="."):
        target = self.resolve(path, must_exist=True)
        if not target.is_dir():
            raise ToolError(f"{path!r} is a file, not a directory.")
        lines = []
        for item in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            if item.name == ".git":
                continue
            if len(lines) >= MAX_LIST_ENTRIES:
                lines.append(f"... (more than {MAX_LIST_ENTRIES} entries)")
                break
            if item.is_dir():
                lines.append(f"{item.name}/")
            else:
                try:
                    lines.append(f"{item.name}  ({item.stat().st_size} bytes)")
                except OSError:
                    lines.append(item.name)
        return "\n".join(lines) or "(empty directory)"

    def tool_read_file(self, path):
        target = self.resolve(path, must_exist=True)
        if not target.is_file():
            raise ToolError(f"{path!r} is a directory. Use list_dir.")
        data = target.read_bytes()[:MAX_READ_BYTES + 1]
        if b"\0" in data[:8192]:
            raise ToolError(f"{path!r} looks like a binary file.")
        text = data[:MAX_READ_BYTES].decode("utf-8", "replace")
        if len(data) > MAX_READ_BYTES:
            text += f"\n... [file truncated at {MAX_READ_BYTES} bytes]"
        return text if text else "(empty file)"

    def tool_write_file(self, path, content):
        target = self.resolve(path)
        if target.is_dir():
            raise ToolError(f"{path!r} is a directory.")
        data = content.encode("utf-8")
        if len(data) > MAX_WRITE_BYTES:
            raise ToolError(f"Content is larger than {MAX_WRITE_BYTES} bytes.")
        existed = target.exists()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        self._record(target, existed)
        note = f"{'Updated' if existed else 'Created'} {self.rel(target)} ({len(data)} bytes)."
        return note + self._syntax_note(target, content)

    def tool_edit_file(self, path, old_text, new_text):
        target = self.resolve(path, must_exist=True)
        if not target.is_file():
            raise ToolError(f"{path!r} is not a file.")
        text = target.read_text("utf-8", "replace")
        if not old_text:
            raise ToolError("old_text is empty. Copy the exact text to replace from read_file.")
        count = text.count(old_text)
        if count == 0:
            raise ToolError("old_text was not found in the file. Read the file again and copy the text exactly, "
                            "including indentation, or use write_file to replace the whole file.")
        if count > 1:
            raise ToolError(f"old_text occurs {count} times; include more surrounding lines so it is unique.")
        updated = text.replace(old_text, new_text, 1)
        target.write_text(updated, encoding="utf-8")
        self._record(target, True)
        return f"Edited {self.rel(target)}." + self._syntax_note(target, updated)

    def tool_search(self, pattern, path="."):
        base = self.resolve(path, must_exist=True)
        try:
            regex = re.compile(pattern, re.IGNORECASE)
        except re.error:
            regex = re.compile(re.escape(pattern), re.IGNORECASE)
        matches = []
        files = [base] if base.is_file() else self._walk(base)
        for file in files:
            try:
                if file.stat().st_size > MAX_READ_BYTES:
                    continue
                data = file.read_bytes()
            except OSError:
                continue
            if b"\0" in data[:8192]:
                continue
            for number, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
                if regex.search(line):
                    matches.append(f"{self.rel(file)}:{number}: {line.strip()[:200]}")
                    if len(matches) >= MAX_SEARCH_MATCHES:
                        return "\n".join(matches) + f"\n... (stopped at {MAX_SEARCH_MATCHES} matches)"
        return "\n".join(matches) or "No matches."

    def tool_run_command(self, command):
        if not command.strip():
            raise ToolError("Command is empty.")
        before = self._snapshot()
        report = sandbox.run(command, self.root, self.timeout, self.isolate, self.cancel)
        self._record_snapshot_changes(before)
        self.commands.append((command, report["exit_code"]))
        return format_report(command, report)

    def tool_run_tests(self, command=None):
        command = command or sandbox.detect_test_command(self.root)
        if not command:
            raise ToolError("No test suite detected (no package.json, Makefile test target, Cargo.toml, "
                            "go.mod or Python files). Use run_command with an explicit command.")
        return self.tool_run_command(command)

    def tool_save_memory(self, text):
        if self.memory_saver is None:
            raise ToolError("Memory is not available.")
        try:
            self.memory_saver(text)
        except ValueError as error:
            raise ToolError(str(error)) from None
        return "Saved to memory."

    # Helpers -------------------------------------------------------------------
    def _walk(self, base):
        for item in sorted(base.iterdir()):
            if item.is_symlink():
                continue
            if item.is_dir():
                if item.name not in SKIP_DIRS:
                    yield from self._walk(item)
            elif item.is_file():
                yield item

    def _record(self, target, existed):
        key = self.rel(target)
        if key not in self.changed:
            self.changed[key] = "modified" if existed else "created"

    def _snapshot(self, limit=5000):
        """Map files to (size, mtime) so changes made by commands can be reported."""
        state = {}
        try:
            for file in self._walk(self.root):
                if len(state) >= limit:
                    break
                info = file.stat()
                state[self.rel(file)] = (info.st_size, info.st_mtime_ns)
        except OSError:
            pass
        return state

    def _record_snapshot_changes(self, before):
        after = self._snapshot()
        for path, stamp in after.items():
            if path not in before:
                self.changed.setdefault(path, "created")
            elif before[path] != stamp:
                self.changed.setdefault(path, "modified")
        for path in before:
            if path not in after:
                self.changed[path] = "deleted"

    @staticmethod
    def _syntax_note(target, content):
        if target.suffix != ".py":
            return ""
        try:
            compile(content, str(target.name), "exec")
        except SyntaxError as error:
            return f"\nWARNING: Python syntax error at line {error.lineno}: {error.msg}. Fix it."
        except ValueError as error:
            return f"\nWARNING: {error}. Fix it."
        return ""


def format_report(command, report) -> str:
    """Turn a sandbox report into text for the model and the activity log."""
    if report["cancelled"]:
        status = "cancelled by the user"
    elif report["timed_out"]:
        status = f"TIMED OUT after {report['seconds']}s and was killed (programs must exit on their own)"
    else:
        status = f"exit code {report['exit_code']}"
    output = report["output"].rstrip() or "(no output)"
    return f"$ {command}\n[{status}, {report['seconds']}s]\n{output}"
