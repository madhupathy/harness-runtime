"""Fresh-run measurement bridge to the independent profiler. No task or tool content exported."""
from dataclasses import dataclass, field
from collections.abc import Callable
import time
from harness_profiler.core import Run, Span
from .runtime import Harness, Checkpoint, Turn


@dataclass
class Measurement:
    start: float = field(default_factory=time.monotonic)
    spans: list[Span] = field(default_factory=list)
    input_tokens: int | None = 0
    output_tokens: int | None = 0

    def add_usage(self, turn: Turn):
        for key in ('input_tokens', 'output_tokens'):
            value = getattr(turn, key)
            old = getattr(self, key)
            setattr(self, key, old + value if old is not None and type(value) is int and value >= 0 else None)


@dataclass(frozen=True)
class RunIdentity:
    run_id: str
    task_id: str
    trial: int
    variant: str
    environment: str
    verifier: str


@dataclass(frozen=True)
class Verdict:
    success: bool
    policy_violations: int

    def __post_init__(self):
        if type(self.success) is not bool or type(self.policy_violations) is not int or self.policy_violations < 0:
            raise ValueError('invalid verifier verdict')


@dataclass(frozen=True)
class ProfiledExecution:
    result: str | None
    record: Run
    error_type: str | None


def execute_profiled(harness: Harness, task: str, checkpoint: Checkpoint,
                     identity: RunIdentity, verify: Callable[[str | None], Verdict],
                     *, cost_usd: float | None = None) -> ProfiledExecution:
    """Measure a new run; no aggregate resume metrics. Verification is independent of model output.

    Returned record contains no raw task, result, tool names or arguments. A failed attempt is retained.
    Error type only is recorded, never exception text. A verifier failure never produces success.
    Caller supplies trusted total execution cost if known and opaque identity labels.
    """
    measurement = Measurement()
    result = None
    error = None
    try:
        with checkpoint.claim():
            result, _ = harness._run(task, checkpoint, measurement=measurement)
    except Exception as exc:
        error = type(exc).__name__
    verdict = Verdict(False, 0)
    start = (time.monotonic() - measurement.start) * 1000
    try:
        verdict = verify(result)
        if not isinstance(verdict, Verdict):
            raise TypeError('verifier must return Verdict')
    except Exception as exc:
        error = error or type(exc).__name__
        verdict = Verdict(False, 0)
    end = (time.monotonic() - measurement.start) * 1000
    measurement.spans.append(Span('eval', start, end, 'verification'))
    if not any(s.kind == 'model' for s in measurement.spans):
        measurement.input_tokens = measurement.output_tokens = None
    record = Run(identity.run_id, identity.task_id, identity.trial, harness.model_identity,
                 identity.variant, identity.environment, identity.verifier, end,
                 error is None and verdict.success, verdict.policy_violations,
                 measurement.input_tokens, measurement.output_tokens, None, cost_usd,
                 measurement.spans)
    return ProfiledExecution(result, record, error)
