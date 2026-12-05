"""Advance durable specialist steps while retaining the Operation 004 verifier."""

import ast
import fcntl
import json
import os
import sqlite3
import stat
import subprocess
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
from threading import Event

from pydantic import Field, model_validator

import GoodBotAcademy as academy
from GoodBotJobs import (
    ROOT, AttemptStopped, Contract, Proposal, Task, candidate_patch, check_base, digest, verify,
)
from GoodBotRoles import OUTPUTS, Request, Thinking, invoke

MAX_RECOVERIES = 3


class Plan(Contract):
    """Authorize ordered independent tasks and optional specialist activation."""

    steps: tuple[Task, ...] = Field(min_length=1, max_length=8)
    model: str = Field(min_length=1, max_length=128)
    thinking: Thinking = 'off'
    debug: bool = False
    janitor: bool = False
    academy: bool = False

    @model_validator(mode='after')
    def check_paths(self):
        """Keep step outputs independent and prevent duplicate target paths."""
        if len({step.path for step in self.steps}) != len(self.steps):
            raise ValueError('Each step requires a distinct authorized path.')
        return self


class Workforce:
    """Journal attempts, immutable patches and handoffs in a trusted SQLite database."""

    def __init__(self, path: Path):
        """Open a private journal within GoodBot logs or initialize it."""
        self.path = path.resolve()
        if not self.path.is_relative_to((ROOT / 'logs').resolve()):
            raise PermissionError('Workforce journals belong under GoodBot logs.')
        fd = os.open(self.path, os.O_CREAT | os.O_RDONLY | os.O_NOFOLLOW, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise PermissionError('Journal must be a private, owner-controlled file.')
        finally:
            os.close(fd)
        with closing(self.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS plans (id INTEGER PRIMARY KEY, config TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS artifacts (
                    hash TEXT PRIMARY KEY, patch BLOB NOT NULL, source TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS steps (
                    run INTEGER REFERENCES plans(id), position INTEGER, base TEXT NOT NULL,
                    state TEXT NOT NULL DEFAULT 'pending', action TEXT NOT NULL DEFAULT 'goodbot',
                    attempts INTEGER NOT NULL DEFAULT 0, recoveries INTEGER NOT NULL DEFAULT 0,
                    hash TEXT REFERENCES artifacts(hash), failure TEXT, diagnosis TEXT,
                    verified_hash TEXT REFERENCES artifacts(hash), PRIMARY KEY(run,position)
                );
                CREATE TABLE IF NOT EXISTS handoffs (
                    id INTEGER PRIMARY KEY, run INTEGER, position INTEGER, kind TEXT NOT NULL,
                    detail TEXT NOT NULL, timestamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
            """)
            academy.initialize(db)

    def connect(self):
        """Return a connection with explicit foreign-key enforcement."""
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        return db

    def enqueue(self, plan: Plan, seed: Proposal | None = None) -> int:
        """Atomically enqueue trusted steps and an optional unverified first artifact."""
        for task in plan.steps:
            check_base(task)
        patch = candidate_patch(plan.steps[0], seed) if seed else None
        with closing(self.connect()) as db, db:
            run = db.execute('INSERT INTO plans(config) VALUES(?)', (plan.model_dump_json(),)).lastrowid
            db.executemany('INSERT INTO steps(run,position,base) VALUES(?,?,?)',
                           ((run, n, task.base) for n, task in enumerate(plan.steps)))
            if seed:
                sha = self._store_patch(db, patch, seed.source)
                db.execute("UPDATE steps SET hash=?,action='verify' WHERE run=? AND position=0", (sha, run))
                self._event(db, run, 0, 'seed_candidate', {'hash': sha})
            return run

    def snapshot(self, run: int) -> dict:
        """Read ordered steps and durable handoffs without exposing protected criteria."""
        with closing(self.connect()) as db:
            db.execute('BEGIN')
            steps = [dict(row) for row in db.execute(
                'SELECT * FROM steps WHERE run=? ORDER BY position', (run,))]
            if not steps:
                raise ValueError('Unknown run.')
            events = [
                dict(row) | {'detail': json.loads(row['detail'])} for row in db.execute(
                    'SELECT * FROM handoffs WHERE run=? ORDER BY id', (run,))
            ]
            for step in steps:
                if step['verified_hash']:
                    blob = db.execute('SELECT patch FROM artifacts WHERE hash=?',
                                      (step['verified_hash'],)).fetchone()
                    if blob is None or digest(blob['patch']) != step['verified_hash']:
                        step.update(state='pending_review', verified_hash=None)
        return {'run': run, 'steps': steps, 'events': events}

    def artifact(self, sha: str) -> bytes:
        """Return bytes only when their stored digest still matches."""
        with closing(self.connect()) as db:
            row = db.execute('SELECT patch FROM artifacts WHERE hash=?', (sha,)).fetchone()
        if row is None or digest(row['patch']) != sha:
            raise ValueError('Candidate bytes do not match the recorded hash.')
        return row['patch']

    def advance(self, run: int, cancelled: Event) -> bool:
        """Process one event under the supervisor lock and persist its handoff."""
        lock_path = self.path.with_name(self.path.name + '.lock')
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'rb') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return self._advance_locked(run, cancelled)

    def _advance_locked(self, run, cancelled):
        with closing(self.connect()) as db, db:
            plan_row = db.execute('SELECT config FROM plans WHERE id=?', (run,)).fetchone()
            if plan_row is None:
                raise ValueError('Unknown run.')
            plan = Plan.model_validate_json(plan_row['config'])
            row = db.execute(
                "SELECT * FROM steps WHERE run=? AND state!='verified' ORDER BY position LIMIT 1",
                (run,),
            ).fetchone()
            if row is None or row['state'] in {'blocked', 'pending_review'} or cancelled.is_set():
                return False
            position, action = row['position'], row['action']
            task = plan.steps[position]
            if row['state'] == 'running':
                self._update(db, run, position, state='interrupted', recoveries=row['recoveries'] + 1)
                self._event(db, run, position, 'interrupted', {'action': action, 'hash': row['hash']})
                return True
            if row['state'] == 'interrupted' and row['recoveries'] >= MAX_RECOVERIES:
                self._update(db, run, position, state='pending_review')
                return True
            if action == 'goodbot' and row['attempts'] >= task.budget.attempts:
                self._update(db, run, position, state='pending_review')
                return True
            artifact = db.execute('SELECT * FROM artifacts WHERE hash=?', (row['hash'],)).fetchone()
            self._update(
                db, run, position, state='running', attempts=row['attempts'] + int(action == 'goodbot'),
            )
            self._event(db, run, position, 'claimed', {'action': action, 'hash': row['hash']})
            lessons = ()
            if plan.academy and action == 'goodbot':
                lessons = academy.retrieve(db, 'GoodBot', task.objective)
                for lesson in lessons:
                    db.execute('INSERT INTO lesson_uses(run,step,lesson) VALUES(?,?,?)',
                               (run, position, lesson.identifier))
                if lessons:
                    self._event(db, run, position, 'lesson_handoff', {'ids': [lesson.identifier for lesson in lessons]})

        try:
            if action in {'verify', 'verify_maintenance'}:
                if artifact is None or digest(artifact['patch']) != row['hash']:
                    raise ValueError('Stored candidate hash mismatch.')
                result = verify(task, artifact['patch'], cancelled)
                self._record_verification(run, position, plan, row, task, artifact['patch'], result, cancelled)
            else:
                self._run_role(run, position, plan, task, row, artifact, lessons, cancelled)
        except AttemptStopped as stop:
            self._record_stop(run, position, row, str(stop))
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            with closing(self.connect()) as db, db:
                self._update(db, run, position, state='blocked')
                self._event(db, run, position, 'blocked', {'action': action, 'reason': str(error)[:500]})
        return not cancelled.is_set()

    def _run_role(self, run, position, plan, task, row, artifact, lessons, cancelled):
        action = row['action']
        references = []
        if action == 'goodbot' and row['diagnosis']:
            references.append('DebugBot hypothesis (unverified): ' + row['diagnosis'])
        references.extend(f'Reviewed lesson {lesson.identifier}: {lesson.action}' for lesson in lessons)
        request = Request(
            role=action, model=plan.model, thinking=plan.thinking, objective=task.objective,
            path=task.path, source=artifact['source'] if artifact else '',
            failure=row['failure'] or '', reference='\n'.join(references)[:2400],
            tokens=min(task.budget.tokens, 512) if action == 'debugbot' else task.budget.tokens,
            context=task.budget.context,
        )
        reply = invoke(request, task.budget.inference_seconds, cancelled)
        if cancelled.is_set():
            raise AttemptStopped('cancelled')
        detail = {key: value for key, value in reply.items() if key != 'content'}
        try:
            output = OUTPUTS[action].model_validate_json(reply['content'])
        except ValueError:
            with closing(self.connect()) as db, db:
                next_action = 'goodbot' if action in {'goodbot', 'debugbot'} else action
                self._update(db, run, position, state='pending' if action != 'janitorbot' else 'pending_review',
                             action=next_action)
                self._event(db, run, position, 'schema_rejected', detail | {'role': action, 'schema_valid': False})
            return
        detail.update(role=action, schema_valid=True)
        if action == 'debugbot':
            with closing(self.connect()) as db, db:
                self._update(db, run, position, state='pending', action='goodbot', diagnosis=output.model_dump_json())
                self._event(db, run, position, 'diagnosis_handoff', detail | {'diagnosis': output.model_dump()})
            return
        proposal = output.proposal if action == 'janitorbot' else output
        try:
            patch = candidate_patch(task, proposal)
        except (ValueError, SyntaxError, PermissionError) as error:
            with closing(self.connect()) as db, db:
                outside = isinstance(error, PermissionError)
                self._update(db, run, position, state='blocked' if outside else 'pending_review')
                self._event(db, run, position, 'proposal_rejected', detail | {
                    'reason': str(error)[:260], 'security_violation': outside,
                })
            return
        if action == 'janitorbot':
            detail['rationale'] = output.rationale
            old = self._executable_ast(artifact['source'])
            new = self._executable_ast(proposal.source)
            if digest(patch) == row['verified_hash'] or old != new:
                with closing(self.connect()) as db, db:
                    self._update(db, run, position, state='pending_review')
                    self._event(db, run, position, 'maintenance_rejected', detail | {
                        'reason': 'no change' if old == new else 'executable source changed',
                    })
                return
        elif row['failure'] and digest(patch) == row['hash']:
            with closing(self.connect()) as db, db:
                self._update(db, run, position, state='pending')
                self._event(db, run, position, 'repeated_candidate', detail | {'hash': row['hash']})
            return
        with closing(self.connect()) as db, db:
            sha = self._store_patch(db, patch, proposal.source)
            next_action = 'verify_maintenance' if action == 'janitorbot' else 'verify'
            self._update(db, run, position, state='pending', action=next_action, hash=sha)
            self._event(db, run, position, 'candidate_handoff', detail | {'hash': sha})

    def _record_verification(self, run, position, plan, row, task, patch, receipt, cancelled):
        status = receipt.status(task, patch)
        outcomes = [item['status'] for item in receipt.outcomes]
        if cancelled.is_set() or 'cancelled' in outcomes:
            self._record_stop(run, position, row, 'cancelled')
            return
        with closing(self.connect()) as db, db:
            self._event(db, run, position, 'verification', {'state': status, 'receipt': asdict(receipt)})
            if status == 'verified_success':
                fields = {'verified_hash': row['hash'], 'failure': None}
                if plan.janitor and row['action'] == 'verify':
                    fields.update(state='pending', action='janitorbot')
                else:
                    fields.update(state='verified')
            elif not outcomes or any(item not in {'passed', 'failed'} for item in outcomes):
                fields = {'state': 'pending_review'}
            elif row['action'] == 'verify_maintenance' or row['attempts'] >= task.budget.attempts:
                fields = {'state': 'pending_review'}
            else:
                failure = 'Independent case statuses (inputs withheld): ' + ', '.join(
                    f"{item['status']}(exit={item.get('exit_code')})" for item in receipt.outcomes
                )
                fields = {'state': 'pending', 'action': 'debugbot' if plan.debug else 'goodbot', 'failure': failure}
            self._update(db, run, position, **fields)

    def _record_stop(self, run, position, row, reason):
        with closing(self.connect()) as db, db:
            interrupted = reason == 'cancelled'
            self._update(db, run, position, state='interrupted' if interrupted else 'pending_review',
                         recoveries=row['recoveries'] + int(interrupted))
            self._event(db, run, position, reason, {'action': row['action']})

    @staticmethod
    def _executable_ast(source):
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if ast.get_docstring(node) is not None:
                    node.body.pop(0)
        return ast.dump(tree)

    @staticmethod
    def _update(db, run, position, **fields):
        # Field names are internal literals, never supplied by model JSON.
        assignments = ','.join(f'{name}=?' for name in fields)
        db.execute(f'UPDATE steps SET {assignments} WHERE run=? AND position=?',
                   (*fields.values(), run, position))

    @staticmethod
    def _event(db, run, position, kind, detail):
        db.execute('INSERT INTO handoffs(run,position,kind,detail) VALUES(?,?,?,?)',
                   (run, position, kind, json.dumps(detail, ensure_ascii=True)))

    @staticmethod
    def _store_patch(db, patch, source):
        sha = digest(patch)
        db.execute('INSERT OR IGNORE INTO artifacts VALUES(?,?,?)', (sha, patch, source))
        return sha
