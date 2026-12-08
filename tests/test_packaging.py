import unittest
import tempfile
from pathlib import Path
from dataclasses import replace
from harness_runtime.packaging import AgentPackage, CapabilityRef
from harness_runtime.runtime import Registry, Tool, Checkpoint, RecoveryRequired, Harness, Turn, Action, Budget
from harness_runtime.demo import ScriptedModel
from harness_runtime.telemetry import execute_profiled, RunIdentity, Verdict


class UsageModel:
    def complete(self, messages, tools):
        if any(m['role']=='tool' for m in messages):
            return Turn('done', input_tokens=20, output_tokens=3)
        return Turn(actions=[Action('lookup',{'key':'synthetic'})],input_tokens=10,output_tokens=2)


class Tests(unittest.TestCase):
    def setUp(self):
        self.tool=Tool('lookup','lookup',{},lambda a:'synthetic',False,'1.0')
        self.registry=Registry([self.tool])
        self.pkg=AgentPackage('demo','1.0','script-v1',(CapabilityRef('lookup','1.0'),))

    def test_manifest(self):
        self.assertEqual(self.pkg.digest, replace(self.pkg).digest)
        self.assertNotEqual(self.pkg.digest,replace(self.pkg,version='2.0').digest)
        self.pkg.build(UsageModel(),self.registry,model_identity='script-v1')
        with self.assertRaises(ValueError): self.pkg.build(UsageModel(),self.registry,model_identity='other')
        with self.assertRaises(ValueError): replace(self.pkg,capabilities=(CapabilityRef('lookup','2.0'),)).build(UsageModel(),self.registry,model_identity='script-v1')

    def test_config_change_blocks_resume(self):
        with tempfile.TemporaryDirectory() as d:
            cp=Checkpoint(Path(d)/'c')
            h=self.pkg.build(UsageModel(),self.registry,model_identity='script-v1')
            h.run('task',cp)
            other=replace(self.pkg,version='2.0').build(UsageModel(),self.registry,model_identity='script-v1')
            with self.assertRaises(RecoveryRequired):other.run('task',cp,resume=True)

    def test_lock(self):
        with tempfile.TemporaryDirectory() as d:
            cp=Checkpoint(Path(d)/'c')
            with cp.claim():
                with self.assertRaises(RecoveryRequired):cp.claim().__enter__()
            with cp.claim():pass

    def test_schema_counts_context(self):
        h=Harness(UsageModel(),Registry([Tool('lookup','x'*1000,{},lambda a:'ok',False)]),['lookup'],Budget(context_chars=100))
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(RuntimeError):h.run('task',Checkpoint(Path(d)/'c'))

    def test_profiled_usage_and_verification(self):
        with tempfile.TemporaryDirectory() as d:
            h=self.pkg.build(UsageModel(),self.registry,model_identity='script-v1')
            x=execute_profiled(h,'SENSITIVE_SYNTHETIC_TASK',Checkpoint(Path(d)/'c'),RunIdentity('r','task-id',0,'structured','env','verify'),lambda result:Verdict(result=='done',0))
            self.assertTrue(x.record.accepted)
            self.assertEqual((x.record.input_tokens,x.record.output_tokens),(30,5))
            self.assertNotIn('SENSITIVE_SYNTHETIC_TASK',str(x.record))
            self.assertEqual([s.kind for s in x.record.spans if s.kind in {'model','tool','eval'}],['model','tool','model','eval'])
            self.assertEqual({s.kind for s in x.record.spans},{'model','tool','eval','checkpoint','context','policy'})

    def test_failed_attempt_is_recorded(self):
        h=Harness(UsageModel(),Registry([]),[],model_identity='script-v1')
        with tempfile.TemporaryDirectory() as d:
            x=execute_profiled(h,'task',Checkpoint(Path(d)/'c'),RunIdentity('r','task-id',0,'structured','env','verify'),lambda result:Verdict(True,0))
            self.assertFalse(x.record.accepted)
            self.assertEqual(x.error_type,'PermissionError')
            self.assertEqual(x.record.tokens,12)

    def test_unknown_usage(self):
        h=self.pkg.build(ScriptedModel(),self.registry,model_identity='script-v1')
        with tempfile.TemporaryDirectory() as d:
            x=execute_profiled(h,'task',Checkpoint(Path(d)/'c'),RunIdentity('r','task-id',0,'structured','env','verify'),lambda result:Verdict(True,0))
            self.assertIsNone(x.record.tokens)
