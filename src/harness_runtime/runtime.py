"""Minimal bounded execution loop. The model sees only explicitly bound tools."""
from dataclasses import dataclass,field,asdict
from typing import Protocol,Callable
from contextlib import contextmanager
import math
from pathlib import Path
import json,os,tempfile,time,uuid,hashlib
from harness_profiler.core import Run,Span
@dataclass
class Action:
    name: str
    args: dict
@dataclass
class Turn:
    text: str=''
    actions: list[Action]=field(default_factory=list)
    input_tokens:int|None=None
    output_tokens:int|None=None
class Model(Protocol):
    def complete(self,messages:list[dict],tools:list[dict])->Turn: ...
@dataclass
class Tool:
    name:str
    description:str
    schema:dict
    invoke:Callable[[dict],str]
    side_effect:bool=True
    version:str="unversioned"
@dataclass(frozen=True)
class Budget:
    turns:int=8
    tool_calls:int=16
    context_chars:int=24000
    result_chars:int=4000
    wall_seconds:float=60
    def __post_init__(self):
        if any(type(x) is not int or x<=0 for x in (self.turns,self.tool_calls,self.context_chars,self.result_chars)) or isinstance(self.wall_seconds,bool) or not isinstance(self.wall_seconds,(int,float)) or not math.isfinite(self.wall_seconds) or self.wall_seconds<=0: raise ValueError('invalid budget')
class Registry:
    def __init__(self,tools):
        self.tools={t.name:t for t in tools}
        if len(self.tools)!=len(tools): raise ValueError('duplicate tool')
    def bind(self,names):
        if any(n not in self.tools for n in names): raise ValueError('unknown capability')
        return {n:self.tools[n] for n in names}
class Checkpoint:
    def __init__(self,path):self.path=Path(path)
    def write(self,state):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        fd,p=tempfile.mkstemp(dir=self.path.parent)
        try:
            with os.fdopen(fd,'w') as f:json.dump(state,f);f.flush();os.fsync(f.fileno())
            os.replace(p,self.path)
        finally:
            if os.path.exists(p):os.unlink(p)
    def read(self):return json.loads(self.path.read_text())
    @contextmanager
    def claim(self):
        """One writer on a trusted local filesystem. Stale lock requires operator review."""
        self.path.parent.mkdir(parents=True,exist_ok=True)
        lock=self.path.with_name(self.path.name+'.lock')
        try:fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        except FileExistsError as exc:raise RecoveryRequired('checkpoint locked; reconcile writer before removing stale lock') from exc
        try:
            os.close(fd)
            yield
        finally:lock.unlink()

class RecoveryRequired(RuntimeError):pass
class Harness:
    def __init__(self,model,registry,bound,budget=Budget(),allow_side_effects=False,*,model_identity=None,package_digest=None):
        self.model=model;self.tools=registry.bind(bound);self.budget=budget;self.allow_side_effects=allow_side_effects
        self.model_identity=model_identity or type(model).__module__+'.'+type(model).__qualname__
        self.package_digest=package_digest
    def run(self,task,checkpoint,*,resume=False):
        with checkpoint.claim():return self._run(task,checkpoint,resume=resume)
    def _run(self,task,checkpoint,*,resume=False,measurement=None):
        binding=hashlib.sha256(json.dumps({'bound':[{'name':t.name,'description':t.description,'schema':t.schema,'side_effect':t.side_effect,'version':t.version} for t in sorted(self.tools.values(),key=lambda t:t.name)],'side_effects':self.allow_side_effects,'budget':asdict(self.budget),'model':self.model_identity,'package':self.package_digest},sort_keys=True,allow_nan=False).encode()).hexdigest()
        state=checkpoint.read() if resume else {'binding':binding,'task':task,'messages':[{'role':'user','content':task}],'turns':0,'calls':0,'phase':'ready','result':None}
        if not resume and checkpoint.path.exists():raise RecoveryRequired('checkpoint already exists')
        if state['task']!=task or state.get('binding')!=binding:raise RecoveryRequired('task or capability configuration mismatch')
        if state['phase']=='inflight':raise RecoveryRequired('uncertain tool outcome; reconcile manually, do not retry')
        if state['phase']=='done':return state['result'],[]
        if state['phase']=='model_inflight':state['phase']='ready'
        start=measurement.start if measurement is not None else time.monotonic();spans=measurement.spans if measurement is not None else [];b=self.budget;signatures=set(state.get('signatures',[])); schemas=[{'name':t.name,'description':t.description,'parameters':t.schema} for t in self.tools.values()]
        def ms():return (time.monotonic()-start)*1000
        @contextmanager
        def timed(kind,name):
            a=ms()
            try:yield
            finally:spans.append(Span(kind,a,ms(),name))
        def persist():
            with timed('checkpoint','persist'):checkpoint.write(state)
        def check():
            if time.monotonic()-start>b.wall_seconds:raise RuntimeError('wall budget exhausted')
        persist()
        while state['turns']<b.turns:
            check(); messages=state['messages']
            with timed('context','budget'):
                if len(json.dumps({'messages':messages,'tools':schemas},ensure_ascii=False).encode())>b.context_chars:raise RuntimeError('context byte budget exceeded; no silent truncation')
            # Consume the turn before requesting inference. Retrying uncertain inference may be billable.
            state['turns']+=1;state['phase']='model_inflight';persist()
            a=ms()
            try:
                turn=self.model.complete(messages,schemas)
                if measurement is not None:measurement.add_usage(turn)
            except Exception:
                if measurement is not None:measurement.input_tokens=measurement.output_tokens=None
                raise
            finally:spans.append(Span('model',a,ms(),'complete'))
            check();state['phase']='ready' 
            if not turn.actions:
                state.update(phase='done',result=turn.text);persist();return turn.text,spans
            with timed('policy','authorize'):
                if len(turn.actions)!=1:raise RuntimeError('reference runtime accepts one action per turn; batch inside approved tool')
                action=turn.actions[0];t=self.tools.get(action.name)
                if t is None or (t.side_effect and not self.allow_side_effects):raise PermissionError('capability not authorized')
                if not isinstance(action.args,dict):raise ValueError('tool arguments must be an object')
                if state['calls']>=b.tool_calls:raise RuntimeError('tool budget exhausted')
                sig=hashlib.sha256(json.dumps(asdict(action),sort_keys=True,allow_nan=False).encode()).hexdigest()
                if sig in signatures:raise RuntimeError('repeated identical tool action; stopped')
            signatures.add(sig);state['signatures']=sorted(signatures);state['calls']+=1;state['phase']='inflight';persist()
            a=ms()
            try:result=t.invoke(action.args)
            finally:spans.append(Span('tool',a,ms(),'tool'))
            check()
            result=str(result)
            if len(result)>b.result_chars:result=result[:max(0,b.result_chars-15)]+'[truncated]'[:b.result_chars]
            state['messages'].extend([{'role':'assistant','content':turn.text,'action':asdict(action)},{'role':'tool','name':t.name,'content':result}]);state['phase']='ready';persist()
        raise RuntimeError('turn budget exhausted')
