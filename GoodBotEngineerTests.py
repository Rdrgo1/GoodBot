import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import GoodBotHands as hands
import GoodBotCode as code
import GoodBotNerves as nerves
from GoodBotWatchdog import Watchdog, WatchdogError

class EngineerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        for name in ('WORKSPACE','LOG_DIR'):
            p=self.root/name; p.mkdir()
            patcher=patch.object(hands,name,p); patcher.start(); self.addCleanup(patcher.stop)

    def test_repair_and_backup(self):
        p=hands.WORKSPACE/'calc.py'; bad=b'def f():\\n    return 1'; p.write_bytes(bad)
        code.write_python('calc.py',['print(sum(range(1, 101)))'])
        self.assertEqual(p.read_text(),'print(sum(range(1, 101)))\n')
        self.assertEqual(next((hands.LOG_DIR/'source_backups').iterdir()).read_bytes(),bad)

    def test_preserve_string_escape(self):
        code.write_python('a.py',[r'print("hello\nworld")'])
        self.assertEqual((hands.WORKSPACE/'a.py').read_text(),r'print("hello\nworld")'+'\n')

    def test_invalid_source_unchanged(self):
        p=hands.WORKSPACE/'a.py'; p.write_text('print(1)')
        with self.assertRaises(code.SourceError): code.write_python('a.py',[r'def f():\n    return 1'])
        self.assertEqual(p.read_text(),'print(1)')
        self.assertFalse((hands.LOG_DIR/'source_backups').exists())

    def test_path_escape(self):
        with self.assertRaises(PermissionError): code.write_python('../a.py',['print(1)'])

    def test_symlink(self):
        p=hands.WORKSPACE/'real.py'; p.write_text('print(1)'); (hands.WORKSPACE/'link.py').symlink_to(p)
        with self.assertRaises(PermissionError): code.write_python('link.py',['print(2)'])

    def test_hardlink(self):
        p=hands.WORKSPACE/'real.py'; p.write_text('print(1)'); (hands.WORKSPACE/'link.py').hardlink_to(p)
        with self.assertRaises(PermissionError): code.write_python('link.py',['print(2)'])

    def test_approval_denied(self):
        with patch('builtins.input',return_value='n'):
            result=json.loads(nerves.execute_tool('write_python',{'path':'a.py','lines':['print(1)']}))
        self.assertFalse(result['success']); self.assertFalse(result['recoverable']); self.assertFalse((hands.WORKSPACE/'a.py').exists())

    def test_readonly(self):
        result=json.loads(nerves.execute_tool('write_python',{'path':'a.py','lines':['print(1)']},'read_only'))
        self.assertFalse(result['success']); self.assertFalse(result['recoverable'])

    def test_validation_recoverable(self):
        result=json.loads(nerves.execute_tool('write_python',{'path':'a.py','lines':['def x(:']}))
        self.assertFalse(result['success']); self.assertTrue(result['recoverable'])

    def test_legacy_python_writes_blocked(self):
        for name in ('create_file','append_file'):
            result=json.loads(nerves.execute_tool(name,{'path':'a.py','content':'print(1)'}))
            self.assertFalse(result['success'])

    def test_rerun_changed_source(self):
        code.write_python('a.py',['print(1)']); w=Watchdog(); args={'path':'a.py'}
        w.before_tool('run_python',args)
        with self.assertRaises(WatchdogError): w.before_tool('run_python',args)
        code.write_python('a.py',['print(2)']); w.before_tool('run_python',args)
        code.write_python('a.py',['print(1)'])
        with self.assertRaises(WatchdogError): w.before_tool('run_python',args)

    def test_dependency_change(self):
        code.write_python('a.py',['import b']); code.write_python('b.py',['x=1']); w=Watchdog(); args={'path':'a.py'}
        w.before_tool('run_python',args); code.write_python('b.py',['x=2']); w.before_tool('run_python',args)

    def test_write_verification(self):
        args={'path':'a.py','lines':['print(1)']}; w=Watchdog(); snapshot=w.before_tool('write_python',args)
        with patch('builtins.input',return_value='y'): result=nerves.execute_tool('write_python',args)
        self.assertTrue(w.verify_tool('write_python',args,result,snapshot))

    def test_engineer_limits(self):
        w=Watchdog(engineer=True); self.assertEqual(w.start_round(),8192)
        w.generated_tokens=w.max_tokens
        with self.assertRaises(WatchdogError): w.start_round()

if __name__=='__main__': unittest.main(verbosity=2)
