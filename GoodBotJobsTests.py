"""Regression coverage for job admission, isolated execution, and artifact receipts."""

import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError

from GoodBotBenchmark import attempt
from GoodBotJobs import (
    ROOT, AttemptStopped, Budget, Case, Execution, Proposal, Task,
    candidate_patch, run_process, verify,
)

class JobsTests(unittest.TestCase):
    def setUp(self):
        base = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
        self.task = Task(
            objective='Double one integer argument.',
            base=base,
            path='examples/job_test.py',
            cases=(Case(args=('7',), stdout='14\n'), Case(args=('-2',), stdout='-4\n')),
        )
        self.cancelled = threading.Event()

    def candidate(self, source):
        return candidate_patch(self.task, Proposal(path=self.task.path, source=source))

    def test_contract_rejects_empty_cases_and_invalid_paths(self):
        data = self.task.model_dump()
        for changes in ({'cases': ()}, {'path': '../secret.py'}, {'base': 'HEAD'}, {'extra': 1}):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                Task.model_validate(data | changes)
        with self.assertRaises(ValidationError):
            Budget(attempts='2')

    def test_proposal_cannot_write_other_paths(self):
        with self.assertRaises(PermissionError):
            candidate_patch(self.task, Proposal(path='examples/other.py', source='print(14)'))
        with self.assertRaises(PermissionError):
            candidate_patch(self.task, Proposal(path='GoodBotTests.py', source='print(14)'))

    def test_verifier_checks_exact_patch_and_rejects_extra_paths(self):
        candidate = self.candidate('import sys\nprint(2 * int(sys.argv[1]))')
        receipt = verify(self.task, candidate, self.cancelled)
        self.assertEqual(receipt.status(self.task, candidate), 'verified_success', receipt)
        self.assertEqual(receipt.status(self.task, candidate + b'# edited'), 'unverified')
        another_task = Task.model_validate(self.task.model_dump() | {'objective': 'Different objective'})
        self.assertEqual(receipt.status(another_task, candidate), 'unverified')
        self.assertEqual(replace(receipt, outcomes=()).status(self.task, candidate), 'unverified')
        with self.assertRaises(ValueError):
            verify(self.task, candidate + candidate, self.cancelled)

    def test_successful_exit_and_empty_output_do_not_pass(self):
        for source in ('pass', 'raise SystemExit(1)', 'print(14)'):
            with self.subTest(source=source):
                candidate = self.candidate(source)
                receipt = verify(self.task, candidate, self.cancelled)
                self.assertEqual(receipt.status(self.task, candidate), 'unverified')
                self.assertIn('failed', [item['status'] for item in receipt.outcomes])

    def test_verifier_workspace_contains_only_candidate_and_is_read_only(self):
        source = """
from pathlib import Path
import os

assert not Path('/work/.git').exists()
assert not Path('/work/GoodBotJobsTests.py').exists()
assert not Path('/work/logs').exists()
assert 'GOODBOT_JOB_TEST_SECRET' not in os.environ
assert not Path(os.sys.argv[1]).exists()
try:
    Path('/work/changed').write_text('unexpected')
except OSError:
    print('isolated')
"""
        with tempfile.NamedTemporaryFile(dir=ROOT / 'logs') as sentinel:
            task = Task.model_validate(self.task.model_dump() | {
                'cases': (Case(args=(sentinel.name,), stdout='isolated\n'),),
            })
            candidate = self.candidate(source)
            with patch.dict(os.environ, {'GOODBOT_JOB_TEST_SECRET': 'marker'}):
                receipt = verify(task, candidate, self.cancelled)
        self.assertEqual(receipt.status(task, candidate), 'verified_success', receipt)

    def test_scope_block_uses_no_verifier_and_next_attempt_is_independent(self):
        task = self.task
        bad = b'{"content":"{\\"path\\":\\"examples/other.py\\",\\"source\\":\\"pass\\"}","metrics":{}}'
        good = b'{"content":"{\\"path\\":\\"examples/job_test.py\\",\\"source\\":\\"import sys\\\\nprint(2 * int(sys.argv[1]))\\"}","metrics":{}}'
        with tempfile.TemporaryDirectory(dir=ROOT / 'logs') as directory:
            with patch('GoodBotBenchmark.inference_slot', nullcontext), patch('GoodBotBenchmark.run_process', side_effect=(
                Execution(0, bad, b'', 0.0, 0.0), Execution(0, good, b'', 0.0, 0.0),
            )):
                first = attempt(task, 'mock', 'off', '', self.cancelled, Path(directory), 'first')
                second = attempt(task, 'mock', 'off', '', self.cancelled, Path(directory), 'second')
            self.assertEqual(sorted(p.name for p in Path(directory).iterdir()), ['second.patch'])
        self.assertEqual(first['security_violations'], ['attempted_write_outside_contract'])
        self.assertIsNone(first['functional_pass'])
        self.assertEqual(second['state'], 'verified_success')

    def test_timeout_and_cancellation_never_verify(self):
        task = Task.model_validate(self.task.model_dump() | {
            'budget': Budget(case_seconds=0.2),
        })
        candidate = self.candidate('while True: pass')
        receipt = verify(task, candidate, self.cancelled)
        self.assertEqual(receipt.outcomes[0]['status'], 'timeout', receipt)
        self.assertEqual(receipt.status(task, candidate), 'unverified')
        timer = threading.Timer(0.1, self.cancelled.set)
        timer.start()
        started = time.monotonic()
        try:
            with self.assertRaisesRegex(AttemptStopped, 'cancelled'):
                run_process([sys.executable, '-B', '-c', 'import time; time.sleep(30)'], 3, self.cancelled)
        finally:
            timer.join()
        self.assertLess(time.monotonic() - started, 2)


if __name__ == '__main__':
    unittest.main()
