"""Small, portable helpers for playback state and artwork."""
from pathlib import Path
from io import BytesIO
import library as lib

def volume(value):
    return round(max(0.,min(100.,float(value))),1)

def resume_info(data,tracks):
    r=data.get('resume',{}); ident=r.get('id')
    if ident not in tracks or not tracks[ident].get('path') or not Path(tracks[ident]['path']).is_file():return None,0
    try: p=max(0.,float(r.get('position',0)))
    except (ValueError,TypeError):p=0
    return ident,p

def artwork(path):
    if not lib.audio_file:return None
    try:
        a=lib.audio_file(path); tags=a.tags or {}; data=None
        if getattr(a,'pictures',[]):data=a.pictures[0].data
        elif hasattr(tags,'getall') and tags.getall('APIC'):data=tags.getall('APIC')[0].data
        elif tags.get('covr'):data=bytes(tags['covr'][0])
        elif tags.get('metadata_block_picture'):
            import base64
            from mutagen.flac import Picture
            data=Picture(base64.b64decode(tags['metadata_block_picture'][0])).data
        if data and len(data)<=12_000_000:return data
    except Exception:pass
    return None

def thumbnail(path,size=44):
    from PIL import Image
    data=artwork(path)
    if not data:return None
    with Image.open(BytesIO(data)) as im:
        if im.width*im.height>20_000_000:return None
        im.thumbnail((size,size));return im.convert('RGBA').copy()

def playlist_name(data,lists,source,name):
    mapping=data.setdefault('imported_names',{}).setdefault(source,{})
    if name in mapping:return mapping[name]
    legacy=('YouTube / ' if source=='youtube' else 'İzlenen / ')+name
    candidate=name
    if candidate in lists and legacy!=candidate:
        candidate=f'{name} ({"YouTube" if source=="youtube" else "Spotify"})'
        base=candidate;n=2
        while candidate in lists:candidate=f'{base} {n}';n+=1
    if legacy in lists and candidate not in lists:lists[candidate]=lists.pop(legacy)
    mapping[name]=candidate
    return candidate
