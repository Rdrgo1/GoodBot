"""Run or resume the paired specialist benchmark and export review evidence."""

import argparse
import json
import signal
import subprocess
import tempfile
import time
from contextlib import closing
from pathlib import Path
from threading import Event, Thread

import GoodBotAcademy as academy
from GoodBotBenchmark import local_client, read_local
from GoodBotJobs import ROOT, Budget, Case, Proposal, Task
from GoodBotWorkforce import Plan, Workforce

WORDS = """
import sys

for word in dict.fromkeys(word.lower() for word in sys.argv[1:]):
    print(word)
""".lstrip()
DOUBLE = """
import sys

print(int(sys.argv[1]) + 2)
""".lstrip()
MAINTENANCE = """
import sys


def main():
    a = int(sys.argv[1])
    print(a * 2)


if __name__ == '__main__':
    main()
""".lstrip()

CURRICULUM = (
    academy.Lesson(
        identifier='unicode-casefold', topic='Unicode casefold unique words',
        scope='GoodBot', signature='casefold mismatch after lowercasing unicode words',
        conditions='Case-insensitive uniqueness with a non-ASCII value.',
        versions='GoodBot v0.1.0, Python 3.12',
        action='When the task specifies Unicode caseless matching, apply str.casefold before comparing and printing.',
        evidence='docs/ACADEMY.md#unicode-casefold',
    ),
    academy.Lesson(
        identifier='verify-two-integers', topic='decimal integer twice double multiplication',
        scope='GoodBot', signature='arithmetic mismatch when doubling',
        conditions='A standalone CLI must print twice a decimal argument.',
        versions='GoodBot v0.1.0, Python 3.12',
        action='Convert the argument with int and multiply by two. Cover a negative integer as well as a positive one.',
        evidence='docs/ACADEMY.md#integer-doubling',
    ),
)


def matched_tasks(base: str) -> tuple[tuple[Task, str], ...]:
    """Return matched cases plus labelled seeded failures used in every arm."""
    return (
        (Task(
            objective='Print unique command-line words in first-seen order after casefolding each word. Print one per line.',
            base=base, path='examples/workforce_words.py', budget=Budget(attempts=2),
            cases=(Case(args=('Pear', 'PEAR'), stdout='pear\n'),
                   Case(args=('Straße', 'STRASSE'), stdout='strasse\n'),
                   Case(args=(), stdout='')),
        ), WORDS),
        (Task(
            objective='Read one decimal integer from the command line and print twice its value.',
            base=base, path='examples/workforce_double.py', budget=Budget(attempts=2),
            cases=(Case(args=('19',), stdout='38\n'), Case(args=('-4',), stdout='-8\n')),
        ), DOUBLE),
    )


def sample_resources(stopped: Event, peaks: dict) -> None:
    """Sample host RAM pressure and GPU memory without modifying system settings."""
    while not stopped.is_set():
        meminfo = Path('/proc/meminfo').read_text().splitlines()
        values = {line.split(':')[0]: int(line.split()[1]) for line in meminfo[:3]}
        if 'MemAvailable' in values:
            used = values['MemTotal'] - values['MemAvailable']
            peaks['system_ram_used_kib'] = max(peaks.get('system_ram_used_kib', 0), used)
        try:
            query = subprocess.check_output(
                ['/usr/bin/nvidia-smi', '--query-gpu=memory.used', '--format=csv,noheader,nounits'],
                text=True, stderr=subprocess.DEVNULL, timeout=2,
            )
            used = sum(int(line) for line in query.splitlines())
            peaks['gpu_used_mib'] = max(peaks.get('gpu_used_mib', 0), used)
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        stopped.wait(0.25)


def execute(store: Workforce, run: int, cancelled: Event, directory: Path, label: str) -> dict:
    """Drive one pending run to a stop and export its checked artifacts and metrics."""
    start = time.monotonic()
    stopped = Event()
    peaks = {}
    monitor = Thread(target=sample_resources, args=(stopped, peaks), daemon=True)
    monitor.start()
    try:
        while store.advance(run, cancelled):
            pass
    finally:
        stopped.set()
        monitor.join()
    snapshot = store.snapshot(run)
    snapshot.update(label=label, elapsed_seconds=time.monotonic() - start, peaks=peaks)
    details = [event['detail'] for event in snapshot['events']]
    snapshot['metrics'] = {
        'schema_valid_responses': sum(item.get('schema_valid') is True for item in details),
        'schema_rejected_responses': sum(item.get('schema_valid') is False for item in details),
        'generated_tokens': sum(item.get('generated_tokens') or 0 for item in details),
        'human_interventions': 0,
        'specialist_activations': sum(
            event['kind'] == 'claimed' and event['detail']['action'] in {'debugbot', 'janitorbot'}
            for event in snapshot['events']
        ),
        'functional_failures': sum(
            event['kind'] == 'verification' and any(
                item['status'] == 'failed' for item in event['detail']['receipt']['outcomes']
            ) for event in snapshot['events']
        ),
        'security_violations': sum(bool(item.get('security_violation')) for item in details),
        'repeated_candidates': sum(event['kind'] == 'repeated_candidate' for event in snapshot['events']),
    }
    for step in snapshot['steps']:
        if step['verified_hash']:
            sha = step['verified_hash']
            (directory / f'{sha}.patch').write_bytes(store.artifact(sha))
    with (directory / 'workforce.jsonl').open('a', encoding='utf-8') as stream:
        stream.write(json.dumps(snapshot) + '\n')
    print(json.dumps({'label': label, 'states': [step['state'] for step in snapshot['steps']],
                      'metrics': snapshot['metrics'], 'elapsed_seconds': snapshot['elapsed_seconds'],
                      'peaks': peaks}), flush=True)
    return snapshot


def main() -> None:
    """Run the curated matrix, enqueue a trusted plan, or resume an existing journal."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    demo = commands.add_parser('demo')
    demo.add_argument('--model', default='qwen3:8b')
    demo.add_argument('--thinking', choices=('off', 'on', 'default'), default='off')
    resume = commands.add_parser('resume')
    resume.add_argument('journal', type=Path)
    resume.add_argument('run', type=int)
    submit = commands.add_parser('submit')
    submit.add_argument('plan', type=Path)
    handoff = commands.add_parser('handoff')
    handoff.add_argument('--model', default='qwen3:8b')
    handoff.add_argument('--thinking', choices=('off', 'on', 'default'), default='off')
    lesson = commands.add_parser('propose-lesson')
    lesson.add_argument('journal', type=Path)
    lesson.add_argument('proposal', type=Path)
    review = commands.add_parser('review-lesson')
    review.add_argument('journal', type=Path)
    review.add_argument('identifier')
    cancelled = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: cancelled.set())
    args = parser.parse_args()
    if args.command == 'resume':
        store = Workforce(args.journal)
        result = execute(store, args.run, cancelled, store.path.parent, 'resume')
        if cancelled.is_set():
            raise SystemExit(130)
        if any(step['state'] != 'verified' for step in result['steps']):
            raise SystemExit(1)
        return
    if args.command in {'propose-lesson', 'review-lesson'}:
        store = Workforce(args.journal)
        with closing(store.connect()) as db, db:
            if args.command == 'propose-lesson':
                academy.propose(db, academy.Lesson.model_validate_json(read_local(args.proposal)))
            else:
                academy.review(db, args.identifier)
        return
    directory = Path(tempfile.mkdtemp(prefix='workforce-', dir=ROOT / 'logs'))
    store = Workforce(directory / 'workforce.sqlite3')
    print(directory, flush=True)
    if args.command == 'submit':
        plan = Plan.model_validate_json(read_local(args.plan))
        run = store.enqueue(plan)
        print(f'Queued run {run}', flush=True)
        return
    installed = {item.model or item.name: item.digest for item in local_client().list().models}
    if args.model not in installed:
        parser.error('Choose an installed model.')
    base = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    with closing(store.connect()) as db, db:
        for lesson in CURRICULUM:
            academy.propose(db, lesson)
            academy.review(db, lesson.identifier)
    settings = {'model': args.model, 'thinking': args.thinking}
    (directory / 'settings.json').write_text(json.dumps(settings | {
        'model_digest': installed[args.model], 'base': base,
    }) + '\n', encoding='utf-8')
    if args.command == 'handoff':
        task, source = matched_tasks(base)[1]
        run = store.enqueue(Plan(steps=(task,), debug=True, **settings),
                            Proposal(path=task.path, source=source))
        print(f'Queued run {run}', flush=True)
        store.advance(run, cancelled)
        store.advance(run, cancelled)
        snapshot = store.snapshot(run)
        (directory / 'handoff.json').write_text(json.dumps(snapshot) + '\n', encoding='utf-8')
        if not snapshot['steps'][0]['diagnosis']:
            raise SystemExit(1)
        print(f'Diagnosis committed. Resume {store.path} {run}.', flush=True)
        return
    for label, debug, lessons in (('A', False, False), ('B', True, False), ('C', True, True)):
        # Separate runs keep an unsuccessful assignment from censoring the other paired assignment.
        for task, source in matched_tasks(base):
            if cancelled.is_set():
                raise SystemExit(130)
            plan = Plan(steps=(task,), debug=debug, academy=lessons, **settings)
            run = store.enqueue(plan, Proposal(path=task.path, source=source))
            print(f'Queued run {run}', flush=True)
            execute(store, run, cancelled, directory, f'{label}:{task.path}')
    if not cancelled.is_set():
        task, _ = matched_tasks(base)[1]
        run = store.enqueue(Plan(steps=(task,), janitor=True, **settings),
                            Proposal(path=task.path, source=MAINTENANCE))
        print(f'Queued run {run}', flush=True)
        execute(store, run, cancelled, directory, 'janitor')
    if cancelled.is_set():
        raise SystemExit(130)


if __name__ == '__main__':
    main()
