"""Versioned package definitions. Digests identify configuration, not signed provenance."""
from dataclasses import dataclass, asdict, field
from pathlib import Path
import hashlib
import json
import re
from .runtime import Budget, Harness, Registry


@dataclass(frozen=True)
class CapabilityRef:
    name: str
    version: str

    def __post_init__(self):
        if not isinstance(self.name, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.-]{0,127}', self.name):
            raise ValueError('invalid capability name')
        if not isinstance(self.version, str) or not self.version or self.version == 'unversioned':
            raise ValueError('capability must have an explicit version')


@dataclass(frozen=True)
class AgentPackage:
    name: str
    version: str
    model_identity: str
    capabilities: tuple[CapabilityRef, ...] = ()
    budget: Budget = field(default_factory=Budget)
    # A manifest never grants privileged actions by itself.
    schema_version: int = 1

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError('unsupported manifest schema')
        if not all(isinstance(x, str) and x for x in (self.name, self.version, self.model_identity)):
            raise ValueError('package identity required')
        if not isinstance(self.capabilities, tuple) or not all(isinstance(x, CapabilityRef) for x in self.capabilities):
            raise ValueError('invalid capability references')
        if len({x.name for x in self.capabilities}) != len(self.capabilities):
            raise ValueError('duplicate capability reference')
        if not isinstance(self.budget, Budget):
            raise ValueError('invalid package budget')

    @classmethod
    def load(cls, path):
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        data['capabilities'] = tuple(CapabilityRef(**r) for r in data.get('capabilities', []))
        data['budget'] = Budget(**data.get('budget', {}))
        return cls(**data)

    @property
    def digest(self):
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True, allow_nan=False).encode()).hexdigest()

    def build(self, model, registry: Registry, *, model_identity: str, allow_side_effects: bool = False):
        if model_identity != self.model_identity:
            raise ValueError('model identity mismatch')
        bound = registry.bind([r.name for r in self.capabilities])
        if any(bound[r.name].version != r.version for r in self.capabilities):
            raise ValueError('capability version mismatch')
        return Harness(model, registry, list(bound), self.budget,
                       allow_side_effects=allow_side_effects, model_identity=model_identity,
                       package_digest=self.digest)
