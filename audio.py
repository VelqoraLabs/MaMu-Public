"""Windows built-in MCI audio backend, no codec bundle or background service."""
import ctypes, os
class MCI:
    def __init__(self):
        self.opened=False; self.length=0; self.volume=80
        if os.name!='nt': raise RuntimeError('Ses motoru Windows gerektirir.')
        self.dll=ctypes.WinDLL('winmm'); self.dll.mciSendStringW.argtypes=[ctypes.c_wchar_p,ctypes.c_wchar_p,ctypes.c_uint,ctypes.c_void_p]; self.dll.mciSendStringW.restype=ctypes.c_uint
        self.dll.mciGetErrorStringW.argtypes=[ctypes.c_uint,ctypes.c_wchar_p,ctypes.c_uint]; self.dll.mciGetErrorStringW.restype=ctypes.c_int
    def cmd(self,s,ignore=False):
        b=ctypes.create_unicode_buffer(512); e=self.dll.mciSendStringW(s,b,len(b),None)
        if e and not ignore:
            err=ctypes.create_unicode_buffer(512); self.dll.mciGetErrorStringW(e,err,len(err)); raise RuntimeError(err.value or f'MCI {e}')
        return b.value
    def close(self):
        if self.opened: self.cmd('close violet',True)
        self.opened=False; self.length=0
    def load(self,path):
        self.close()
        try: self.cmd(f'open "{path}" alias violet')
        except RuntimeError: self.cmd(f'open "{path}" type mpegvideo alias violet')
        self.opened=True
        try:
            self.cmd('set violet time format milliseconds'); self.length=int(self.cmd('status violet length'))/1000; self.set_volume(self.volume)
        except Exception: self.close(); raise
    def play(self,pos=None):
        if self.opened: self.cmd('play violet'+(f' from {int(pos*1000)}' if pos is not None else ''))
    def pause(self):
        if self.opened: self.cmd('pause violet')
    def stop(self):
        if self.opened: self.cmd('stop violet',True); self.cmd('seek violet to start',True)
    def position(self): return int(self.cmd('status violet position'))/1000 if self.opened else 0
    def mode(self): return self.cmd('status violet mode') if self.opened else 'closed'
    def seek(self,pos,playing):
        if self.opened:
            pos=min(max(0,pos),max(0,self.length-.05)); self.cmd(f'seek violet to {int(pos*1000)}')
            if playing: self.play()
    def set_volume(self,v):
        self.volume=float(v)
        if self.opened: self.cmd(f'setaudio violet volume to {round(self.volume*10)}',True)

# Fallback: decode to a temporary PCM WAV, then use small native waveform buffers.
import shutil, subprocess, tempfile, threading, wave
from pathlib import Path
from ctypes import c_uint32 as DWORD, c_uint16 as WORD, c_void_p as PTR, c_size_t as ULONG_PTR
class Format(ctypes.Structure):
    _fields_=[('tag',WORD),('channels',WORD),('rate',DWORD),('bytessec',DWORD),('align',WORD),('bits',WORD),('extra',WORD)]
class Header(ctypes.Structure):
    _fields_=[('data',PTR),('length',DWORD),('recorded',DWORD),('user',ULONG_PTR),('flags',DWORD),('loops',DWORD),('next',PTR),('reserved',ULONG_PTR)]
class MMTime(ctypes.Structure):
    _fields_=[('kind',DWORD),('value',DWORD),('reserved',DWORD)]

def ffmpeg_path():
    found=shutil.which('ffmpeg')
    if found:return found
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError,RuntimeError,OSError):return None

class PCM:
    def __init__(self):
        self.dll=ctypes.WinDLL('winmm'); self.handle=PTR(); self.lock=threading.RLock(); self.buffers=[]; self.tmp=None; self.reader=None; self.thread=None; self.opened=False; self.length=0; self.volume=80; self.state='closed'; self.offset=0; self.completed=0; self.eof=False; self.error=None
        for n,args in {'waveOutOpen':[ctypes.POINTER(PTR),DWORD,ctypes.POINTER(Format),ULONG_PTR,ULONG_PTR,DWORD], 'waveOutPrepareHeader':[PTR,ctypes.POINTER(Header),DWORD], 'waveOutUnprepareHeader':[PTR,ctypes.POINTER(Header),DWORD], 'waveOutWrite':[PTR,ctypes.POINTER(Header),DWORD], 'waveOutReset':[PTR], 'waveOutClose':[PTR], 'waveOutPause':[PTR], 'waveOutRestart':[PTR], 'waveOutSetVolume':[PTR,DWORD], 'waveOutGetPosition':[PTR,ctypes.POINTER(MMTime),DWORD]}.items():
            fn=getattr(self.dll,n);fn.argtypes=args;fn.restype=DWORD
    def call(self,n,*args):
        code=getattr(self.dll,n)(*args)
        if code:raise RuntimeError(f'{n}: Windows audio error {code}')
    def load(self,path):
        self.close(); ff=ffmpeg_path()
        if not ff:raise RuntimeError('FFmpeg not found. Install FFmpeg separately and add it to PATH.')
        self.tmp=tempfile.TemporaryDirectory(prefix='MaMuPCM_');p=Path(self.tmp.name)/'audio.wav'
        try:
            result=subprocess.run([ff,'-nostdin','-v','error','-y','-i',str(path),'-vn','-ac','2','-ar','44100','-c:a','pcm_s16le',str(p)],capture_output=True,timeout=90,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            if result.returncode:raise RuntimeError('FFmpeg: '+result.stderr.decode(errors='replace')[-400:])
            self.reader=wave.open(str(p),'rb'); self.frames=self.reader.getnframes();self.length=self.frames/44100
            f=Format(1,2,44100,176400,4,16,0);self.call('waveOutOpen',ctypes.byref(self.handle),0xffffffff,ctypes.byref(f),0,0,0)
            self.opened=True;self.state='stopped';self.error=None;self.offset=0;self.completed=0;self.eof=False;self.set_volume(self.volume)
        except Exception:self.close();raise
    def _reset(self,frame=0):
        if self.handle:self.call('waveOutReset',self.handle)
        for h,b in self.buffers:self.call('waveOutUnprepareHeader',self.handle,ctypes.byref(h),ctypes.sizeof(h))
        self.buffers.clear();self.offset=frame;self.completed=0;self.eof=False
        if self.reader:self.reader.setpos(frame)
    def _pump(self):
        while True:
            with self.lock:
                if not self.opened:return
                if self.state=='playing':
                    try:
                        for h,b in list(self.buffers):
                            if h.flags&1:
                                self.call('waveOutUnprepareHeader',self.handle,ctypes.byref(h),ctypes.sizeof(h));self.completed+=h.length//4;self.buffers.remove((h,b))
                        while len(self.buffers)<4 and not self.eof:
                            chunk=self.reader.readframes(4410)
                            if not chunk:self.eof=True;break
                            b=ctypes.create_string_buffer(chunk);h=Header();h.data=ctypes.cast(b,PTR);h.length=len(chunk)
                            self.call('waveOutPrepareHeader',self.handle,ctypes.byref(h),ctypes.sizeof(h));self.buffers.append((h,b));self.call('waveOutWrite',self.handle,ctypes.byref(h),ctypes.sizeof(h))
                        if self.eof and not self.buffers:self.state='stopped';return
                    except Exception as e:self.error=str(e);self.state='stopped';return
                elif self.state=='stopped':return
            threading.Event().wait(.035 if self.state=='playing' else .15)
    def play(self,pos=None):
        with self.lock:
            if not self.opened:return
            if pos is not None:self._reset(min(self.frames,max(0,int(pos*44100))))
            elif self.eof and not self.buffers:self._reset(0)
            if self.state=='paused':self.call('waveOutRestart',self.handle)
            self.state='playing';self.error=None
            if not self.thread or not self.thread.is_alive():self.thread=threading.Thread(target=self._pump,daemon=True);self.thread.start()
    def pause(self):
        with self.lock:
            if self.opened and self.state=='playing':self.call('waveOutPause',self.handle);self.state='paused'
    def stop(self):
        with self.lock:
            if self.opened:self._reset();self.state='stopped'
    def seek(self,pos,playing):
        with self.lock:
            self._reset(min(self.frames,max(0,int(pos*44100))));self.state='stopped'
            if playing:self.play()
    def position(self):
        with self.lock:
            if self.error:raise RuntimeError(self.error)
            if not self.opened:return 0
            t=MMTime(4,0,0)
            if self.dll.waveOutGetPosition(self.handle,ctypes.byref(t),ctypes.sizeof(t))==0:
                frames=t.value//4 if t.kind==4 else t.value if t.kind==2 else int(t.value*44.1) if t.kind==1 else self.completed
            else:frames=self.completed
            return min(self.length,(self.offset+max(self.completed,frames))/44100)
    def mode(self):return self.state
    def set_volume(self,v):
        self.volume=float(v)
        if self.handle:
            value=int(max(0,min(100,v))*65535/100);self.dll.waveOutSetVolume(self.handle,value|(value<<16))
    def close(self):
        with self.lock:
            self.opened=False;self.state='closed'
            if self.handle:
                self._reset();self.call('waveOutClose',self.handle);self.handle=PTR()
            if self.reader:self.reader.close();self.reader=None
            if self.tmp:self.tmp.cleanup();self.tmp=None
        if self.thread and self.thread!=threading.current_thread():self.thread.join(.5)
        self.thread=None;self.length=0

class Audio:
    def __init__(self):self.backend=MCI();self.volume=80;self.path=None
    def __getattr__(self,n):return getattr(self.backend,n)
    def load(self,path):
        self.backend.close();self.path=path;self.backend=MCI()
        try:self.backend.load(path);self.backend.set_volume(self.volume)
        except Exception as first:
            self.backend.close()
            try:self.backend=PCM();self.backend.load(path);self.backend.set_volume(self.volume)
            except Exception as second:raise RuntimeError(f'MCI: {first}\nPCM: {second}') from second
    def play(self,pos=None):
        try:self.backend.play(pos)
        except Exception as first:
            if not isinstance(self.backend,MCI) or not self.path:raise
            self.backend.close()
            try:self.backend=PCM();self.backend.load(self.path);self.backend.set_volume(self.volume);self.backend.play(pos)
            except Exception as second:raise RuntimeError(f'MCI: {first}\nPCM: {second}') from second
    def set_volume(self,v):self.volume=v;self.backend.set_volume(v)
