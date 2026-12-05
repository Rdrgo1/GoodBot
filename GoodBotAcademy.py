"""Store operational lessons and retrieve only administrator-reviewed references."""

import re
import sqlite3

from GoodBotJobs import Contract
from pydantic import Field


class Lesson(Contract):
    """Describe a corrective action and the evidence required to review it."""

    identifier: str = Field(pattern=r'^[a-z0-9-]{1,64}$')
    topic: str = Field(min_length=1, max_length=100)
    scope: str = Field(min_length=1, max_length=80)
    signature: str = Field(min_length=1, max_length=150)
    conditions: str = Field(min_length=1, max_length=250)
    versions: str = Field(min_length=1, max_length=100)
    action: str = Field(min_length=1, max_length=500)
    evidence: str = Field(min_length=1, max_length=250)


def initialize(db: sqlite3.Connection) -> None:
    """Initialize lesson, search, and retrieval history tables."""
    db.executescript("""
        CREATE TABLE IF NOT EXISTS lessons (
            id TEXT PRIMARY KEY, scope TEXT NOT NULL, lesson TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'proposed', reviewed_at TEXT
        );
        CREATE VIRTUAL TABLE IF NOT EXISTS lesson_search USING fts5(id UNINDEXED, terms);
        CREATE TABLE IF NOT EXISTS lesson_uses (
            run INTEGER NOT NULL, step INTEGER NOT NULL, lesson TEXT NOT NULL REFERENCES lessons(id),
            used_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
    """)


def propose(db: sqlite3.Connection, lesson: Lesson) -> None:
    """Record an unreviewed lesson and its deterministic search index."""
    db.execute('INSERT INTO lessons(id,scope,lesson) VALUES(?,?,?)',
               (lesson.identifier, lesson.scope, lesson.model_dump_json()))
    terms = ' '.join((lesson.topic, lesson.signature, lesson.conditions))
    db.execute('INSERT INTO lesson_search VALUES(?,?)', (lesson.identifier, terms))


def review(db: sqlite3.Connection, identifier: str) -> None:
    """Record a trusted curator decision for an existing lesson."""
    result = db.execute(
        "UPDATE lessons SET status='reviewed', reviewed_at=CURRENT_TIMESTAMP WHERE id=?",
        (identifier,),
    )
    if result.rowcount != 1:
        raise ValueError('Lesson does not exist.')


def retrieve(db: sqlite3.Connection, scope: str, query: str) -> tuple[Lesson, ...]:
    """Find up to two relevant reviewed lessons using bounded literal FTS terms."""
    tokens = list(dict.fromkeys(re.findall(r'[a-z0-9]{4,32}', query.lower())))[:24]
    if not tokens:
        return ()
    expression = ' OR '.join(f'"{token}"' for token in tokens)
    rows = db.execute("""
        SELECT lesson FROM lesson_search JOIN lessons l ON l.id=lesson_search.id
        WHERE lesson_search MATCH ? AND l.scope=? AND l.status='reviewed'
        ORDER BY rank,l.id LIMIT 2
    """, (expression, scope))
    return tuple(Lesson.model_validate_json(row[0]) for row in rows)
