"""Discover music only in the current user's normal folders; never scan a whole drive."""
import os
from pathlib import Path
import accounts


def music_folder(home=None):
    home=Path.home() if home is None else Path(home)
    music=home/'Music'
    if os.name=='nt' and home==Path.home():
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders') as key:
                for name in ('My Music','{4BD8D571-6D19-48D3-BE97-422220080E43}'):
                    try:
                        value,_=winreg.QueryValueEx(key,name)
                        music=Path(os.path.expandvars(value));break
                    except OSError:pass
        except OSError:pass
    return music if music.is_absolute() and music!=Path(music.anchor) else home/'Music'


def download_destination(data):
    return Path(data['download_folder']) if data.get('download_folder') else music_folder()/'MaMu'


def folders(home=None):
    home=Path.home() if home is None else Path(home)
    music=music_folder(home)
    downloads=accounts.downloads_folder() if os.name=='nt' and home==Path.home() else home/'Downloads'
    result=[]
    for p in (music,downloads):
        try:
            p=p.resolve()
            if p.is_dir() and p!=home.resolve() and p!=Path(p.anchor) and p not in result:result.append(p)
        except OSError:pass
    return result


def auto_due(data,now,manual=False):
    return data.get('auto_local',True) and (manual or now-data.get('auto_local_checked',0)>=300)
