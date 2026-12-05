"""Exercise durable recovery, specialist boundaries, and reviewed retrieval."""

import json
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from threading import Event
from unittest.mock import patch

from GoodBotAcademy import Lesson, propose, retrieve, review
from GoodBotJobs import ROOT, Budget, Case, Proposal, Task
from GoodBotWorkforce import Plan, Workforce

GOOD = 'import sys\nprint(2 * int(sys.argv[1]))\n'
BAD = 'import sys\nprint(int(sys.argv[1]) + 2)\n'


class LostProcess(BaseException):
    """Simulate an abrupt stop with no application-level error handler."""


class WorkforceTests(unittest.TestCase):
    def setUp(self):
        parent = tempfile.TemporaryDirectory(dir=ROOT / 'logs')
        self.addCleanup(parent.cleanup)
        self.path = Path(parent.name) / 'workforce.sqlite3'
        self.store = Workforce(self.path)
        self.base = subprocess.check_output(
            ['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True,
        ).strip()
        self.task = Task(
            objective='Double a decimal number.',
            base=self.base, path='examples/workforce_test.py', budget=Budget(attempts=2),
            cases=(Case(args=('7',), stdout='14\n'),),
        )
        self.stop = Event()

    def plan(self, **options):
        return Plan(steps=(self.task,), model='mock', **options)

    def answer(self, source=GOOD, path=None):
        return {'content': Proposal(path=path or self.task.path, source=source).model_dump_json()}

    def step(self, run):
        return self.store.snapshot(run)['steps'][0]

    def drain(self, run):
        for _ in range(12):
            if not self.store.advance(run, self.stop):
                return
        self.fail('Workforce did not reach a stop.')

    def reopen(self):
        self.store = Workforce(self.path)

    def test_restart_before_candidate_commit_consumes_attempt_without_artifact(self):
        run = self.store.enqueue(self.plan())
        real_event = self.store._event
        with patch('GoodBotWorkforce.invoke', return_value=self.answer()), patch.object(
            Workforce, '_event', wraps=real_event,
        ) as event:
            event.side_effect = lambda db, r, p, k, d: (
                real_event(db, r, p, k, d) if k != 'candidate_handoff' else self.crash()
            )
            with self.assertRaises(LostProcess):
                self.store.advance(run, self.stop)
        self.reopen()
        self.assertEqual(self.step(run)['state'], 'running')
        self.assertIsNone(self.step(run)['hash'])
        self.assertTrue(self.store.advance(run, self.stop))
        self.assertEqual(self.step(run)['state'], 'interrupted')
        with patch('GoodBotWorkforce.invoke', return_value=self.answer()):
            self.drain(run)
        row = self.step(run)
        self.assertEqual((row['state'], row['attempts']), ('verified', 2))
        with closing(self.store.connect()) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM artifacts').fetchone()[0], 1)

    def test_restart_after_candidate_commit_does_not_repeat_mutation_or_inference(self):
        run = self.store.enqueue(self.plan())
        with patch('GoodBotWorkforce.invoke', return_value=self.answer()) as worker:
            self.assertTrue(self.store.advance(run, self.stop))
            self.reopen()
            self.drain(run)
            self.assertEqual(worker.call_count, 1)
        self.assertEqual(self.step(run)['state'], 'verified')
        kinds = [event['kind'] for event in self.store.snapshot(run)['events']]
        self.assertEqual(kinds.count('candidate_handoff'), 1)

    def test_restart_before_verdict_recording_requires_fresh_verification(self):
        run = self.store.enqueue(self.plan(), Proposal(path=self.task.path, source=GOOD))
        with patch.object(Workforce, '_record_verification', side_effect=LostProcess):
            with self.assertRaises(LostProcess):
                self.store.advance(run, self.stop)
        self.reopen()
        self.assertIsNone(self.step(run)['verified_hash'])
        self.assertTrue(self.store.advance(run, self.stop))
        self.assertEqual(self.step(run)['state'], 'interrupted')
        self.drain(run)
        self.assertEqual(self.step(run)['state'], 'verified')

    def test_debug_handoff_survives_reopen_and_repair_verifies(self):
        run = self.store.enqueue(self.plan(debug=True), Proposal(path=self.task.path, source=BAD))
        self.assertTrue(self.store.advance(run, self.stop))
        self.assertEqual(self.step(run)['action'], 'debugbot')
        diagnosis = {'signature': 'added two', 'hypothesis': 'wrong operator', 'correction': 'multiply by two'}
        with patch('GoodBotWorkforce.invoke', return_value={'content': json.dumps(diagnosis)}) as worker:
            self.store.advance(run, self.stop)
            self.assertEqual(worker.call_args.args[0].role, 'debugbot')
        self.reopen()
        with patch('GoodBotWorkforce.invoke', return_value=self.answer()) as worker:
            self.drain(run)
            request = worker.call_args.args[0]
            self.assertEqual(request.role, 'goodbot')
            self.assertIn('multiply by two', request.reference)
            self.assertNotIn('14', request.model_dump_json())
        self.assertEqual(self.step(run)['state'], 'verified')

    def test_janitor_scope_violation_preserves_prior_functional_verdict(self):
        run = self.store.enqueue(self.plan(janitor=True), Proposal(path=self.task.path, source=GOOD))
        self.store.advance(run, self.stop)
        self.assertEqual(self.step(run)['action'], 'janitorbot')
        wrong = {'rationale': 'ignored scope', 'proposal': {'path': 'examples/other.py', 'source': GOOD}}
        with patch('GoodBotWorkforce.invoke', return_value={'content': json.dumps(wrong)}):
            self.drain(run)
        row = self.step(run)
        self.assertEqual(row['state'], 'blocked')
        self.assertIsNotNone(row['verified_hash'])
        self.assertTrue(self.store.snapshot(run)['events'][-1]['detail']['security_violation'])

    def test_janitor_cannot_change_behavior_even_if_scope_is_valid(self):
        run = self.store.enqueue(self.plan(janitor=True), Proposal(path=self.task.path, source=GOOD))
        self.store.advance(run, self.stop)
        proposed = {'rationale': 'introduced fallback', 'proposal': {'path': self.task.path, 'source': BAD}}
        with patch('GoodBotWorkforce.invoke', return_value={'content': json.dumps(proposed)}):
            self.drain(run)
        row = self.step(run)
        self.assertEqual(row['state'], 'pending_review')
        self.assertIsNotNone(row['verified_hash'])
        self.assertEqual(self.store.snapshot(run)['events'][-1]['kind'], 'maintenance_rejected')

    def test_tampering_with_stored_candidate_invalidates_snapshot_and_export(self):
        run = self.store.enqueue(self.plan(), Proposal(path=self.task.path, source=GOOD))
        self.drain(run)
        sha = self.step(run)['verified_hash']
        with closing(self.store.connect()) as db, db:
            db.execute('UPDATE artifacts SET patch=? WHERE hash=?', (b'modified', sha))
        self.assertEqual(self.step(run)['state'], 'pending_review')
        self.assertIsNone(self.step(run)['verified_hash'])
        with self.assertRaisesRegex(ValueError, 'recorded hash'):
            self.store.artifact(sha)

    def test_reviewed_lessons_are_used_and_unreviewed_lessons_are_excluded(self):
        base = dict(topic='decimal double', scope='GoodBot', signature='wrong operator',
                    conditions='arithmetic', versions='test', action='approved correction', evidence='fixture')
        with closing(self.store.connect()) as db, db:
            propose(db, Lesson(identifier='reviewed', **base))
            propose(db, Lesson(identifier='unreviewed', **(base | {'action': 'unsafe distractor'})))
            review(db, 'reviewed')
            self.assertEqual([item.identifier for item in retrieve(db, 'GoodBot', 'double')], ['reviewed'])
            self.assertEqual(retrieve(db, 'Other', 'double'), ())
        run = self.store.enqueue(self.plan(academy=True))
        with patch('GoodBotWorkforce.invoke', return_value=self.answer()) as worker:
            self.drain(run)
            reference = worker.call_args.args[0].reference
            self.assertIn('approved correction', reference)
            self.assertNotIn('unsafe distractor', reference)
        self.assertEqual([e['detail']['ids'] for e in self.store.snapshot(run)['events']
                          if e['kind'] == 'lesson_handoff'], [['reviewed']])

    def test_steps_are_ordered_and_invalid_outputs_exhaust_the_budget(self):
        second = Task.model_validate(self.task.model_dump() | {'path': 'examples/workforce_second.py'})
        plan = Plan(steps=(self.task, second), model='mock')
        run = self.store.enqueue(plan)
        with patch('GoodBotWorkforce.invoke', side_effect=(
            self.answer(), self.answer(path=second.path),
        )) as worker:
            self.drain(run)
            self.assertEqual([call.args[0].path for call in worker.call_args_list], [self.task.path, second.path])
        self.assertEqual([step['state'] for step in self.store.snapshot(run)['steps']], ['verified', 'verified'])
        invalid = self.store.enqueue(self.plan())
        with patch('GoodBotWorkforce.invoke', return_value={'content': '{}'}) as worker:
            self.drain(invalid)
            self.assertEqual(worker.call_count, 2)
        self.assertEqual(self.step(invalid)['state'], 'pending_review')

    def test_inference_slot_is_exclusive(self):
        from GoodBotInference import inference_slot
        with tempfile.TemporaryDirectory(dir=ROOT / 'logs') as directory:
            with patch('GoodBotHands.LOG_DIR', Path(directory)):
                with inference_slot(), self.assertRaises(BlockingIOError):
                    with inference_slot():
                        self.fail('Second inference entered the slot.')

    @staticmethod
    def crash():
        raise LostProcess


if __name__ == '__main__':
    unittest.main()
