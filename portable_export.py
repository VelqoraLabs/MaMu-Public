"""Copy an owned local playlist to a portable drive, with relative M3U8 paths."""
import hashlib, os, shutil, tempfile
from pathlib import Path
import library as lib

def digest(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def copy_playlist(destination, name, ids, tracks):
    root=Path(destination)/lib.safe(name or 'MaMu')
    root.mkdir(parents=True,exist_ok=True)
    if root.is_symlink():raise ValueError('Invalid destination')
    music=root/'Music';music.mkdir(exist_ok=True)
    if music.is_symlink():raise ValueError('Invalid music destination')
    lines=['#EXTM3U'];copied=reused=missing=0
    for ident in ids:
        t=tracks.get(ident,{})
        src=Path(t.get('path') or '.')
        if not src.is_file() or src.suffix.lower() not in lib.EXTS:
            missing+=1;continue
        sha=digest(src)
        stem=lib.safe(src.stem)[:80]
        target=music/(stem+'__'+sha[:16]+src.suffix.lower())
        if target.is_symlink():raise ValueError('Invalid destination file')
        if target.exists():
            if not target.is_file() or digest(target)!=sha:raise ValueError('Destination collision: '+target.name)
            reused+=1
        else:
            fd,tmp=tempfile.mkstemp(dir=music,suffix='.part');os.close(fd)
            try:
                shutil.copyfile(src,tmp)
                if digest(tmp)!=sha:raise IOError('Source changed or copy failed')
                if target.exists():raise FileExistsError(target)
                # Exclusive destination creation prevents overwriting another file.
                with open(tmp,'rb') as r,open(target,'xb') as w:
                    shutil.copyfileobj(r,w)
                if digest(target)!=sha:raise IOError('Destination verification failed')
                copied+=1
            finally:Path(tmp).unlink(missing_ok=True)
        label=(t.get('artist','')+' - '+t.get('title','')).replace('\r',' ').replace('\n',' ')
        lines.extend([f"#EXTINF:{int(t.get('sec') or 0)},{label}",target.relative_to(root).as_posix()])
    playlist=root/'MaMu.m3u8'
    if playlist.is_symlink():raise ValueError('Invalid playlist path')
    content='\n'.join(lines)+'\n'
    fd,tmp=tempfile.mkstemp(dir=root,suffix='.part')
    try:
        with os.fdopen(fd,'w',encoding='utf-8-sig') as f:f.write(content)
        os.replace(tmp,playlist)
    finally:Path(tmp).unlink(missing_ok=True)
    return dict(copied=copied,reused=reused,missing=missing,playlist=str(playlist))
