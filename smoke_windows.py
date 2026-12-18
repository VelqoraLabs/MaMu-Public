import tempfile, tkinter as tk, wave
from pathlib import Path
from unittest.mock import patch
import library as lib
from violet import Player
class FakeAudio:
    opened=False
    length=0
    def close(self): pass
with tempfile.TemporaryDirectory() as folder:
    p=Path(folder); root=tk.Tk()
    with patch.object(Player,'first_run_privacy',lambda self:None),patch.object(Player,'offer_registration',lambda self:None),patch.object(Player,'enable_media_if_saved',lambda self:None):
        player=Player(root,audio=FakeAudio(),state=p/'library.json')
        for name in ['a','b','c']:
            file=p/(name+'.wav')
            with wave.open(str(file),'wb') as w:
                w.setnchannels(1);w.setsampwidth(2);w.setframerate(8000);w.writeframes(b'\0\0'*8000)
            player.tracks[name]=lib.track(file)
        player.lists['Test']=['a','b'];player.view='list:Test';player.refresh_side();player.refresh()
        loaded=[];player.load=lambda ident:loaded.append(ident)
        root.update_idletasks()
        assert player.order_play_btn.winfo_exists() and player.shuffle_play_btn.winfo_exists()
        player.order_play_btn.invoke();player.advance(1,True)
        assert loaded==['a','b']
        player.shuffle_play_btn.invoke();assert set(player.playqueue)=={'a','b'}
        player.media.close();root.destroy()
print('Windows UI and playlist controls passed.')
