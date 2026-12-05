"""Bound agent resource use, detect retries, and record evidence for tool outcomes."""

import hashlib
import json
import time
from collections import Counter
from datetime import datetime
import GoodBotHands as hands
import GoodBotCode as code

MAX_TOOL_CALLS = 8
MAX_ROUNDS = 5
MAX_GENERATED_TOKENS = 8192
MAX_TOKENS_PER_ROUND = 2048
MAX_TASK_SECONDS = 300

class WatchdogError(Exception):
    """Signal an exhausted budget or a workspace state that cannot be checked safely."""
    pass

class DuplicateAction(WatchdogError):
    """Signal a repeated request against equivalent observed workspace state."""
    pass

class Watchdog:
    """Track limits and evidence for one tool-enabled attempt."""
    def __init__(self, engineer=False):
        """Start an attempt with the selected mode budgets."""
        self.started=time.monotonic()
        self.rounds=self.tool_calls=self.generated_tokens=0
        self.seen_actions=set()
        self.evidence=[]
        self.max_calls=24 if engineer else MAX_TOOL_CALLS
        self.max_rounds=16 if engineer else MAX_ROUNDS
        self.max_tokens=32768 if engineer else MAX_GENERATED_TOKENS
        self.per_round=8192 if engineer else MAX_TOKENS_PER_ROUND
        self.max_seconds=1200 if engineer else MAX_TASK_SECONDS

    def elapsed(self):
        """Return monotonic seconds since the attempt started."""
        return time.monotonic()-self.started

    def check_time(self):
        """Stop the attempt when its wall-clock budget has elapsed."""
        if self.elapsed()>=self.max_seconds:
            raise WatchdogError('Task time budget exceeded.')

    def start_round(self):
        """Reserve a round and return its generation token allowance."""
        self.check_time()
        if self.rounds>=self.max_rounds:
            raise WatchdogError('Maximum AI rounds reached.')
        remaining=self.max_tokens-self.generated_tokens
        if remaining<=0:
            raise WatchdogError('Token budget exhausted.')
        self.rounds+=1
        return min(remaining,self.per_round)

    def record_generation(self,count):
        """Account for generated tokens and check elapsed time."""
        self.generated_tokens+=int(count or 0)
        self.check_time()

    def workspace_fingerprint(self):
        """Hash bounded workspace contents so dependency edits permit a retest."""
        # Hash relative paths and contents, including dependencies; bounded scan.
        digest=hashlib.sha256()
        total=0
        entries=[]
        for p in hands.WORKSPACE.rglob('*'):
            if len(entries)>=2048:
                raise WatchdogError('Workspace fingerprint entry limit reached.')
            entries.append(p)
        for p in sorted(entries):
            self.check_time()
            if p.is_symlink():
                raise WatchdogError('Symlink in workspace; cannot fingerprint safely.')
            rel=str(p.relative_to(hands.WORKSPACE))
            digest.update(json.dumps(rel).encode())
            if p.is_dir():
                digest.update(b'D')
                continue
            if not p.is_file():
                raise WatchdogError('Nonregular workspace entry.')
            info=p.stat()
            if info.st_nlink != 1:
                raise WatchdogError('Hard-linked workspace entry; cannot fingerprint safely.')
            size=info.st_size
            total+=size
            if size>hands.MAX_FILE_SIZE or total>32*1024*1024:
                raise WatchdogError('Workspace fingerprint size limit reached.')
            digest.update(hashlib.sha256(p.read_bytes()).digest())
        return digest.hexdigest()

    def before_tool(self,name,arguments):
        """Count the request, reject repeats, and capture append evidence."""
        self.check_time()
        if self.tool_calls>=self.max_calls:
            raise WatchdogError('Tool call limit reached.')
        state=self.workspace_fingerprint() if name in {'run_python','read_file','list_files','write_python','create_file','create_folder'} else None
        fingerprint=json.dumps([name,arguments,state],sort_keys=True)
        self.tool_calls+=1
        if fingerprint in self.seen_actions:
            raise DuplicateAction(f'Repeated tool call blocked: {name}')
        self.seen_actions.add(fingerprint)
        snapshot={}
        if name=='append_file':
            try:
                target=hands.safe_path(arguments['path'])
                if target.is_file() and target.stat().st_size<=hands.MAX_FILE_SIZE:
                    snapshot['original']=target.read_bytes()
            except Exception:
                pass
        return snapshot

    def verify_tool(self,name,arguments,result,snapshot):
        """Check a tool envelope and record workspace or program evidence.

        A program report can be valid evidence of a timeout or failed exit.
        """
        try:
            data=json.loads(result)
            if not data.get('success'):
                self.record_evidence(name,'FAILED',data.get('error','Unknown error.'))
                return False
            if name=='run_python':
                report=data['result']
                status='PROGRAM_TIMEOUT' if report['timed_out'] else ('PROGRAM_ERROR' if report['exit_code']!=0 else 'PROGRAM_EXIT_OK')
                self.record_evidence(name,status,json.dumps(report))
                return True
            target=hands.safe_path(arguments['path'])
            if name=='create_folder':
                verified=target.is_dir()
            elif name=='create_file':
                verified=target.is_file() and target.read_bytes()==arguments['content'].encode('utf-8')
            elif name=='write_python':
                verified=target.is_file() and target.read_bytes()==code.source_bytes(arguments['lines'])
            elif name=='append_file':
                old=snapshot.get('original')
                verified=old is not None and target.is_file() and target.read_bytes()==old+arguments['content'].encode('utf-8')
            elif name=='read_file':
                verified=target.is_file() and target.read_bytes().decode('utf-8')[:16000]==data.get('result')
            elif name=='list_files':
                verified=target.is_dir()
            else:
                verified=False
            self.record_evidence(name,'VERIFIED' if verified else 'UNVERIFIED',arguments.get('path',''))
            return verified
        except Exception as error:
            self.record_evidence(name,'UNVERIFIED',str(error))
            return False

    def record_evidence(self,name,status,detail):
        """Record evidence in the attempt, console, and append-only log."""
        record={'timestamp':datetime.now().isoformat(),'tool':name,'status':status,'detail':detail}
        self.evidence.append(record)
        print(f'[WATCHDOG] {status}: {name}')
        with (hands.LOG_DIR/'watchdog.jsonl').open('a',encoding='utf-8') as f:
            f.write(json.dumps(record)+'\n')

    def report(self):
        """Summarize budgets, elapsed time, and recorded outcomes."""
        counts = Counter(item['status'] for item in self.evidence)
        return '\n--- WATCHDOG REPORT ---\n'+ '\n'.join([
            f'AI rounds: {self.rounds}/{self.max_rounds}',f'Tool calls: {self.tool_calls}/{self.max_calls}',f'Generated tokens: {self.generated_tokens}/{self.max_tokens}',
            *[f'{label}: {counts.get(key,0)}' for key,label in [('VERIFIED','Verified operations'),('FAILED','Failed operations'),('UNVERIFIED','Unverified operations'),('PROGRAM_EXIT_OK','Successful program exits'),('PROGRAM_ERROR','Program errors'),('PROGRAM_TIMEOUT','Program timeouts')]],f'Elapsed time: {self.elapsed():.2f}s','-----------------------'])+'\n'
