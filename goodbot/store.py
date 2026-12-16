"""Persist conversations, messages, and memories in one local SQLite database.

The database lives in the GoodBot data directory. Each call opens a short-lived
connection, so the GUI thread and a worker thread never share a connection.
"""

import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    project TEXT,               -- absolute project path, NULL for plain chat
    created REAL NOT NULL,
    updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL,         -- user | assistant | tool | note
    content TEXT NOT NULL,
    meta TEXT NOT NULL DEFAULT '{}',
    created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS messages_by_conversation ON messages(conversation_id, id);
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY,
    content TEXT NOT NULL,
    created REAL NOT NULL,
    updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS projects (
    path TEXT PRIMARY KEY       -- folders opened from outside the projects directory
);
"""

MAX_MEMORY_CHARS = 2000  # per memory entry


class Store:
    """Small data-access layer over the GoodBot database."""

    def __init__(self, path: Path):
        """Open (and create if needed) the database at path."""
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def _query(self, sql, args=()):
        with closing(self._connect()) as db:
            return [dict(row) for row in db.execute(sql, args)]

    def _execute(self, sql, args=()):
        with closing(self._connect()) as db, db:
            return db.execute(sql, args).lastrowid

    # Conversations -------------------------------------------------------
    def create_conversation(self, title="New conversation", project=None) -> int:
        """Create a conversation, optionally bound to a project path, and return its id."""
        now = time.time()
        return self._execute(
            "INSERT INTO conversations(title, project, created, updated) VALUES(?,?,?,?)",
            (title, str(project) if project else None, now, now))

    def conversations(self, project=None, all_projects=False) -> list:
        """List conversations, newest first: plain chats, one project's, or all."""
        if all_projects:
            return self._query("SELECT * FROM conversations ORDER BY updated DESC")
        if project is None:
            return self._query("SELECT * FROM conversations WHERE project IS NULL ORDER BY updated DESC")
        return self._query("SELECT * FROM conversations WHERE project=? ORDER BY updated DESC",
                           (str(project),))

    def conversation(self, conversation_id: int):
        """Return one conversation row or None."""
        rows = self._query("SELECT * FROM conversations WHERE id=?", (conversation_id,))
        return rows[0] if rows else None

    def rename_conversation(self, conversation_id: int, title: str) -> None:
        """Change a conversation title."""
        self._execute("UPDATE conversations SET title=? WHERE id=?", (title.strip()[:120] or "Untitled", conversation_id))

    def delete_conversation(self, conversation_id: int) -> None:
        """Delete a conversation and all of its messages."""
        self._execute("DELETE FROM conversations WHERE id=?", (conversation_id,))

    # Messages ------------------------------------------------------------
    def add_message(self, conversation_id: int, role: str, content: str, meta=None) -> int:
        """Append a message and mark the conversation as recently updated."""
        now = time.time()
        with closing(self._connect()) as db, db:
            cursor = db.execute(
                "INSERT INTO messages(conversation_id, role, content, meta, created) VALUES(?,?,?,?,?)",
                (conversation_id, role, content, json.dumps(meta or {}), now))
            db.execute("UPDATE conversations SET updated=? WHERE id=?", (now, conversation_id))
            return cursor.lastrowid

    def messages(self, conversation_id: int) -> list:
        """Return all messages of a conversation in order, with meta decoded."""
        rows = self._query("SELECT * FROM messages WHERE conversation_id=? ORDER BY id", (conversation_id,))
        for row in rows:
            try:
                row["meta"] = json.loads(row["meta"])
            except ValueError:
                row["meta"] = {}
        return rows

    # Memories ------------------------------------------------------------
    def memories(self) -> list:
        """Return every stored memory, oldest first."""
        return self._query("SELECT * FROM memories ORDER BY id")

    def add_memory(self, content: str) -> int:
        """Store a memory and return its id."""
        content = content.strip()
        if not content:
            raise ValueError("Memory text is empty.")
        if len(content) > MAX_MEMORY_CHARS:
            raise ValueError(f"Memory text is longer than {MAX_MEMORY_CHARS} characters.")
        now = time.time()
        return self._execute("INSERT INTO memories(content, created, updated) VALUES(?,?,?)", (content, now, now))

    def update_memory(self, memory_id: int, content: str) -> None:
        """Replace the text of a memory."""
        content = content.strip()
        if not content:
            raise ValueError("Memory text is empty.")
        self._execute("UPDATE memories SET content=?, updated=? WHERE id=?",
                      (content[:MAX_MEMORY_CHARS], time.time(), memory_id))

    def delete_memory(self, memory_id: int) -> None:
        """Delete one memory."""
        self._execute("DELETE FROM memories WHERE id=?", (memory_id,))

    # External projects -----------------------------------------------------
    def external_projects(self) -> list:
        """Return folders the user opened as projects outside the projects directory."""
        return [row["path"] for row in self._query("SELECT path FROM projects ORDER BY path")]

    def add_external_project(self, path) -> None:
        """Remember a folder opened as a project."""
        self._execute("INSERT OR IGNORE INTO projects(path) VALUES(?)", (str(path),))

    def remove_external_project(self, path) -> None:
        """Forget a folder (its files are not touched)."""
        self._execute("DELETE FROM projects WHERE path=?", (str(path),))
