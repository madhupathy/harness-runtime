"""Docker prototype: no host mounts, no network, unprivileged container. Not a hardened multi-tenant sandbox."""
import subprocess,shutil,re
class DockerSandbox:
    def __init__(self,image):
        if not re.fullmatch(r'[a-zA-Z0-9._/:-]+@sha256:[a-f0-9]{64}',image):raise ValueError('require immutable image digest')
        if not shutil.which('docker'):raise RuntimeError('Docker unavailable; refusing host execution')
        self.image=image;self.container=None
    def __enter__(self):
        self.container=subprocess.check_output(['docker','run','--pull=never','-d','--network=none','--read-only','--tmpfs','/work:rw,nosuid,nodev,size=64m','--tmpfs','/tmp:rw,nosuid,nodev,size=16m','--workdir','/work','--user','65534:65534','--cap-drop=ALL','--security-opt=no-new-privileges','--pids-limit=64','--memory=256m','--cpus=1',self.image,'sleep','600'],timeout=20,text=True).strip();return self
    def bash(self,args):
        if not self.container:raise RuntimeError('sandbox inactive')
        if set(args)!={'command'} or not isinstance(args['command'],str) or len(args['command'])>8000:raise ValueError('invalid command')
        # Output is limited inside the container. On timeout destroy the entire sandbox.
        try:
            p=subprocess.run(['docker','exec',self.container,'bash','-c','timeout 10s bash -c "$1" 2>&1 | head -c 8192; exit ${PIPESTATUS[0]}','bash',args['command']],capture_output=True,timeout=15)
            return f'exit={p.returncode} '+p.stdout.decode(errors='replace')[:8192]
        except subprocess.TimeoutExpired:
            self.close();raise RuntimeError('sandbox timed out; destroyed')
    def close(self):
        if self.container:
            subprocess.run(['docker','rm','-f',self.container],capture_output=True,timeout=20,check=True);self.container=None
    def __exit__(self,*exc):self.close()
