"""Opt-in OpenAI-compatible model adapter. Use a trusted explicit endpoint; no auto-discovery."""
import json,urllib.request,urllib.parse,math
from .runtime import Turn,Action
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

class OpenAICompatible:
    def __init__(self,base_url,model,api_key=None,timeout=20):
        u=urllib.parse.urlsplit(base_url)
        if not u.hostname or (u.scheme!='https' and not (u.scheme=='http' and u.hostname in {'localhost','127.0.0.1','::1'})):raise ValueError('HTTPS or local loopback required')
        if u.username or u.password or u.query or u.fragment or not model or not math.isfinite(timeout) or timeout<=0:raise ValueError('invalid endpoint configuration')
        self.url=base_url.rstrip('/')+'/chat/completions';self.model=model;self.key=api_key;self.timeout=timeout;self.opener=urllib.request.build_opener(_NoRedirect())
    def complete(self,messages,tools):
        out=[];idx=0;pending=None
        for m in messages:
            if m['role']=='assistant' and 'action' in m:
                idx+=1;pending=f'call_{idx}';a=m['action'];out.append({'role':'assistant','content':m['content'] or None,'tool_calls':[{'id':pending,'type':'function','function':{'name':a['name'],'arguments':json.dumps(a['args'])}}]})
            elif m['role']=='tool':out.append({'role':'tool','tool_call_id':pending,'content':m['content']});pending=None
            else:out.append(m)
        body={'model':self.model,'messages':out}
        if tools:body.update(tools=[{'type':'function','function':t} for t in tools],parallel_tool_calls=False)
        headers={'Content-Type':'application/json'}
        if self.key:headers['Authorization']='Bearer '+self.key
        req=urllib.request.Request(self.url,data=json.dumps(body).encode(),headers=headers)
        with self.opener.open(req,timeout=self.timeout) as resp:raw=resp.read(4_000_001)
        if len(raw)>4_000_000:raise ValueError('oversized model response')
        result=json.loads(raw)
        msg=result['choices'][0]['message'];usage=result.get('usage') or {}
        return Turn(msg.get('content') or '',[Action(t['function']['name'],json.loads(t['function']['arguments'])) for t in msg.get('tool_calls') or []],usage.get('prompt_tokens'),usage.get('completion_tokens'))
