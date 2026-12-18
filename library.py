"""Local library and playlist tools. No network calls on import or playback."""
import csv, hashlib, io, json, os, re, unicodedata, zipfile
from pathlib import Path
from collections import defaultdict
try:
    from mutagen import File as audio_file
except ImportError:
    audio_file=None
EXTS={'.mp3','.wav','.wma','.m4a','.aac','.flac','.ogg','.opus','.aif','.aiff'}
def norm(s):
    return ''.join(c for c in unicodedata.normalize('NFKD',str(s).casefold().replace('ı','i')) if c.isalnum())
def token(s): return hashlib.sha256(s.encode('utf-8')).hexdigest()[:20]
def safe(s):
    s=re.sub(r'[<>:"/\\|?*\x00-\x1f]','_',str(s)).strip(' .')[:100].rstrip(' .') or 'Playlist'
    if s.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*[f'COM{i}' for i in range(1,10)],*[f'LPT{i}' for i in range(1,10)]}: s='_'+s
    return s
def fmt(s):
    s=max(0,int(s or 0)); return f'{s//60}:{s%60:02d}'
def path_id(p): return 'file:'+token(os.path.normcase(str(Path(p).resolve())))
def track(p):
    p=Path(p).resolve(); stem=re.sub(r'__[0-9a-f]{20}$','',p.stem); stem=re.sub(r'^\d{4} - ','',stem)
    a,sep,t=stem.partition(' - '); d=dict(title=t if sep else stem,artist=a if sep else '',album='',sec=0,path=str(p),isrc='')
    if audio_file:
        try:
            x=audio_file(p,easy=True)
            if x:
                for k in ('title','artist','album','isrc'):
                    if x.get(k): d[k]='; '.join(x[k])
                d['sec']=float(getattr(x.info,'length',0) or 0)
        except Exception: pass
    return d
def scan(folder, cache=None, stop=lambda:False):
    folder=Path(folder); master=folder/'_Tekil_Muzikler'
    if master.is_dir(): folder=master
    out={}; seen=set()
    def excluded(p):
        return p.name.startswith(('.', '_spot')) or p.is_symlink() or getattr(p,'is_junction',lambda:False)() or bool(re.fullmatch(r'ipod_[a-z0-9_]{6,}',p.name,re.I))
    for base,dirs,files in os.walk(folder,followlinks=False):
        if stop():break
        base=Path(base)
        dirs[:]=[d for d in dirs if not excluded(base/d)]
        if '_Tekil_Muzikler' in dirs:dirs[:]=['_Tekil_Muzikler']
        for name in files:
            if stop():break
            p=base/name
            if p.suffix.lower() not in EXTS or excluded(p):continue
            try:
                st=p.stat(); inode=(st.st_dev,st.st_ino) if st.st_ino else None
                if not st.st_size or (inode and inode in seen):continue
                if inode:seen.add(inode)
                ident=path_id(p)
                if cache is None:out[ident]=track(p)
                else:
                    sig=(st.st_size,st.st_mtime_ns); key=str(p.resolve()); old=cache.get(key)
                    if old and old[0]==sig:out[ident]=old[1]
                    else:
                        out[ident]=track(p);cache[key]=(sig,out[ident])
            except OSError:pass
    return out
def read_rows(raw):
    text=raw.decode('utf-8-sig'); header=text.splitlines()[0] if text.splitlines() else ''; delimiter=max((',', ';', '\t'),key=lambda d:header.count(d)); reader=csv.DictReader(io.StringIO(text),delimiter=delimiter); out=[]
    for row in reader:
        r={str(k).strip().casefold():v or '' for k,v in row.items() if k is not None}
        def get(*ks): return next((r[k.casefold()] for k in ks if r.get(k.casefold())), '')
        t=get('Parça Adı','Track Name','title','track_name'); a=get('Sanatçı Adı','Sanatçı Adları','Artist Name(s)','Artist Name','artist','artist_name')
        if not t: continue
        ident=get('Parça URI','Track URI','id','track_uri') or 'meta:'+token(t+'\0'+a)
        try: sec=float(get('Parça Süresi (ms)','Duration (ms)','duration_ms'))/1000 if get('Parça Süresi (ms)','Duration (ms)','duration_ms') else float(get('sec') or 0)
        except ValueError: sec=0
        out.append((ident,dict(title=t,artist=a,album=get('Albüm Adı','Album Name','album'),sec=sec,path=get('dosya','path'),isrc=get('ISRC'))))
    return out
def import_zip(p):
    out=[]
    with zipfile.ZipFile(p) as z:
        for i in z.infolist():
            if not i.filename.lower().endswith('.csv') or i.file_size>25_000_000: continue
            name=i.filename
            if not i.flag_bits&2048:
                try: name=name.encode('cp437').decode('utf-8')
                except UnicodeError: pass
            name=unicodedata.normalize('NFC',Path(name).stem)
            if name.casefold()=='saved_albums': continue
            rows=read_rows(z.read(i))
            if rows: out.append(('Beğenilenler' if name=='liked' else name.replace('_',' '),rows))
    return out
def m3u(p):
    p=Path(p); out=[]
    for line in p.read_text(encoding='utf-8-sig',errors='replace').splitlines():
        line=line.strip()
        if not line or line.startswith('#') or '://' in line: continue
        f=Path(line); f=f if f.is_absolute() else p.parent/f
        if f.is_file() and f.suffix.lower() in EXTS: out.append((path_id(f),track(f)))
    return out
def archive_lists(folder):
    folder=Path(folder); out=[]
    for p in sorted(folder.glob('*/00_Liste.csv')):
        rows=read_rows(p.read_bytes()); out.append((p.parent.name,rows))
    if not out:
        for p in sorted((folder/'_iTunes_Listeleri').glob('*.m3u*')): out.append((p.stem,m3u(p)))
    return out
def recording_id(ident):
    value=(ident or '').strip()
    match=re.fullmatch(r'https://open\.spotify\.com/(?:intl-[a-zA-Z-]+/)?track/([A-Za-z0-9]{22})/?(?:[?#].*)?',value)
    return 'spotify:track:'+match.group(1) if match else value

def code(t):
    return re.sub(r'[-\s]','',str(t.get('isrc') or '')).upper()

def exact_text(value):
    return ' '.join(unicodedata.normalize('NFC',value or '').casefold().split())

def title_key(t):
    return (exact_text(t.get('artist')),exact_text(t.get('title')))

def same_recording(a,b):
    ai,bi=code(a),code(b)
    if ai and bi:return ai==bi
    k=title_key(a)
    if not all(k) or k!=title_key(b):return False
    x,y=a.get('sec'),b.get('sec')
    if not x or not y or x<=0 or y<=0 or abs(x-y)>0.5:return False
    al,bl=exact_text(a.get('album')),exact_text(b.get('album'))
    return not al or not bl or al==bl

def identical(i,t,j,u):
    left,right=recording_id(i),recording_id(j)
    if left and left==right:return True
    if code(t) and code(u):return code(t)==code(u)
    if left.startswith(('spotify:track:','youtube:')) and right.startswith(('spotify:track:','youtube:')):
        if left.split(':')[0]==right.split(':')[0]:return False
    return same_recording(t,u)

def match_all(tracks):
    # One index per scan. A missing entry can only reuse one unambiguous file.
    by_id=defaultdict(set);by_token=defaultdict(set);by_code=defaultdict(set)
    by_title=defaultdict(set);sources=defaultdict(list);available=set();checked={}
    for i,t in tracks.items():
        path=t.get('path')
        if not path:continue
        if path not in checked:checked[path]=Path(path).is_file()
        if not checked[path]:continue
        available.add(i);sources[path].append((i,t))
        by_id[recording_id(i)].add(path)
        suffix=Path(path).stem.split('__')[-1]
        if re.fullmatch('[0-9a-f]{20}',suffix):by_token[suffix].add(path)
        if code(t):by_code[code(t)].add(path)
        if all(title_key(t)):by_title[title_key(t)].add(path)
    count=0
    for i,t in tracks.items():
        if i in available:continue
        rid=recording_id(i)
        candidates=by_id.get(rid) or by_token.get(token(i)) or by_token.get(token(rid)) or by_code.get(code(t))
        if not candidates:
            candidates=set()
            for path in by_title.get(title_key(t),()):
                rows=sources[path]
                if code(t) and any(code(u) and code(u)!=code(t) for j,u in rows):continue
                if any(recording_id(j).startswith(('spotify:track:','youtube:')) and not identical(i,t,j,u) for j,u in rows):continue
                if any(identical(i,t,j,u) for j,u in rows):candidates.add(path)
        if len(candidates)==1:
            t['path']=next(iter(candidates));count+=1
    return count

def bind_download(tracks,job):
    path=Path(job['target'])
    if not path.is_file():return False
    ident=job.get('ident')
    meta=job.get('metadata',{})
    if ident and ident not in tracks and meta.get('title'):
        tracks[ident]={'artist':'','album':'','sec':0,'isrc':'',**meta,'path':str(path)}
    for key in [ident]+list(job.get('aliases',[])):
        if key in tracks:
            t=tracks[key]
            if not t.get('path') or not Path(t['path']).is_file():t['path']=str(path)
    tracks[path_id(path)]=track(path)
    return True

def merge_lists(tracks,lists,incoming):
    for name,rows in incoming:
        ids=[]
        for ident,t in rows:
            old=tracks.get(ident,{})
            if old.get('path') and Path(old['path']).is_file(): t=dict(t,path=old['path'])
            tracks[ident]={**old,**{k:v for k,v in t.items() if v or k not in old}}; ids.append(ident)
        lists[name]=ids
    return match_all(tracks)
def export_m3u(p, ids, tracks):
    lines=['#EXTM3U']; n=0
    for ident in ids:
        t=tracks[ident]; f=t.get('path')
        if f and Path(f).is_file():
            name=(t['artist']+' - '+t['title']).replace('\r',' ').replace('\n',' ')
            lines.extend([f"#EXTINF:{int(t.get('sec',0))},{name}",f]); n+=1
    Path(p).write_text('\n'.join(lines)+'\n',encoding='utf-8-sig'); return n
def save(p,data):
    p=Path(p); p.parent.mkdir(parents=True,exist_ok=True); tmp=p.with_suffix('.tmp'); tmp.write_text(json.dumps(data,ensure_ascii=False),encoding='utf8'); os.replace(tmp,p)
