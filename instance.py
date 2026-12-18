"""Per-Windows-user lock and file-open handoff. No network listener."""
import os, json, uuid
from pathlib import Path
class Instance:
    def __init__(self,folder):self.folder=Path(folder);self.handle=None;self.inbox=self.folder/'OpenRequests'
    def acquire(self,args):
        if os.name!='nt':return True
        import msvcrt
        self.folder.mkdir(parents=True,exist_ok=True);self.handle=open(self.folder/'instance.lock','a+b');self.handle.seek(0);self.handle.seek(0,2);size=self.handle.tell();self.handle.write(b'0') if not size else None;self.handle.flush();self.handle.seek(0)
        try:msvcrt.locking(self.handle.fileno(),msvcrt.LK_NBLCK,1);return True
        except OSError:
            self.handle.close();self.handle=None;self.inbox.mkdir(exist_ok=True);p=self.inbox/(uuid.uuid4().hex+'.json');tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(args),encoding='utf8');os.replace(tmp,p);return False
    def requests(self):
        out=[]
        for p in self.inbox.glob('*.json'):
            try:
                a=json.loads(p.read_text(encoding='utf8'))
                if isinstance(a,list) and all(isinstance(x,str) for x in a):out.append(a)
            except (OSError,ValueError):pass
            finally:p.unlink(missing_ok=True)
        return out
    def close(self):
        if self.handle:self.handle.close();self.handle=None
