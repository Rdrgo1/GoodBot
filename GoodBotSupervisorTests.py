import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import GoodBotHands as hands
import GoodBotNerves as nerves
import GoodBotBrain as brain
from GoodBotSupervisor import Supervisor, load_assignment, MAX_ATTEMPTS
from GoodBotWatchdog import Watchdog, DuplicateAction


def reply(name=None,args=None,text='done'):
    calls=[] if name is None else [SimpleNamespace(function=SimpleNamespace(name=name,arguments=args))]
    message=SimpleNamespace(tool_calls=calls,content=text if not calls else '',model_dump=lambda **kw:{'role':'assistant','content':text if not calls else '',**({'tool_calls':[{'function':{'name':name,'arguments':args}}]} if calls else {})})
    return SimpleNamespace(eval_count=10,message=message)


class SupervisorTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup); self.root=Path(temp.name)
        for name in ('WORKSPACE','LOG_DIR'):
            folder=self.root/name; folder.mkdir(); p=patch.object(hands,name,folder); p.start(); self.addCleanup(p.stop)
        self.db=Supervisor(self.root/'tasks.sqlite3')
        output=redirect_stdout(io.StringIO()); output.__enter__(); self.addCleanup(output.__exit__,None,None,None)

    def tool(self,name,args,mode='ask'):
        with patch('builtins.input',return_value='y'):
            return json.loads(nerves.execute_tool(name,args,mode))

    def scripted(self,replies,approval='y',runner=None):
        task=self.db.create('Original assignment\nSecond line')
        with patch.object(brain.client,'chat',side_effect=replies) as chat, patch('builtins.input',return_value=approval):
            self.db.run(task,runner=runner)
        return task,chat.call_count

    def test_schema_feedback(self):
        r=self.tool('write_python',{'path':'a.py','content':'x=1'})
        self.assertTrue(r['recoverable']); self.assertEqual(r['expected_schema']['properties']['lines']['type'],'array')

    def test_existing_file_recoverable_unchanged(self):
        p=hands.WORKSPACE/'README.md'; p.write_text('old')
        r=self.tool('create_file',{'path':'README.md','content':'new'})
        self.assertTrue(r['recoverable']); self.assertEqual(p.read_text(),'old')

    def test_missing_file_recoverable(self):
        self.assertTrue(self.tool('read_file',{'path':'missing'})['recoverable'])

    def test_permission_errors_fatal(self):
        for name,args,mode in [('write_python',{'path':'../x.py'},'ask'),('write_python',{},'read_only'),('unknown',{},'ask')]:
            self.assertFalse(self.tool(name,args,mode)['recoverable'])

    def test_symlink_hardlink_rejected(self):
        p=hands.WORKSPACE/'file'; p.write_text('old'); (hands.WORKSPACE/'sym').symlink_to(p); (hands.WORKSPACE/'hard').hardlink_to(p)
        for name in ('sym','hard'):
            self.assertFalse(self.tool('read_file',{'path':name})['recoverable'])

    def test_duplicate_counted(self):
        w=Watchdog(); w.before_tool('list_files',{'path':'.'})
        with self.assertRaises(DuplicateAction): w.before_tool('list_files',{'path':'.'})
        self.assertEqual(w.tool_calls,2)

    def test_persistent_task_and_events(self):
        task=self.db.create('line 1\nline 2'); self.db.begin(task); self.db.checkpoint(task,'round',{'round':1}); self.db.finish(task,'paused','budget')
        new=Supervisor(self.db.path); self.assertEqual(new.get(task)['objective'],'line 1\nline 2'); self.assertEqual(new.get(task)['status'],'paused'); self.assertEqual(len(new.recent(task)),1)

    def test_assignment_multiline(self):
        folder=self.root/'assignments'; folder.mkdir(); (folder/'pong.txt').write_text('first\nsecond\n')
        self.assertEqual(load_assignment('assignments/pong.txt',self.root),'first\nsecond')
        with self.assertRaises(PermissionError): load_assignment('../secret.txt',self.root)
        (folder/'link.txt').symlink_to(folder/'pong.txt')
        with self.assertRaises(PermissionError): load_assignment('link.txt',self.root)

    def test_attempt_limit(self):
        task=self.db.create('x')
        for _ in range(MAX_ATTEMPTS): self.db.begin(task); self.db.finish(task,'paused','x')
        with self.assertRaises(ValueError): self.db.begin(task)

    def test_blocked_no_resume(self):
        task=self.db.create('x'); self.db.begin(task); self.db.finish(task,'blocked','denied')
        with self.assertRaises(PermissionError): self.db.begin(task)

    def test_interruption_recovery(self):
        task=self.db.create('x'); self.db.begin(task); self.db.recover_interrupted(); self.assertEqual(self.db.get(task)['status'],'interrupted')

    def test_resume_context(self):
        task=self.db.create('original'); self.db.begin(task); self.db.checkpoint(task,'tool_result',{'result':'evidence'}); self.db.finish(task,'paused','prior')
        def runner(prompt,permissions,**kw):
            self.assertIn('original',prompt); self.assertIn('evidence',prompt); self.assertEqual(permissions,'read_only'); self.assertTrue(kw['isolated']); return {'status':'review','answer':'summary'}
        self.db.run(task,'read_only',runner); self.assertEqual(self.db.get(task)['attempts'],2)

    def test_model_recovers_schema_and_existing_file(self):
        (hands.WORKSPACE/'README.md').write_text('existing')
        task,count=self.scripted([reply('create_file',{'path':'README.md','content':'new'}),reply('write_python',{'path':'a.py','content':'x=1'}),reply('write_python',{'path':'a.py','lines':['x=1']}),reply()])
        self.assertEqual(count,4); self.assertEqual(self.db.get(task)['status'],'review'); self.assertEqual((hands.WORKSPACE/'a.py').read_text(),'x=1\n'); self.assertEqual((hands.WORKSPACE/'README.md').read_text(),'existing')

    def test_model_denial_stops(self):
        task,count=self.scripted([reply('create_folder',{'path':'x'}),reply()],approval='n')
        self.assertEqual(count,1); self.assertEqual(self.db.get(task)['status'],'blocked'); self.assertFalse((hands.WORKSPACE/'x').exists())

    def test_duplicate_recovery_bounded(self):
        task,count=self.scripted([reply('list_files',{'path':'.'})]*10)
        self.assertEqual(count,1+brain.MAX_RECOVERIES); self.assertEqual(self.db.get(task)['status'],'paused')

    def test_no_tool_continuation_bounded(self):
        task,count=self.scripted([reply()]*5)
        self.assertEqual(count,1+brain.MAX_EMPTY_CONTINUATIONS); self.assertEqual(self.db.get(task)['status'],'paused')

    def test_sandbox_setup_failure_fatal(self):
        (hands.WORKSPACE/'a.py').write_text('print(1)')
        with patch.dict(nerves.TOOL_REGISTRY,{'run_python':lambda path:json.dumps({'exit_code':1,'stdout':'','stderr':'bwrap: setup failed','timed_out':False})}):
            task,count=self.scripted([reply('run_python',{'path':'a.py'}),reply()])
        self.assertEqual(count,1); self.assertEqual(self.db.get(task)['status'],'blocked')

    def test_runtime_retest_after_change(self):
        def run(path):
            good=(hands.WORKSPACE/path).read_text()=='print(2)\n'
            return json.dumps({'path':path,'exit_code':0 if good else 1,'timed_out':False,'stdout':'2\n' if good else '', 'stderr':'' if good else 'error'})
        with patch.dict(nerves.TOOL_REGISTRY,{'run_python':run}):
            task,count=self.scripted([reply('write_python',{'path':'a.py','lines':['print(1)']}),reply('run_python',{'path':'a.py'}),reply('run_python',{'path':'a.py'}),reply('write_python',{'path':'a.py','lines':['print(2)']}),reply('run_python',{'path':'a.py'}),reply()])
        self.assertEqual(count,6); self.assertEqual(self.db.get(task)['status'],'review')

if __name__=='__main__': unittest.main(verbosity=2)
