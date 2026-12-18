"""Opt-in Windows integration. Never changes UserChoice or requires admin."""
import os,sys,subprocess,threading,queue
from pathlib import Path
import library as lib

def launcher():
    if getattr(sys,'frozen',False):
        return Path(sys.executable).resolve()
    here=Path(__file__).resolve().parent
    if here.name.casefold()=='files' and Path(sys.executable).parent.name.casefold()=='runtime':
        app=here.parent/'MaMu.exe'
        if not app.is_file():
            raise FileNotFoundError('MaMu.exe bulunamadı. ZIP dosyasının tamamını ayıkla.')
        return app
    return None

def command():
    app=launcher()
    if app:return f'"{app}"'
    exe=Path(sys.executable); w=exe.with_name('pythonw.exe')
    return f'"{w if w.exists() else exe}" "{Path(__file__).resolve().parent / "violet.py"}"'

def register():
    if os.name!='nt':raise RuntimeError('Windows only')
    import winreg as r
    base=r'Software\MaMuPublic\Capabilities'
    classes=r'Software\Classes\MaMuPublic.Audio'
    def put(path,name,value):
        with r.CreateKey(r.HKEY_CURRENT_USER,path) as k:
            r.SetValueEx(k,name,0,r.REG_SZ,value)
    app=launcher()
    action=command()+' "%1"'
    icon='"'+str(Path(__file__).resolve().parent/'assets'/'mamu.ico')+'",0'
    title='MaMu Public Player'
    put(classes,'','MaMu Audio')
    put(classes,'FriendlyTypeName','MaMu Audio')
    def associate(key):
        put(key,'FriendlyAppName',title)
        put(key+r'\DefaultIcon','',icon)
        put(key+r'\shell','','open')
        put(key+r'\shell\open\command','',action)
    associate(classes)
    if app:
        application='Software\\Classes\\Applications\\'+app.name
        associate(application)
        for ext in sorted(lib.EXTS):
            put(application+r'\SupportedTypes',ext,'')
        paths='Software\\Microsoft\\Windows\\CurrentVersion\\App Paths\\'+app.name
        put(paths,'',str(app))
    for key in (base,classes+r'\Application'):
        put(key,'ApplicationIcon',icon)
        put(key,'ApplicationName',title)
        put(key,'ApplicationDescription','MaMu local music player')
    for ext in sorted(lib.EXTS):
        put(base+r'\FileAssociations',ext,'MaMuPublic.Audio')
        with r.CreateKey(r.HKEY_CURRENT_USER,'Software\\Classes\\'+ext+r'\OpenWithProgids') as k:
            r.SetValueEx(k,'MaMuPublic.Audio',0,r.REG_NONE,b'')
    put(r'Software\RegisteredApplications',title,base)
    if app:
        for path,name,expected in [(r'Software\RegisteredApplications',title,base),
                (base+r'\FileAssociations','.mp3','MaMuPublic.Audio'),
                (classes+r'\shell\open\command','',action),
                (application+r'\shell\open\command','',action)]:
            with r.OpenKey(r.HKEY_CURRENT_USER,path) as k:
                if r.QueryValueEx(k,name)[0]!=expected:
                    raise OSError('Windows kaydı doğrulanamadı: '+path)
    import ctypes
    ctypes.windll.shell32.SHChangeNotify(0x08000000,0,None,None)

def settings():
    register()
    try:os.startfile('ms-settings:defaultapps?registeredAppUser=MaMu%20Public%20Player')
    except OSError:os.startfile('ms-settings:defaultapps')

class HotkeyApi:
    """Use the registering thread's queue. Never replace Tk's window procedure."""
    def __init__(self):
        import ctypes as c
        from ctypes import wintypes as w
        self.user=u=c.WinDLL('user32',use_last_error=True)
        class Message(c.Structure):
            _fields_=[('hwnd',w.HWND),('message',w.UINT),('wParam',w.WPARAM),
                      ('lParam',w.LPARAM),('time',w.DWORD),('pt',w.POINT),('private',w.DWORD)]
        self.msg=Message()
        for fn,args in [(u.RegisterHotKey,[w.HWND,c.c_int,w.UINT,w.UINT]),
                        (u.UnregisterHotKey,[w.HWND,c.c_int]),
                        (u.GetMessageW,[c.POINTER(Message),w.HWND,w.UINT,w.UINT]),
                        (u.PeekMessageW,[c.POINTER(Message),w.HWND,w.UINT,w.UINT,w.UINT]),
                        (u.PostThreadMessageW,[w.DWORD,w.UINT,w.WPARAM,w.LPARAM])]:
            fn.argtypes=args
            fn.restype=w.BOOL
    def prepare(self):
        self.user.PeekMessageW(self.msg,None,0,0,0)
    def register(self,key,mods,vk):
        return self.user.RegisterHotKey(None,4700+key,mods|0x4000,vk)
    def read(self):
        import ctypes
        result=self.user.GetMessageW(self.msg,None,0,0)
        if result<0:raise ctypes.WinError(ctypes.get_last_error())
        if not result:return None
        return self.msg.wParam-4700 if self.msg.message==0x312 else -1
    def wake(self,tid):
        self.user.PostThreadMessageW(tid,0x12,0,0)
    def release(self,key):
        self.user.UnregisterHotKey(None,4700+key)

class MediaKeys:
    KEYS={1:0xB3,2:0xB2,3:0xB0,4:0xB1,5:0xAD,6:0xAE,7:0xAF,8:0xB5}
    def __init__(self,root,action):
        self.root=root
        self.action=action
        self.thread=self.timer=None
        self.ids=[]
        self.error=''
    def enable(self,keys=None):
        if os.name!='nt':return 0
        self.close()
        self.api=HotkeyApi()
        self.ready=threading.Event()
        self.stop=threading.Event()
        self.events=queue.Queue(maxsize=64)
        self.error=''
        self.thread=threading.Thread(target=self._listen,args=(dict(self.KEYS if keys is None else keys),),
                                     name='MaMu hotkeys',daemon=True)
        self.thread.start()
        if not self.ready.wait(2):
            self.close()
            raise TimeoutError('Kısayollar başlatılamadı.')
        if self.error:
            self.close()
            raise RuntimeError(self.error)
        if self.ids:self.timer=self.root.after(60,self._dispatch)
        return len(self.ids)
    def _listen(self,keys):
        try:
            self.api.prepare()
            for key,combo in keys.items():
                mods,vk=combo if isinstance(combo,tuple) else (0,combo)
                if self.api.register(key,mods,vk):self.ids.append(key)
            self.ready.set()
            while self.ids and not self.stop.is_set():
                key=self.api.read()
                if key is None:break
                if key in self.ids:
                    try:self.events.put_nowait(key)
                    except queue.Full:pass
        except Exception as exc:self.error=str(exc) or 'Kısayol hatası'
        finally:
            for key in self.ids:self.api.release(key)
            self.ready.set()
    def _dispatch(self):
        self.timer=None
        events=self.events
        while events is self.events and not self.stop.is_set():
            try:key=events.get_nowait()
            except queue.Empty:break
            try:self.action(key)
            except Exception as exc:self.error=str(exc)
        if events is self.events and not self.stop.is_set() and self.thread.is_alive():
            self.timer=self.root.after(60,self._dispatch)
    def close(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer=None
        if self.thread:
            self.stop.set()
            if self.thread.is_alive():
                self.api.wake(self.thread.native_id)
                self.thread.join(1)
                if self.thread.is_alive():raise RuntimeError('Kısayollar kapatılamadı.')
            self.thread=None
        self.ids=[]

def configured_shortcuts(data):
    values={str(k):v for k,v in data.get('shortcuts',DEFAULT_SHORTCUTS).items()}
    if values.get('5','').upper().replace(' ','') in ('ALT+SHIFT+F4','SHIFT+ALT+F4','ALT+F4'):
        used={v.upper().replace(' ','') for v in values.values()}
        values['5']=next(x for x in ['Alt+M','Ctrl+Alt+M','Ctrl+Shift+M']+
                         ['Ctrl+Alt+'+c for c in 'ABCDEFGHIJKL'] if x.upper() not in used)
    return values

FUNCTION_ACTIONS=(8,6,7,5,4,3,1,2)

def function_keys():
    return {200+action:112+i for i,action in enumerate(FUNCTION_ACTIONS)}

DEFAULT_SHORTCUTS={8:'Alt+F1',6:'Alt+F2',7:'Alt+F3',5:'Alt+M',4:'Alt+F5',3:'Alt+F6',1:'Alt+F7',2:'Alt+F8'}
def parse_shortcuts(values):
    result={}
    for action, raw in values.items():
        parts=raw.upper().replace(' ','').split('+'); key=parts.pop(); mods=0
        for part in parts:
            flag={'ALT':1,'CTRL':2,'SHIFT':4,'WIN':8}.get(part)
            if not flag or mods&flag:raise ValueError('Invalid modifier: '+raw)
            mods|=flag
        if not mods:raise ValueError('A modifier is required: '+raw)
        if key.startswith('F') and key[1:].isdigit() and 1<=int(key[1:])<=24:vk=111+int(key[1:])
        elif len(key)==1 and key in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789':vk=ord(key)
        else:raise ValueError('Invalid key: '+raw)
        if mods&1 and vk==115:raise ValueError('Alt+F4 is reserved')
        if (mods,vk) in result.values():raise ValueError('Duplicate shortcut: '+raw)
        result[int(action)]=(mods,vk)
    return result
