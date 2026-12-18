"""User-initiated browser exports. No credentials or browser scraping."""
from pathlib import Path
import json, csv, io, os, re, shutil, tempfile, zipfile, unicodedata
from urllib.parse import urlparse, parse_qs
import library as lib

LIMIT=25_000_000

def downloads_folder():
    if os.name=='nt':
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders') as k:
                p,_=winreg.QueryValueEx(k,'{374DE290-123F-4565-9164-39C4925E467B}')
                return Path(os.path.expandvars(p))
        except OSError: pass
    return Path.home()/'Downloads'

def signature(p):
    try:s=Path(p).stat();return [s.st_size,s.st_mtime_ns]
    except OSError:return None

def candidates(folder):
    out={}
    for p in Path(folder).iterdir() if Path(folder).is_dir() else ():
        if p.is_file() and p.suffix.lower() in ('.zip','.csv','.json'):
            sig=signature(p)
            if sig and sig[0]>0:out[str(p)]=sig
    return out

def recognized(raw):
    header=raw.split(b'\n',1)[0].decode('utf-8-sig',errors='replace')
    keys={lib.norm(k.strip(' \"')) for k in re.split(r'[,;\t]',header)}
    return bool(keys & {'trackuri','parcauri'}) and bool(keys & {'trackname','parcaadi'})

def csv_members(p):
    p=Path(p)
    if p.suffix.lower()=='.csv':
        if p.stat().st_size<=LIMIT:yield p.name,p.read_bytes()
        return
    with zipfile.ZipFile(p) as z:
        total=0
        for i in z.infolist():
            if not i.filename.lower().endswith('.csv') or not 0<i.file_size<=LIMIT:continue
            total+=i.file_size
            if total>150_000_000:raise ValueError('Arşiv CSV boyutu güvenlik sınırını aşıyor.')
            name=i.filename
            if not i.flag_bits&2048:
                try:name=name.encode('cp437').decode('utf-8')
                except UnicodeError:pass
            yield unicodedata.normalize('NFC',name),z.read(i)

def read_export(p):
    out=[]
    for name,raw in csv_members(p):
        if not recognized(raw):continue
        n=Path(name).stem
        if n.casefold()=='saved_albums':continue
        rows=lib.read_rows(raw)
        for _,track in rows:track['path']=''  # online metadata cannot point to local files
        if rows:out.append(('Beğenilenler' if n=='liked' else n.replace('_',' '),rows))
    return out

def vid(v):
    v=(v or '').strip()
    if '://' in v:
        u=urlparse(v);v=parse_qs(u.query).get('v',[''])[0] or (u.path.strip('/') if u.hostname=='youtu.be' else '')
    return v if re.fullmatch(r'[A-Za-z0-9_-]{11}',v) else ''

def read_takeout(p):
    meta={}; lists=[]; music=[]
    for name,raw in csv_members(p):
        base=Path(name).stem
        if base.casefold()=='playlists':continue
        try: rows=list(csv.reader(io.StringIO(raw.decode('utf-8-sig'))))
        except (UnicodeError,csv.Error):continue
        for pos,header in enumerate(rows[:30]):
            keys=[lib.norm(k) for k in header]
            if not any(k in keys for k in ('videoid','songurl','videoidentifier','video kimliği'.replace(' ',''),'şarkıurl','video url'.replace(' ',''),'video kimligi'.replace(' ',''))):continue
            idx={k:i for i,k in enumerate(keys)}
            def get(row,*names):
                return next((row[idx[lib.norm(k)]].strip() for k in names if lib.norm(k) in idx and idx[lib.norm(k)]<len(row) and row[idx[lib.norm(k)]].strip()),'')
            ids=[]
            for row in rows[pos+1:]:
                v=vid(get(row,'Video ID','Video Identifier','Song URL','Video URL','Video kimliği','Şarkı URL','Video Kimliği'))
                if not v:continue
                title=get(row,'Song Title','Video Title','Track Title','Şarkı adı','Şarkı başlığı','Video başlığı')
                artists=get(row,'Artist Names','Artist Name','Artist','Sanatçı adları','Sanatçı adı')
                if not artists:artists='; '.join(row[i].strip() for k,i in idx.items() if k.startswith('artistname') and i<len(row) and row[i].strip())
                album=get(row,'Album Title','Album Name','Albüm adı','Albüm başlığı')
                if title:meta[v]={'title':title,'artist':artists,'album':album,'sec':0,'path':'','isrc':''}
                ids.append(v)
            if ids:
                low=base.casefold()
                is_music=('songtitle' in keys or 'songurl' in keys or 'sarkibasligi' in keys or 'music library songs' in low) and ('playlist' not in name.casefold() and not low.endswith('-videos'))
                if is_music:music.extend(ids)
                elif '/playlists/' in name.replace('\\','/').casefold() or low.endswith('-videos') or 'playlistvideocreationtimestamp' in keys or 'timeadded' in keys:
                    n=re.sub(r'[-_ ]videos$','',base,flags=re.I); lists.append((n,ids))
            break
    if music:lists.append(('Müzik kitaplığı',list(dict.fromkeys(music))))
    def item(v):return ('youtube:'+v,dict(meta.get(v,{'title':'Video ID: '+v,'artist':'','album':'','sec':0,'path':'','isrc':''})))
    return [(n,[item(v) for v in ids]) for n,ids in lists]

def _text(v):
    if isinstance(v,list):return '; '.join(_text(x) for x in v if x)
    if isinstance(v,dict):return str(v.get('name') or v.get('title') or '')
    return str(v or '').strip()

def _youtube_row(t):
    r={lib.norm(k):v for k,v in t.items()}
    def get(*keys):return next((_text(r[lib.norm(k)]) for k in keys if r.get(lib.norm(k))), '')
    v=vid(get('videoId','Video ID','url','link','Video URL','Song URL','YouTube URL','Track URL'))
    title=get('title','Track Name','Track Title','Song Title','Video Title','Şarkı adı')
    if not v or not title:return None
    return 'youtube:'+v,dict(title=title,artist=get('artist','artists','Artist Name','Artist Names','Artist Name(s)','Sanatçı'),album=get('album','Album Title','Album Name'),sec=0,path='',isrc=get('ISRC'))

def sortune_json(raw):
    obj=json.loads(raw.decode('utf-8-sig'))
    if not isinstance(obj,dict) or not isinstance(obj.get('playlists'),list):return [],''
    out=[]; used=set(); skipped=0; warning=''
    if obj.get('error'):warning='Source reported an incomplete export: '+_text(obj['error'])[:300]
    for group in obj['playlists']:
        if not isinstance(group,dict) or not isinstance(group.get('tracks'),list):continue
        name=_text(group.get('title') or group.get('name') or 'Playlist'); base=name; j=2
        while name in used:name=f'{base} ({j})';j+=1
        used.add(name); rows=[]
        for t in group['tracks']:
            row=_youtube_row(t) if isinstance(t,dict) else None
            if row:rows.append(row)
            else:skipped+=1
        if isinstance(group.get('trackCount'),int) and group['trackCount']>len(rows):warning=warning or 'Some playlist entries are missing from this export.'
        if rows:out.append((name,rows))
    if skipped:warning=warning or f'{skipped} invalid entries were skipped.'
    if isinstance(obj.get('totalTracks'),int) and obj['totalTracks']>sum(len(r) for _,r in out):warning=warning or 'Export has fewer entries than declared.'
    return out,warning

def sortune_csv(raw,default_name):
    text=raw.decode('utf-8-sig'); sample=text[:8192]
    try: dialect=csv.Sniffer().sniff(sample,delimiters=',;\t')
    except csv.Error:dialect=csv.excel
    reader=csv.DictReader(io.StringIO(text),dialect=dialect)
    keys={lib.norm(k) for k in (reader.fieldnames or [])}
    if not keys.intersection({'videoid','url','link','videourl','songurl','youtubeurl','trackurl'}) or not keys.intersection({'title','trackname','tracktitle','songtitle','videotitle','sarkiadi'}):return [],''
    # Require a title and a valid YouTube ID/link; never import arbitrary CSV metadata.
    groups={};skipped=0; warning=''
    for t in reader:
        t={k:v for k,v in t.items() if k is not None}
        r={lib.norm(k):v for k,v in t.items()}
        if r.get('error'):warning='Source reported an incomplete export: '+_text(r['error'])[:300]
        row=_youtube_row(t)
        if not row:
            if any(t.values()):skipped+=1
            continue
        name=next((_text(r[k]) for k in ('playlist','playlisttitle','playlistname','folder','list','calmalistesi') if r.get(k)),default_name)
        groups.setdefault(name,[]).append(row)
    if skipped:warning=warning or f'{skipped} invalid entries were skipped.'
    return list(groups.items()),warning

def read_sortune(p):
    rows,warning=sortune_json(Path(p).read_bytes())
    if not rows and warning:raise ValueError(warning)
    return rows

def read_source_result(p,source):
    p=Path(p); ext=p.suffix.lower()
    if source=='spotify':return (read_export(p),'') if ext in ('.csv','.zip') else ([], '')
    if ext=='.json':
        if p.stat().st_size>LIMIT:raise ValueError('Export too large')
        return sortune_json(p.read_bytes())
    if ext=='.csv':
        if p.stat().st_size>LIMIT:raise ValueError('Export too large')
        rows,w=sortune_csv(p.read_bytes(),p.stem)
        return (rows,w) if rows or w else (read_takeout(p),'')
    if ext=='.zip':
        with zipfile.ZipFile(p) as z:
            if any('takeout/' in n.casefold() or '/playlists/' in n.casefold() or n.casefold().endswith('-videos.csv') for n in z.namelist()):
                r=read_takeout(p)
                if r:return r,''
        out=[];warnings=[];total=0
        with zipfile.ZipFile(p) as z:
            for i in z.infolist():
                if not i.filename.lower().endswith(('.json','.csv')) or not 0<i.file_size<=LIMIT:continue
                total+=i.file_size
                if total>150_000_000:raise ValueError('Export too large')
                if i.filename.lower().endswith('.json'):r,w=sortune_json(z.read(i))
                else:r,w=sortune_csv(z.read(i),Path(i.filename).stem)
                out.extend(r)
                if w:warnings.append(w)
        return (out,'; '.join(warnings)) if out or warnings else (read_takeout(p),'')
    return [],''

def read_source(p,source):
    rows,w=read_source_result(p,source)
    if w:raise ValueError(w) # sync must never replace complete lists with partial results
    return rows

def download_candidates(folder):
    out={}
    for f in {Path(folder),downloads_folder(),Path.home()/'Downloads'}:
        try:out.update(candidates(f))
        except OSError:continue
    return out

def scan_exports(folder,sources,baseline):
    files=download_candidates(folder); examined={}; errors=[]
    for source in sources:
        checked=baseline.get(source,{})
        for p,sig in sorted(files.items(),key=lambda x:x[1][1],reverse=True):
            if checked.get(p)==sig:continue
            try:
                rows,warning=read_source_result(p,source)
                if signature(p)!=sig:continue
                if rows:
                    # Older unchanged exports are not repeatedly presented; a new write is still detected.
                    examined.setdefault(source,{})[p]=sig
                    return (source,p,rows,warning,examined,errors)
                if warning:errors.append(Path(p).name+': '+warning)
                examined.setdefault(source,{})[p]=sig
            except (OSError,ValueError,zipfile.BadZipFile,UnicodeError,csv.Error) as e:
                if signature(p)==sig:
                    examined.setdefault(source,{})[p]=sig
                    if any(k in Path(p).name.casefold() for k in ('sortune','exportify','youtube','takeout')):errors.append(Path(p).name+': '+str(e)[:180])
    return None,None,[], '',examined,errors

def preserve_partial(tracks,lists,incoming):
    from collections import Counter
    out=[]
    for name,rows in incoming:
        if name in lists:
            old=list(lists[name]);remaining=Counter(old);extra=[]
            for ident,t in rows:
                if remaining[ident]:remaining[ident]-=1
                else:extra.append(ident)
                if ident not in tracks:tracks[ident]=t
            out.append((name,[(i,tracks[i]) for i in old+extra if i in tracks]))
        else:out.append((name,rows))
    return out

def archive_copy(p,folder,source):
    p=Path(p);folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    target=folder/(source+'_'+lib.token(str(p.resolve()))+'_'+lib.safe(p.stem)+p.suffix.lower())
    if p.resolve()==target.resolve():return target
    fd,name=tempfile.mkstemp(prefix='.export_',dir=folder);os.close(fd)
    try:shutil.copyfile(p,name);os.replace(name,target)
    finally:Path(name).unlink(missing_ok=True)
    return target


def scan_playlist_files(folder, source, extra=()):
    """Read every completed export, not just the newest one."""
    files=download_candidates(folder)
    for p in extra:
        sig=signature(p)
        if sig:files[str(p)]=sig
    out=[];errors=[]
    for p,sig in sorted(files.items(),key=lambda x:(x[1][1],x[0])):
        try:
            rows,warning=read_source_result(p,source)
            if signature(p)==sig and rows:out.append((p,rows,warning,sig))
        except (OSError,ValueError,zipfile.BadZipFile,UnicodeError,csv.Error) as e:
            if any(k in Path(p).name.casefold() for k in ('sortune','exportify','youtube','takeout')):errors.append(Path(p).name+': '+str(e)[:180])
    return out,errors
