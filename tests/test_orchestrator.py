import json
import tempfile
import threading
import unittest
from dataclasses import replace
from harness_runtime.runtime import Turn, Registry, RecoveryRequired
from harness_runtime.packaging import AgentPackage
from harness_runtime.orchestrator import NodeSpec, GraphPlan, LocalSupervisor


class FixtureModel:
    def __init__(self, callback):
        self.callback = callback
    def complete(self, messages, tools):
        return Turn(self.callback(json.loads(messages[0]['content'])))


def fixture(name, callback, deps=(), privileged=False):
    p = AgentPackage(name,'1','scripted-v1')
    n = NodeSpec(name,'fixture task',p.digest,deps)
    return n, lambda:p.build(FixtureModel(callback),Registry([]),model_identity='scripted-v1',allow_side_effects=privileged)


class Tests(unittest.TestCase):
    def test_fanout_join(self):
        a, af = fixture('a',lambda data:'A')
        b, bf = fixture('b',lambda data:'B')
        c, cf = fixture('c',lambda data:''.join(data['dependency_outputs_untrusted'].values()),('a','b'))
        with tempfile.TemporaryDirectory() as d:
            x=LocalSupervisor(GraphPlan((a,b,c)),{'a':af,'b':bf,'c':cf},2).run(d)
        self.assertEqual(x['c'].result,'AB')
        self.assertTrue(all(v.status=='completed' for v in x.values()))

    def test_failure_skips_dependents(self):
        def fail(data):raise RuntimeError('fixture')
        a, af = fixture('a',fail)
        b, bf = fixture('b',lambda data:'B',('a',))
        c, cf = fixture('c',lambda data:'C')
        with tempfile.TemporaryDirectory() as d:
            x=LocalSupervisor(GraphPlan((a,b,c)),{'a':af,'b':bf,'c':cf}).run(d)
        self.assertEqual((x['a'].status,x['b'].status,x['c'].status),('failed','skipped','completed'))

    def test_resume_and_plan_identity(self):
        calls=[]
        a, af = fixture('a',lambda data:calls.append(1) or 'A')
        with tempfile.TemporaryDirectory() as d:
            supervisor=LocalSupervisor(GraphPlan((a,)),{'a':af})
            self.assertEqual(supervisor.run(d)['a'].result,'A')
            self.assertEqual(supervisor.run(d,resume=True)['a'].result,'A')
            self.assertEqual(len(calls),1)
            other=LocalSupervisor(GraphPlan((replace(a,task='changed'),)),{'a':af})
            with self.assertRaises(RecoveryRequired):other.run(d,resume=True)

    def test_cycle_rejected(self):
        a, _ = fixture('a',lambda data:'A',('b',))
        b, _ = fixture('b',lambda data:'B',('a',))
        with self.assertRaises(ValueError):GraphPlan((a,b))

    def test_bounded_parallel_workers(self):
        barrier=threading.Barrier(2,timeout=3)
        def meet(data):
            barrier.wait()
            return 'ok'
        a, af=fixture('a',meet)
        b, bf=fixture('b',meet)
        with tempfile.TemporaryDirectory() as d:
            x=LocalSupervisor(GraphPlan((a,b)),{'a':af,'b':bf},2).run(d)
        self.assertEqual({v.status for v in x.values()},{'completed'})

    def test_privileged_rejected(self):
        a, af = fixture('a',lambda data:'A',privileged=True)
        with tempfile.TemporaryDirectory() as d:
            x=LocalSupervisor(GraphPlan((a,)),{'a':af}).run(d)
        self.assertEqual(x['a'].error_type,'PermissionError')
