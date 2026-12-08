"""Minimal bounded execution loop. The model sees only explicitly bound tools."""
from dataclasses import dataclass,field,asdict
from typing import Protocol,Callable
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
@dataclass(frozen=True)
class Budget:
    turns:int=8
    tool_calls:int=16
    context_chars:int=24000
    result_chars:int=4000
    wall_seconds:float=60
    def __post_init__(self):
        if min(self.turns,self.tool_calls,self.context_chars,self.result_chars,self.wall_seconds)<=0: raise ValueError('invalid budget')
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
class RecoveryRequired(RuntimeError):pass
class Harness:
    def __init__(self,model,registry,bound,budget=Budget(),allow_side_effects=False):
        self.model=model;self.tools=registry.bind(bound);self.budget=budget;self.allow_side_effects=allow_side_effects
    def run(self,task,checkpoint,*,resume=False):
        binding=hashlib.sha256(json.dumps({'bound':sorted(self.tools),'side_effects':self.allow_side_effects,'budget':asdict(self.budget)},sort_keys=True).encode()).hexdigest()
        state=checkpoint.read() if resume else {'binding':binding,'task':task,'messages':[{'role':'user','content':task}],'turns':0,'calls':0,'phase':'ready','result':None}
        if not resume and checkpoint.path.exists():raise RecoveryRequired('checkpoint already exists')
        if state['task']!=task or state.get('binding')!=binding:raise RecoveryRequired('task or capability configuration mismatch')
        if state['phase']=='inflight':raise RecoveryRequired('uncertain tool outcome; reconcile manually, do not retry')
        if state['phase']=='done':return state['result'],[]
        start=time.monotonic();spans=[];b=self.budget;checkpoint.write(state); signatures=set(state.get('signatures',[])); schemas=[{'name':t.name,'description':t.description,'parameters':t.schema} for t in self.tools.values()]
        def ms():return (time.monotonic()-start)*1000
        def check():
            if time.monotonic()-start>b.wall_seconds:raise RuntimeError('wall budget exhausted')
        while state['turns']<b.turns:
            check(); messages=state['messages']
            if len(json.dumps(messages))>b.context_chars:raise RuntimeError('context budget exceeded; no silent truncation')
            a=ms();turn=self.model.complete(messages,schemas);spans.append(Span('model',a,ms(),'complete'));check();state['turns']+=1
            if not turn.actions:
                state.update(phase='done',result=turn.text);checkpoint.write(state);return turn.text,spans
            if len(turn.actions)!=1:raise RuntimeError('reference runtime accepts one action per turn; batch inside approved tool')
            action=turn.actions[0];t=self.tools.get(action.name)
            if t is None or (t.side_effect and not self.allow_side_effects):raise PermissionError('capability not authorized')
            if state['calls']>=b.tool_calls:raise RuntimeError('tool budget exhausted')
            sig=hashlib.sha256(json.dumps(asdict(action),sort_keys=True).encode()).hexdigest()
            if sig in signatures:raise RuntimeError('repeated identical tool action; stopped')
            signatures.add(sig);state['signatures']=sorted(signatures);state['calls']+=1;state['phase']='inflight';checkpoint.write(state)
            a=ms();result=t.invoke(action.args);spans.append(Span('tool',a,ms(),t.name));check()
            state['messages'].extend([{'role':'assistant','content':turn.text,'action':asdict(action)},{'role':'tool','name':t.name,'content':str(result)[:b.result_chars]}]);state['phase']='ready';checkpoint.write(state)
        raise RuntimeError('turn budget exhausted')
