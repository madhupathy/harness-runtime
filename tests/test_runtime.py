import tempfile,unittest
from pathlib import Path
from harness_runtime.runtime import *
from harness_runtime.demo import ScriptedModel
class Tests(unittest.TestCase):
    def test_run_and_resume(self):
        with tempfile.TemporaryDirectory() as d:
            calls=[];h=Harness(ScriptedModel(),Registry([Tool('lookup','lookup',{},lambda a:calls.append(a) or 'ok',False)]),['lookup']);cp=Checkpoint(Path(d)/'c');self.assertEqual(h.run('demo',cp)[0],'done');self.assertEqual(h.run('demo',cp,resume=True)[0],'done');self.assertEqual(len(calls),1)
    def test_unauthorized(self):
        with tempfile.TemporaryDirectory() as d:
            h=Harness(ScriptedModel(),Registry([Tool('lookup','lookup',{},lambda a:'no',True)]),['lookup'])
            with self.assertRaises(PermissionError):h.run('demo',Checkpoint(Path(d)/'c'))
    def test_uncertain(self):
        def fail(a):raise OSError('uncertain')
        with tempfile.TemporaryDirectory() as d:
            h=Harness(ScriptedModel(),Registry([Tool('lookup','lookup',{},fail,False)]),['lookup']);cp=Checkpoint(Path(d)/'c')
            with self.assertRaises(OSError):h.run('demo',cp)
            with self.assertRaises(RecoveryRequired):h.run('demo',cp,resume=True)
    def test_context(self):
        with tempfile.TemporaryDirectory() as d:
            h=Harness(ScriptedModel(),Registry([]),[],Budget(context_chars=5))
            with self.assertRaises(RuntimeError):h.run('demo',Checkpoint(Path(d)/'c'))
