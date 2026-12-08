"""Bounded local DAG supervisor; no dynamic delegation, distributed leases or hard cancellation."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, asdict
from collections.abc import Callable, Mapping
from pathlib import Path
import hashlib
import json
import re
import time
from .runtime import Harness, Checkpoint, RecoveryRequired


@dataclass(frozen=True)
class NodeSpec:
    name: str
    task: str
    package_digest: str
    depends_on: tuple[str, ...] = ()

    def __post_init__(self):
        if not isinstance(self.name, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}', self.name):
            raise ValueError('invalid node identity')
        if not isinstance(self.task, str) or not self.task or len(self.task.encode()) > 32768:
            raise ValueError('invalid or oversized node task')
        if not isinstance(self.package_digest, str) or not re.fullmatch(r'[a-f0-9]{64}', self.package_digest):
            raise ValueError('node needs an explicit package digest')
        if not isinstance(self.depends_on, tuple) or not all(isinstance(d, str) for d in self.depends_on) or len(set(self.depends_on)) != len(self.depends_on):
            raise ValueError('invalid dependency list')


@dataclass(frozen=True)
class GraphPlan:
    nodes: tuple[NodeSpec, ...]
    version: str = '1'

    def __post_init__(self):
        if not isinstance(self.nodes, tuple) or not 1 <= len(self.nodes) <= 128 or not all(isinstance(n, NodeSpec) for n in self.nodes):
            raise ValueError('need 1 to 128 valid nodes')
        if not isinstance(self.version, str) or not self.version:
            raise ValueError('graph version required')
        names = {n.name for n in self.nodes}
        if len(names) != len(self.nodes) or any(d not in names for n in self.nodes for d in n.depends_on):
            raise ValueError('duplicate node or missing dependency')
        remaining = {n.name: set(n.depends_on) for n in self.nodes}
        while remaining:
            ready = {k for k, deps in remaining.items() if not deps}
            if not ready:
                raise ValueError('graph contains a cycle')
            remaining = {k: deps-ready for k, deps in remaining.items() if k not in ready}

    @property
    def digest(self):
        body = {'version': self.version, 'nodes': [asdict(n) for n in sorted(self.nodes,key=lambda n:n.name)]}
        return hashlib.sha256(json.dumps(body,sort_keys=True,allow_nan=False).encode()).hexdigest()


@dataclass(frozen=True)
class NodeResult:
    status: str
    result: str | None = None
    error_type: str | None = None
    elapsed_ms: float = 0


class LocalSupervisor:
    """Trusted local factories, versioned graph and per-node checkpoints.

    A completed node returned a result; this is not an independently verified success.
    Only read-only harness bindings are allowed. Dependencies are untrusted data, not authority.
    The thread pool bounds concurrent nodes; adapters must enforce their own blocking-call deadlines.
    """
    def __init__(self, plan: GraphPlan, factories: Mapping[str, Callable[[], Harness]], max_workers: int = 4):
        if set(factories) != {n.name for n in plan.nodes}:
            raise ValueError('each node needs exactly one trusted factory')
        if type(max_workers) is not int or not 1 <= max_workers <= 16:
            raise ValueError('max_workers must be 1 to 16')
        self.plan, self.factories, self.max_workers = plan, dict(factories), max_workers

    def run(self, directory, *, resume=False):
        directory = Path(directory)
        graph = Checkpoint(directory/'graph.json')
        with graph.claim():
            if resume:
                if not graph.path.exists() or graph.read().get('plan_digest') != self.plan.digest:
                    raise RecoveryRequired('graph plan mismatch or missing graph checkpoint')
            else:
                if graph.path.exists():
                    raise RecoveryRequired('graph checkpoint already exists')
                graph.write({'plan_digest': self.plan.digest})
            results = {}
            pending = {n.name: n for n in self.plan.nodes}
            with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
                while pending:
                    ready = [n for n in pending.values() if all(d in results for d in n.depends_on)]
                    if not ready:
                        raise RuntimeError('graph made no progress')
                    futures = {}
                    for n in ready:
                        if any(results[d].status != 'completed' for d in n.depends_on):
                            results[n.name] = NodeResult('skipped',error_type='DependencyFailed')
                        else:
                            deps = {d: results[d].result for d in n.depends_on}
                            futures[n.name] = pool.submit(self._node,n,deps,directory,resume)
                        del pending[n.name]
                    for name, future in futures.items():
                        results[name] = future.result()
            return results

    def _node(self, node, deps, directory, resume):
        start = time.monotonic_ns()
        try:
            harness = self.factories[node.name]()
            if not isinstance(harness,Harness) or harness.package_digest != node.package_digest:
                raise ValueError('factory package identity mismatch')
            if harness.allow_side_effects:
                raise PermissionError('local supervisor does not authorize privileged actions')
            task = json.dumps({'task':node.task,'dependency_outputs_untrusted':deps},sort_keys=True,ensure_ascii=False)
            cp = Checkpoint(directory/('node-'+node.name+'.json'))
            result, _ = harness.run(task,cp,resume=resume and cp.path.exists())
            if not isinstance(result,str):
                raise TypeError('node must return text')
            return NodeResult('completed',result,elapsed_ms=(time.monotonic_ns()-start)/1e6)
        except Exception as exc:
            return NodeResult('failed',error_type=type(exc).__name__,elapsed_ms=(time.monotonic_ns()-start)/1e6)
