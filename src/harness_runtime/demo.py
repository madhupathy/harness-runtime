"""Offline scripted demonstration, not a live model benchmark."""
import tempfile
from pathlib import Path
from .runtime import *
class ScriptedModel:
    def complete(self,messages,tools):
        return Turn('done') if any(m['role']=='tool' for m in messages) else Turn(actions=[Action('lookup',{'key':'demo'})])
def main():
    with tempfile.TemporaryDirectory() as d:
        h=Harness(ScriptedModel(),Registry([Tool('lookup','Synthetic lookup',{'type':'object'},lambda a:'fixture',False)]),['lookup']); result,spans=h.run('demo',Checkpoint(Path(d)/'checkpoint.json'));print(result,spans)
