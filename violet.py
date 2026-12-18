# -*- coding: utf-8 -*-
"""MaMu Player — standalone local music player prototype."""
import os, re, sys, time, random, threading, queue, traceback, json, urllib.request, urllib.parse, webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
import library as lib
import accounts
import local_music
from audio import Audio
from translations import EN
from appearance import Appearance
import portable_export

import updater, subprocess, permissions_ui
import playback_state as ps
import windows_integration as wi
from instance import Instance
BG='#181320'; PANEL='#241b30'; CARD='#30243e'; INK='#f0e8fb'; MUTED='#b4a3c9'; ACC='#c6a0ff'; BORDER='#68478e'
APP=Path(os.getenv('LOCALAPPDATA',str(Path.home()/'.local/share')))/'MaMuPublic'; STATE=APP/'library.json'
def window_size(width,height,dpi,mode="auto"):
    scale=max(1,min(2,dpi/96))
    w=max(320,width-32)
    h=max(330,height-64)
    # Leave room for the taskbar, borders and title bar.
    wide=(mode=="horizontal" or (mode!="vertical" and h<720)) and w>=740
    return min(w,round(860*scale) if wide else min(570,round(430*scale))),min(h,round((700 if wide else 880)*scale))

def work_area(root):
    if os.name=='nt':
        try:
            import ctypes
            from ctypes.wintypes import RECT
            r=RECT()
            if ctypes.windll.user32.SystemParametersInfoW(48,0,ctypes.byref(r),0):
                return r.right-r.left,r.bottom-r.top
        except (AttributeError,OSError):pass
    return root.winfo_screenwidth(),root.winfo_screenheight()-48

class Player:
    def __init__(self, root, audio=None, state=STATE):
        self.root=root; self.state=state; self.audio=audio or Audio(); self.data={'tracks':{},'lists':{},'favorites':[],'history':{},'volume':80,'eco':False}; self.events=queue.Queue(); self.busy=False
        if state.exists():
            try: self.data.update(json.loads(state.read_text(encoding='utf8')))
            except Exception: pass
        self.tracks=self.data['tracks']; self.lists=self.data['lists'];lib.match_all(self.tracks);
        for source,prefix in [('spotify','İzlenen / '),('youtube','YouTube / ')]:
            for name in list(self.lists):
                if name.startswith(prefix):ps.playlist_name(self.data,self.lists,source,name[len(prefix):])
        self.current=None; self.playqueue=[]; self.play_context=None; self.qpos=-1; self.playing=False; self.drag=False; self.sleep_at=None; self.mini=False; self.view='all'; self.rowids={}; self.shuffle=tk.BooleanVar(value=bool(self.data.get('shuffle',False))); self.repeat=tk.StringVar(value=self.data.get('repeat_mode','off') if self.data.get('repeat_mode') in ('one','all','off') else 'off'); self.order=[];self.cursor=0; self.eco=tk.BooleanVar(value=self.data.get('eco',False)); self.volume=tk.DoubleVar(value=self.data['volume']); self.muted=bool(self.data.get('muted',False)); self.restore_pos=0; self.last_checkpoint=0; self.instance=None; self.media=wi.MediaKeys(root,self.media_action); self.search=tk.StringVar(); self.status=tk.StringVar(value=EN['Hazır · Yerel müzik, reklamsız'] if self.data.get('language','en')=='en' else 'Hazır · Yerel müzik, reklamsız'); self.now=tk.StringVar(value=EN['Bir şarkı seç'] if self.data.get('language','en')=='en' else 'Bir şarkı seç'); self.artist=tk.StringVar(value='MaMu / OFFLINE PLAYER'); self.clock=tk.StringVar(value='0:00 / 0:00'); self.pos=tk.DoubleVar(); self.info=tk.StringVar()
        self.data.setdefault("auto_local",False);self.data["auto_local_checked"]=0; self.lang=self.data.get('language','en');root.title('MaMu v'+updater.VERSION); root.configure(bg=BG); self.initial_size=window_size(*work_area(root),root.winfo_fpixels('1i'),self.data.get('layout','auto')); root.geometry('%dx%d'%self.initial_size); root.minsize(min(380,self.initial_size[0]),min(390,self.initial_size[1])); root.protocol('WM_DELETE_WINDOW',self.close); self.set_icon(); self.style(); self.build(); self.appearance=Appearance(self); self.refresh_side(); self.refresh(); self.root.after(500,self.tick)
        self.eco_value=bool(self.eco.get()); self.sync_tick=0; self.scan_cache={}; self.data.setdefault('watch',{}); self.data.setdefault('watch_list',{}); self.root.after(1200,self.sync_check); self.root.after(200,self.first_run_privacy); self.restore_last(); self.root.after(800,self.enable_media_if_saved); self.root.after(2000,self.offer_registration);  self.search.trace_add('write',lambda *_: self.refresh()); root.bind('<space>',self.space); root.bind('<Control-o>',lambda e:self.add_files()); root.bind('<Control-f>',lambda e:self.searchbox.focus_set()); root.bind('<Control-m>',lambda e:self.toggle_mini()); root.bind('<Control-Right>',lambda e:self.advance(1)); root.bind('<Control-Left>',lambda e:self.advance(-1)); root.bind('<Control-Up>',lambda e:self.change_vol(2)); root.bind('<Control-Down>',lambda e:self.change_vol(-2)); root.bind('<Control-Shift-m>',lambda e:self.toggle_mute()); root.bind('<Control-Shift-s>',lambda e:self.stop()); root.bind('<Delete>',lambda e:self.remove_from_list() if root.focus_get()==self.table else None)
    def update_settings(self):
        messagebox.showinfo('MaMu',self.menu_text('Bu kaynak önizlemesi kendi kendini güncellemez. Yeni sürümleri yalnızca resmi MaMu dağıtımından al.','This source preview does not self-update. Obtain new versions only from official MaMu distribution.'))
    def set_icon(self):
        try:
            asset=Path(__file__).resolve().parent/'assets'/'mamu.png'
            self.app_icon=tk.PhotoImage(file=str(asset));self.root.iconphoto(True,self.app_icon)
            if os.name=='nt':
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('MaMu.Public.Desktop')
                self.root.iconbitmap(str(asset.with_suffix('.ico')))
        except Exception:pass
    def first_run_privacy(self):
        if not self.state.exists() or not self.data.get('privacy_notice_seen'):
            # Existing profiles retain previous choice; new profiles ask before scanning.
            if not self.data.get('auto_local') and not self.data.get('privacy_notice_seen'):
                self.data['auto_local']=messagebox.askyesno('MaMu • Privacy / Gizlilik',self.tr('Müzikler ve İndirilenler klasörlerini otomatik taramak ister misin? Dosyalar cihazında kalır. Bu ayarı istediğin zaman kapatabilirsin.'),parent=self.root)
            self.data['privacy_notice_seen']=True;self.save()
        if self.eco.get() and not self.mini:self.toggle_mini()
    def privacy_dialog(self):
        w=tk.Toplevel(self.root);w.title('MaMu • Privacy / Gizlilik');w.geometry('480x430');w.configure(bg=BG)
        self.label(w,'Privacy / Gizlilik',size=18,bold=True).pack(pady=12)
        self.label(w,self.tr('Kütüphane, listeler ve dinleme geçmişi bu Windows hesabında saklanır. Bu sürüm sunucuya bağlanmaz ve ses indirmez.'),wraplength=420,justify='left').pack(padx=18,pady=12)
        self.button(w,'Güncellemeler',self.update_settings).pack(pady=3)
        self.button(w,'Yerel müzik ayarları',self.local_settings).pack(pady=5)
        self.button(w,'Veri klasörünü aç',lambda:os.startfile(str(self.state.parent)) if os.name=='nt' else None).pack(pady=5)
        self.button(w,'Gizlilik bildirimi',lambda:permissions_ui.document(w,'PRIVACY.md')).pack(pady=5)
        self.button(w,'Kullanım koşulları',lambda:permissions_ui.document(w,'TERMS.md')).pack(pady=5)
    def game_mode(self):
        self.save()
        if self.eco_value and not self.mini:self.toggle_mini()
        elif not self.eco_value and self.mini:self.toggle_mini()
        self.status.set(self.tr('Oyun modu: arka plan işleri bekliyor.' if self.eco_value else 'Hazır · Yerel müzik, reklamsız'))
    def exit_mini(self):
        if self.eco.get():self.eco.set(False);self.game_mode()
        elif self.mini:self.toggle_mini()
    def style(self):
        s=ttk.Style(); s.theme_use('clam'); s.configure('.',background=BG,foreground=INK,font=('Consolas',10)); s.configure('Treeview',background=PANEL,fieldbackground=PANEL,foreground=INK,borderwidth=0,rowheight=29); s.configure('Treeview.Heading',background=CARD,foreground=MUTED,relief='flat',font=('Consolas',9,'bold')); s.map('Treeview',background=[('selected',BORDER)],foreground=[('selected',INK)]); s.configure('Vertical.TScrollbar',background=CARD,troughcolor=PANEL,arrowcolor=MUTED,bordercolor=PANEL); s.configure('TCheckbutton',background=BG,foreground=INK); s.map('TCheckbutton',background=[('active',BG)],foreground=[('active',INK)]); s.configure('Horizontal.TScale',background=BG,troughcolor=BORDER)
    def tr(self,s):return EN.get(s,s) if self.lang=='en' else s
    def frame(self,parent,bg=BG,**kw): return tk.Frame(parent,bg=bg,**kw)
    def label(self,p,text='',var=None,size=10,color=INK,bg=BG,bold=False,**kw): return tk.Label(p,text=self.tr(text),textvariable=var,font=('Consolas',size,'bold' if bold else 'normal'),bg=bg,fg=color,**kw)
    def button(self,p,text,cmd,primary=False,**kw): return tk.Button(p,text=self.tr(text),command=cmd,background=ACC if primary else CARD,foreground=BG if primary else INK,activebackground=BORDER,activeforeground=INK,relief='flat',bd=0,padx=12,pady=7,font=('Consolas',10,'bold' if primary else 'normal'),cursor='hand2',**kw)
    def build(self):
        self.deck=self.frame(self.root)
        self.top=self.frame(self.deck);self.top.pack(fill='x',pady=(4,5))
        self.header_logo=self.app_icon.subsample(14,14) if getattr(self,'app_icon',None) else None
        self.brand=self.label(self.top,' MaMu',image=self.header_logo,compound='left',size=24,bold=True,color='#e5c8ff');self.brand.pack(side='left')
        self.button(self.top,'☰',self.main_menu).pack(side='right');self.button(self.top,'↘',self.toggle_mini).pack(side='right',padx=4)
        self.glow=tk.Canvas(self.top,height=34,width=65,bg=BG,highlightthickness=0);self.glow.pack(side='right',padx=4)
        for x,y,r,c in [(12,17,7,'#b782ed'),(33,8,4,'#dec0ff'),(49,23,5,'#9266d9'),(60,10,2,'#f6dfff')]:
            self.glow.create_polygon(x,y-r,x+r*.25,y-r*.25,x+r,y,x+r*.25,y+r*.25,x,y+r,x-r*.25,y+r*.25,x-r,y,x-r*.25,y-r*.25,fill=c,outline='')
        self.body=self.frame(self.root)
        self.imports=self.frame(self.deck)
        bar=self.frame(self.imports);bar.pack(fill='x',pady=(0,5))
        self.button(bar,'+ Dosya',self.add_files,True).pack(side='left',fill='x',expand=True)
        self.button(bar,'+ Klasör',self.add_folder).pack(side='left',fill='x',expand=True,padx=3)
        self.button(bar,'Liste içe aktar',self.import_lists).pack(side='right',fill='x',expand=True)
        self.side=tk.Listbox(self.body,height=6,bg=PANEL,fg=INK,selectbackground=BORDER,selectforeground=INK,highlightthickness=0,bd=0,font=('Consolas',10),exportselection=False,activestyle='none');side_scroll=ttk.Scrollbar(self.body,orient='vertical',command=self.side.yview);self.side.configure(yscrollcommand=side_scroll.set);side_scroll.place(in_=self.side,relx=1,rely=0,relheight=1,anchor='ne');self.side.pack(fill='x',pady=(0,7));self.side.bind('<<ListboxSelect>>',self.select_side)
        self.side.bind('<Button-3>',self.playlist_context)
        self.side.bind('<Shift-F2>',lambda e:self.rename_list())
        plays=self.frame(self.body);plays.pack(fill='x',pady=(0,4))
        self.order_play_btn=self.button(plays,'',lambda:self.start_collection(False))
        self.order_play_btn.pack(side='left',fill='x',expand=True,padx=(0,3))
        self.shuffle_play_btn=self.button(plays,'',lambda:self.start_collection(True))
        self.shuffle_play_btn.pack(side='right',fill='x',expand=True)
        for number,action in enumerate(wi.FUNCTION_ACTIONS,1):
            self.root.bind(f'<F{number}>',lambda e,k=action:self.function_key(e,k))
        self.side.bind('<Delete>',lambda e:self.delete_list())
        sr=self.frame(self.body);sr.pack(fill='x',pady=(0,4));self.label(sr,'Ara',color=MUTED,size=9).pack(side='left',padx=(0,5));self.searchbox=tk.Entry(sr,textvariable=self.search,bg=PANEL,fg=INK,insertbackground=INK,relief='flat',font=('Consolas',11));self.searchbox.pack(side='left',fill='x',expand=True,ipady=6);self.button(sr,'♡',self.favorite_selected).pack(side='right',padx=3)
        self.label(self.body,var=self.info,color=MUTED,size=9,anchor='w').pack(fill='x')
        tr=self.frame(self.body);tr.pack(fill='both',expand=True);self.table=ttk.Treeview(tr,height=4,columns=('n','title','artist','sec','status','download'),displaycolumns=('title','artist','status'),show='headings',selectmode='extended')
        for k,t,w in [('n','#',35),('title','Şarkı',136),('artist','Sanatçı',86),('sec','Süre',48),('status','Durum',103),('download','↓',30)]:self.table.heading(k,text=self.tr(t));self.table.column(k,width=w,minwidth=30,stretch=k in ('title','artist'),anchor='w')
        self.table.tag_configure('missing',foreground='#a08eae');self.table.tag_configure('playing',foreground=ACC);scroll=ttk.Scrollbar(tr,orient='vertical',command=self.table.yview);self.table.configure(yscrollcommand=scroll.set);self.table.pack(side='left',fill='both',expand=True);scroll.pack(side='right',fill='y');self.table.bind('<Double-1>',lambda e:self.play_selected());self.table.bind('<Return>',lambda e:self.play_selected());self.table.bind('<Button-3>',self.context)
        self.bottom=self.frame(self.deck);nowrow=self.frame(self.bottom,PANEL);nowrow.pack(fill='x');
        glow=tk.Canvas(self.bottom,height=4,bg=BG,highlightthickness=0);glow.pack(fill='x');
        for i,c in enumerate(('#573380','#a67be7','#e5c8ff','#8457ba')):glow.create_line(0,i,2000,i,fill=c)
        cover=self.frame(nowrow,CARD,width=47,height=47);cover.pack(side='left',padx=6,pady=6);cover.pack_propagate(False);self.cover_label=self.label(cover,'✧',size=28,color='#ebcaff',bg=CARD);self.cover_label.pack(expand=True);names=self.frame(nowrow,PANEL);names.pack(side='left',fill='x',expand=True);self.label(names,var=self.now,bg=PANEL,size=11,bold=True,anchor='w',height=1,justify='left').pack(fill='x');self.label(names,var=self.artist,bg=PANEL,color=MUTED,size=9,anchor='w',height=1).pack(fill='x')
        self.seek=ttk.Scale(self.bottom,from_=0,to=1,variable=self.pos);self.seek.pack(fill='x',pady=5);self.seek.bind('<ButtonPress-1>',lambda e:setattr(self,'drag',True));self.seek.bind('<ButtonRelease-1>',self.seek_release);self.lcd=tk.Label(self.bottom,textvariable=self.clock,bg='#100b19',fg='#e1baff',font=('Consolas',22,'bold'),anchor='e',padx=10,pady=3,highlightthickness=1,highlightbackground='#8355ae');self.lcd.pack(fill='x',pady=(0,5))
        c=self.frame(self.bottom);c.pack(fill='x');self.button(c,'⏮',lambda:self.advance(-1)).pack(side='left',expand=True);self.playbutton=self.button(c,'▶  Oynat',self.toggle,True);self.playbutton.pack(side='left',expand=True);self.button(c,'■',self.stop).pack(side='left',expand=True);self.button(c,'⏭',lambda:self.advance(1)).pack(side='left',expand=True)
        modes=self.frame(self.bottom);modes.pack(fill='x',pady=(5,0))
        self.shuffle_btn=self.button(modes,'',self.flip_shuffle);self.shuffle_btn.pack(side='left',fill='x',expand=True,padx=(0,3))
        self.repeat_btn=self.button(modes,'',self.cycle_repeat);self.repeat_btn.pack(side='right',fill='x',expand=True)
        self.paint_modes()
        c=self.frame(self.bottom);c.pack(fill='x',pady=(5,0));self.voltext=tk.StringVar(value=f'{self.volume.get():.1f}%');self.mutebutton=self.button(c,'🔇' if self.muted else '♪',self.toggle_mute);self.mutebutton.pack(side='right');self.label(c,var=self.voltext,color=MUTED,size=9).pack(side='right');self.volscale=ttk.Scale(c,from_=0,to=100,variable=self.volume,command=self.set_vol,length=130);self.volscale.pack(side='right',padx=3);self.volscale.bind('<MouseWheel>',lambda e:(self.change_vol(1 if e.delta>0 else -1),'break')[1]);ttk.Checkbutton(c,text=self.tr('Oyun modu'),variable=self.eco,command=self.game_mode).pack(side='left');self.footer=self.label(self.root,var=self.status,size=9,color=MUTED,anchor='w',height=1,justify='left')
        self.mini_panel=self.frame(self.root);bar=self.frame(self.mini_panel);bar.pack(fill='x');self.label(bar,' MaMu',image=self.header_logo,compound='left',color=ACC,bold=True).pack(side='left');self.button(bar,'↗',self.exit_mini).pack(side='right');self.label(self.mini_panel,var=self.now,size=12,bold=True,anchor='w').pack(fill='x');self.label(self.mini_panel,var=self.artist,color=MUTED,size=9,anchor='w').pack(fill='x');c=self.frame(self.mini_panel);c.pack(fill='x',pady=3);self.button(c,'⏮',lambda:self.advance(-1)).pack(side='left');self.button(c,'▶ / Ⅱ',self.toggle,True).pack(side='left');self.button(c,'⏭',lambda:self.advance(1)).pack(side='left');self.label(c,var=self.clock,color=ACC,size=9).pack(side='right')
        self.library_switch=self.button(self.top,'',self.switch_page,True)
        self.quick_play=self.button(self.top,'▶ / Ⅱ',self.toggle)
        self.player_page=False
        self.layout_key=None
        self.arrange(*self.initial_size)
        self.root.bind('<Configure>',self.on_resize,add='+')
    def change_layout(self,mode):
        self.data['layout']=mode
        self.save()
        self.initial_size=window_size(*work_area(self.root),self.root.winfo_fpixels('1i'),mode)
        w,h=self.initial_size
        if self.mini:self.exit_mini()
        self.root.state('normal')
        self.root.geometry(f'{w}x{h}+{max(0,(self.root.winfo_screenwidth()-w)//2)}+20')
        self.layout_key=None
        self.arrange(w,h)
    def on_resize(self,event):
        if event.widget==self.root and not self.mini and event.width>100 and event.height>100:
            self.arrange(event.width,event.height)
    def switch_page(self):
        self.player_page=not self.player_page
        self.arrange(self.root.winfo_width(),self.root.winfo_height())
    def arrange(self,width,height):
        # Only reflow on a breakpoint change. Keep all list widgets and their selection.
        dpi=self.root.winfo_fpixels('1i')/96
        split=width>=740 and height>=470 and self.data.get("layout")!="vertical"
        compact=height<690
        paged=compact and not split
        if not paged:self.player_page=False
        rows=(2 if height<510 else 3) if paged else (4 if height<560 else 6)
        tight=height<580 or (not split and height<max(810,round(780*dpi))) or (dpi>1.2 and (compact or width<520))
        left=(360 if width<820 else 390 if width<980 else 440) if split else 0
        key=(split,paged,self.player_page,rows,tight,left)
        if self.layout_key==key:return
        self.layout_key=key
        for widget in (self.deck,self.body,self.footer,self.bottom,self.imports,self.library_switch,self.quick_play,self.glow,self.brand):
            widget.pack_forget()
        self.side.configure(height=rows)
        if self.side.curselection():self.side.see(self.side.curselection()[0])
        self.footer.pack(side='bottom',fill='x',padx=10,pady=(0,3))
        self.deck.pack_propagate(not split)
        if split:
            self.deck.configure(width=left-16)
            self.deck.pack(side='left',fill='y',padx=8,pady=4)
        else:
            self.deck.pack(fill='x',padx=8,pady=2)
        if paged:
            self.library_switch.configure(text=self.menu_text('Şarkılar','Songs') if self.player_page else self.menu_text('Oynatıcı','Player'))
            self.library_switch.pack(side='left',padx=2)
            if not self.player_page:self.quick_play.pack(side='left',padx=3)
        else:
            self.brand.configure(font=('Consolas',-23 if tight else 24,'bold'))
            self.brand.pack(side='left')
            if not tight:self.glow.pack(side='right',padx=3)
        if not paged or self.player_page:self.bottom.pack(fill='x',pady=(0,4))
        if not self.player_page:
            self.imports.pack(fill='x')
            self.body.pack(fill='both',expand=True,padx=9,pady=5)
        # Large Windows text and short work areas can consume the last visible song.
        def resize_buttons(parent):
            for child in parent.winfo_children():
                if isinstance(child,tk.Button):
                    weight='bold' if 'bold' in str(child.cget('font')) else 'normal'
                    child.configure(pady=2 if tight else 5,padx=6 if tight else 10,
                                    font=('Consolas',-14 if tight else 10,weight))
                elif isinstance(child,tk.Frame):resize_buttons(child)
        resize_buttons(self.deck)
        resize_buttons(self.body)
        self.volscale.configure(length=90 if tight else 130)
        self.lcd.configure(font=('Consolas',-18 if tight else 22,'bold'))
        self.side.configure(font=('Consolas',-14 if tight else 10))
    def main_menu(self):
        m=tk.Menu(self.root,tearoff=0,bg=CARD,fg=INK)
        for n,cmd in [('Ayarlar / Settings',self.appearance.settings),('Arşiv',self.add_archive),('+ Dosya',self.add_files),('+ Klasör',self.add_folder),('Liste içe aktar',self.import_lists),('+ Yeni liste',self.new_list),('Listeyi dışa aktar',self.export),('Copy playlist to USB / device',self.copy_to_device),(self.menu_text('Listeyi yeniden adlandır','Rename playlist'),self.rename_list),('Listeyi sil',self.delete_list),('Listeye ekle',self.add_to_list),('Eşzamanla',self.sync_settings),('Uyku',self.timer)]:
            if cmd in (self.rename_list,self.delete_list) and not self.view.startswith('list:'):continue
            if cmd==self.add_to_list and not self.selected():continue
            m.add_command(label=self.tr(n),command=cmd)
        m.add_separator();m.add_command(label=self.tr('Yerel müzik ayarları'),command=self.local_settings);m.add_command(label='Privacy / Gizlilik',command=self.privacy_dialog);m.add_command(label=self.tr('Windows varsayılan oynatıcı'),command=self.default_player);m.add_command(label=self.tr('Medya tuşları'),command=self.media_settings);m.add_command(label='Language / Dil',command=self.language_dialog);m.add_command(label=self.tr('Güncellemeler'),command=self.update_settings);m.tk_popup(self.root.winfo_pointerx(),self.root.winfo_pointery())
    def language_dialog(self):
        w=tk.Toplevel(self.root);w.title('Language / Dil');w.configure(bg=BG)
        self.label(w,'Language / Dil',size=14,bold=True).pack(padx=25,pady=12)
        def choose(lang):
            w.destroy()
            reverse={v:k for k,v in EN.items()} if self.lang=='en' else {}
            self.lang=self.data['language']=lang
            self.save()
            def translate(parent):
                for c in parent.winfo_children():
                    if isinstance(c,(tk.Label,tk.Button,ttk.Checkbutton)) and not c.cget('textvariable'):
                        text=c.cget('text')
                        c.configure(text=self.tr(reverse.get(text,text)))
                    translate(c)
            translate(self.root);self.paint_modes()
            for k,t in [('title','Şarkı'),('artist','Sanatçı'),('sec','Süre'),('status','Durum')]:
                self.table.heading(k,text=self.tr(t))
            self.refresh_side();self.refresh()
        self.button(w,'English',lambda:choose('en')).pack(fill='x',padx=18,pady=4);self.button(w,'Türkçe',lambda:choose('tr')).pack(fill='x',padx=18,pady=4)
    def save(self):
        self.eco_value=bool(self.eco.get()); self.data.update(volume=ps.volume(self.volume.get()),muted=self.muted,eco=self.eco_value); lib.save(self.state,self.data)
    def refresh_side(self):
        self.keys=['all','fav','missing','history']+['list:'+x for x in self.lists]; names=[self.tr(x) for x in ['♫  Tüm müzikler','♡  Favoriler','○  Eksik şarkılar','◷  En çok dinlenenler']]+['≡  '+x for x in self.lists]; self.side.delete(0,'end'); [self.side.insert('end',x) for x in names];
        if self.view not in self.keys:self.view='all'
        i=self.keys.index(self.view); self.side.selection_set(i); self.side.see(i)
    def select_side(self,e=None):
        s=self.side.curselection()
        if s:self.view=self.keys[s[0]]; self.refresh()
    def exists(self,t): return bool(t.get('path') and Path(t['path']).is_file())
    def ids(self, search=True):
        if self.view=='fav': ids=self.data['favorites']
        elif self.view=='missing': ids=[i for i,t in self.tracks.items() if not self.exists(t)]
        elif self.view=='history': ids=sorted(self.data['history'],key=self.data['history'].get,reverse=True)
        elif self.view.startswith('list:'): ids=self.lists.get(self.view[5:],[])
        else:
            seen=set(); ids=[]
            for i,t in self.tracks.items():
                if not self.exists(t):continue
                p=os.path.normcase(t['path'])
                if p not in seen: ids.append(i); seen.add(p)
        hidden=set(self.data.get("hidden_rows",{}).get(self.view,[]))
        q=lib.norm(self.search.get()) if search else ""; return [i for i in ids if i not in hidden and i in self.tracks and (not q or q in lib.norm(self.tracks[i]['title']+' '+self.tracks[i]['artist']+' '+self.tracks[i]['album']))]
    def refresh(self):
        ids=self.ids(); self.visible=ids; self.table.delete(*self.table.get_children()); self.rowids={}
        for n,i in enumerate(ids,1):
            t=self.tracks[i]; ok=self.exists(t); iid=str(n); self.rowids[iid]=i; self.table.insert('','end',iid=iid,values=(n,t['title'],t['artist'],lib.fmt(t['sec']) if t['sec'] else '—',(('On device' if self.lang=='en' else 'Cihazda var') if ok else self.tr('Eksik')),'✓' if ok else '↓'),tags=('playing',) if i==self.current else () if ok else ('missing',))
        self.info.set(f'{len(ids):,} {self.tr("parça")} · {sum(self.exists(self.tracks[i]) for i in ids):,} {self.tr("hazır")}')
    def mark_playing(self):
        for iid in self.table.tag_has('playing'):self.table.item(iid,tags=())
        for iid,ident in self.rowids.items():
            if ident==self.current:self.table.item(iid,tags=('playing',))
    def selected(self): return [self.rowids[x] for x in self.table.selection() if x in self.rowids]
    def job(self,fn,done):
        if self.busy: messagebox.showinfo('MaMu','Başka bir arşiv işlemi devam ediyor.'); return
        self.busy=True; self.status.set(self.tr('Arşiv işlemi sürüyor…'))
        def run():
            try:self.events.put((done,fn(),None))
            except Exception as e:self.events.put((done,None,str(e)))
        threading.Thread(target=run,daemon=True).start()
    def merged(self,tracks,lists=()):
        self.tracks.update(tracks); n=lib.merge_lists(self.tracks,self.lists,lists); self.save(); self.refresh_side(); self.refresh(); self.root.event_generate('<<MaMuLibraryChanged>>',when='tail'); self.status.set(f'Kütüphane güncellendi · {n} yeni eşleşme')
    def add_files(self):
        fs=filedialog.askopenfilenames(title='Müzik seç',filetypes=[('Audio',' '.join('*'+e for e in sorted(lib.EXTS))),('All','*.*')]);
        if fs:self.job(lambda:{lib.path_id(p):lib.track(p) for p in fs if Path(p).suffix.lower() in lib.EXTS},lambda r:self.merged(r))
    def add_folder(self):
        p=filedialog.askdirectory(title='Müzik klasörü');
        if p:self.job(lambda:lib.scan(p),lambda r:self.merged(r))
    def add_archive(self):
        p=filedialog.askdirectory(title='iPod arşivinin ana klasörünü seç (_Tekil_Muzikler içeren)',initialdir=str(Path.home()/'Music'))
        if p:
            self.data['watch'][p]=0;self.save();self.job(lambda:(lib.scan(p),lib.archive_lists(p)),lambda r:self.merged(*r))
    def import_lists(self):
        p=filedialog.askopenfilename(filetypes=[('Playlist / Exportify','*.zip *.csv *.m3u *.m3u8'),('All','*.*')]);
        if not p:return
        def read():
            x=Path(p); return lib.import_zip(x) if x.suffix.lower()=='.zip' else [(x.stem,lib.read_rows(x.read_bytes()) if x.suffix.lower()=='.csv' else lib.m3u(x))]
        self.job(read,lambda r:self.merged({},r))
    def new_list(self):
        n=simpledialog.askstring('Yeni liste','Liste adı:',parent=self.root)
        if n and n.strip() and n.strip() not in self.lists:self.lists[n.strip()]=[];self.view='list:'+n.strip();self.save();self.refresh_side();self.refresh()
    def menu_text(self,tr,en):
        return en if self.lang=='en' else tr

    def commit_edits(self):
        self.save()
        self.refresh_side()
        self.refresh()
        self.root.event_generate('<<MaMuLibraryChanged>>',when='tail')

    def rename_list(self):
        if not self.view.startswith('list:'):return
        old=self.view[5:]
        title=self.menu_text('Listeyi yeniden adlandır','Rename playlist')
        new=simpledialog.askstring(title,self.menu_text('Yeni ad','New name'),initialvalue=old,parent=self.root)
        if new is None:return
        new=new.strip()
        if old not in self.lists or new==old:return
        if not new or any(n!=old and n.casefold()==new.casefold() for n in self.lists):
            messagebox.showwarning(title,self.menu_text('Boş olmayan, farklı bir ad gir.','Enter a unique, non-empty name.'),parent=self.root)
            return
        entries=[(new if k==old else k,v) for k,v in self.lists.items()]
        self.lists.clear()
        self.lists.update(entries)
        for mapping in self.data.get('imported_names',{}).values():
            for key,value in mapping.items():
                if value==old:mapping[key]=new
        exclusions=self.data.get('playlist_exclusions',{})
        if old in exclusions:exclusions[new]=exclusions.pop(old)
        if getattr(self,'play_context',None)=='list:'+old:self.play_context='list:'+new;self.checkpoint(False)
        self.view='list:'+new
        self.commit_edits()

    def delete_list(self):
        if not self.view.startswith('list:'):return
        name=self.view[5:]
        if not messagebox.askyesno(self.menu_text('Listeyi sil','Delete playlist'),
            self.menu_text(f'“{name}” silinsin mi? Diğer listeler ve ses dosyaları korunur.',
                         f'Delete “{name}”? Other playlists and audio files are kept.'),
            default='no',parent=self.root):return
        self.lists.pop(name,None)
        self.data.get('playlist_exclusions',{}).pop(name,None)
        for src,mapping in self.data.get('imported_names',{}).items():
            for key in list(mapping):
                if mapping[key]==name:
                    del mapping[key]
                    self.data.setdefault('ignored_sources',{}).setdefault(src,[]).append(key)
        self.view='all'
        self.commit_edits()

    def sync_playlists(self,incoming):
        result=[]
        for src,key,rows in incoming:
            if key in self.data.get('ignored_sources',{}).get(src,[]):continue
            name=ps.playlist_name(self.data,self.lists,src,key)
            skip=set(self.data.get('playlist_exclusions',{}).get(name,[]))
            result.append((name,[(i,t) for i,t in rows if i not in skip]))
        return result

    def show_context_menu(self,e,entries):
        old=getattr(self,'context_menu',None)
        if old is not None:old.destroy()
        menu=self.context_menu=tk.Menu(self.root,tearoff=0,bg=CARD,fg=INK,activebackground=BORDER,activeforeground=INK)
        for entry in entries:
            if entry is None:menu.add_separator()
            else:menu.add_command(label=entry[0],command=entry[1])
        menu.tk_popup(e.x_root,e.y_root)
        return 'break'

    def playlist_context(self,e):
        index=self.side.nearest(e.y)
        box=self.side.bbox(index)
        if not box or not box[1]<=e.y<box[1]+box[3]:return 'break'
        self.side.selection_clear(0,'end')
        self.side.selection_set(index)
        self.side.activate(index)
        self.side.focus_set()
        self.select_side()
        t=self.menu_text
        entries=[(t('Yeni liste','New playlist'),self.new_list)]
        if self.data.get('hidden_rows',{}).get(self.view):
            entries.append((t('Kaldırılanları geri getir','Restore removed tracks'),self.restore_rows))
        if self.view.startswith('list:'):
            entries.extend([(t('Listeyi sırayla oynat','Play playlist in order'),lambda:self.start_collection(False)),
                            (t('Listeyi karıştırarak oynat','Shuffle playlist'),lambda:self.start_collection(True)),
                            None,(t('Yeniden adlandır','Rename'),self.rename_list),
                            (t('Listeyi dışa aktar','Export playlist'),self.export),
                            None,(t('Listeyi sil','Delete playlist'),self.delete_list)])
        return self.show_context_menu(e,entries)

    def add_to_list(self):
        ids=self.selected();
        if not ids:messagebox.showinfo('MaMu',self.tr('Bir şarkı seç'));return
        if not self.lists:
            self.new_list()
            if not self.lists:return
            self.lists[self.view[5:]]=list(dict.fromkeys(ids));self.commit_edits();return
        win=tk.Toplevel(self.root);win.title('Liste seç');win.configure(bg=BG);win.geometry('340x350'); box=tk.Listbox(win,bg=PANEL,fg=INK,selectbackground=BORDER);box.pack(fill='both',expand=True,padx=12,pady=12);[box.insert('end',x) for x in self.lists]
        box.selection_set(0)
        def go():
            s=box.curselection()
            if s:
                n=box.get(s[0])
                if n not in self.lists:return
                skip=self.data.get('playlist_exclusions',{})
                if n in skip:skip[n]=sorted(set(skip[n])-set(ids))
                self.lists[n].extend(i for i in ids if i not in self.lists[n]);self.save();self.refresh();win.destroy()
        self.button(win,'Ekle',go,True).pack(pady=8)
    def remove_title(self):
        t=self.menu_text
        return {'fav':t('Favorilerden kaldır','Remove from favorites'),
                'history':t('Dinleme geçmişinden sil','Remove from history'),
                'all':t('Tüm müziklerden kaldır','Remove from All music'),
                'missing':t('Eksik şarkılardan kaldır','Remove from Missing songs')}.get(self.view,t('Bu listeden sil','Remove from this playlist'))

    def remove_from_list(self):
        ids=set(self.selected())
        if not ids:return
        view=self.view
        msg=self.menu_text(f'{len(ids)} şarkı yalnızca bu görünümden kaldırılsın mı? Ses dosyaları ve diğer listeler korunur.',
                         f'Remove {len(ids)} track(s) from this view only? Files and other playlists are kept.')
        if not messagebox.askyesno(self.remove_title(),msg,parent=self.root,default='no'):return
        if view.startswith('list:'):
            name=view[5:]
            if name not in self.lists:return
            self.lists[name]=[i for i in self.lists[name] if i not in ids]
            skip=self.data.setdefault('playlist_exclusions',{})
            skip[name]=sorted(set(skip.get(name,[]))|ids)
        elif view=='fav':
            self.data['favorites']=[i for i in self.data['favorites'] if i not in ids]
        elif view=='history':
            for i in ids:self.data['history'].pop(i,None)
        else:
            hidden=self.data.setdefault('hidden_rows',{})
            if view=='all':
                paths={os.path.normcase(self.tracks[i]['path']) for i in ids}
                ids.update(i for i,t in self.tracks.items() if t.get('path') and os.path.normcase(t['path']) in paths)
            hidden[view]=sorted(set(hidden.get(view,[]))|ids)
        self.commit_edits()

    def restore_rows(self):
        self.data.get('hidden_rows',{}).pop(self.view,None)
        self.commit_edits()

    def favorite_selected(self):
        ids=self.selected() or ([self.current] if self.current else []); f=self.data['favorites'];
        if not ids:messagebox.showinfo('MaMu',self.tr('Bir şarkı seç'));return
        for i in ids:
            if i in f:f.remove(i)
            else:f.append(i)
        self.save();self.refresh()
    def export(self):
        ids=self.ids(); p=filedialog.asksaveasfilename(defaultextension='.m3u8',filetypes=[('M3U8','*.m3u8')],initialfile=lib.safe(self.view[5:] if self.view.startswith('list:') else 'Violet')+'.m3u8');
        if p: n=lib.export_m3u(p,ids,self.tracks);self.status.set(f'{n} hazır parça dışa aktarıldı · {len(ids)-n} eksik atlandı')
    def copy_to_device(self):
        destination=filedialog.askdirectory(title='USB / phone / local folder')
        if not destination:return
        name=self.view[5:] if self.view.startswith('list:') else 'MaMu'
        ids=list(self.ids());tracks={i:dict(self.tracks[i]) for i in ids if i in self.tracks}
        self.job(lambda:portable_export.copy_playlist(destination,name,ids,tracks),
            lambda r:messagebox.showinfo('MaMu',f"Copied: {r['copied']} | Reused: {r['reused']} | Missing: {r['missing']}\n{r['playlist']}"))
    def browse_folder(self,folder=None):
        try:
            if folder is None:
                folder=Path.home()/'Music'
                folder.mkdir(parents=True,exist_ok=True)
            if not folder.is_dir():raise FileNotFoundError(str(folder))
            if os.name=='nt':os.startfile(str(folder.resolve()))
            else:messagebox.showinfo('MaMu',str(folder))
        except OSError as exc:messagebox.showerror('MaMu',str(exc))
    def reveal_file(self,target):
        import subprocess
        if not target or not Path(target).is_file():
            messagebox.showinfo('MaMu',self.menu_text('Dosya bulunamadı. İndirme tamamlanmamış veya dosya taşınmış olabilir.','File unavailable. The download may be incomplete or the file moved.'));return
        path=Path(target).resolve()
        if os.name=='nt':
            try:subprocess.Popen(['explorer.exe','/select,',str(path)]);return
            except OSError:pass
        self.browse_folder(path.parent)
    def start_collection(self, shuffle=None, selected=None):
        # Snapshot the selected collection, not the search result or global library.
        q=[x for x in self.ids(search=False) if self.exists(self.tracks[x])]
        if selected is not None and selected not in q:
            self.status.set(self.tr('Ses dosyası eksik. Kaynaklar veya yerel eşleştirme kullan.'));return False
        if not q:
            self.status.set(self.menu_text('Bu listede oynatılabilir şarkı yok.','No playable tracks in this collection.'));return False
        if shuffle is not None:self.shuffle.set(shuffle)
        self.data['shuffle']=bool(self.shuffle.get())
        self.play_context=self.view;self.playqueue=q
        self.qpos=q.index(selected) if selected is not None else (random.randrange(len(q)) if self.shuffle.get() else 0)
        self.reset_order();self.paint_modes();self.load(q[self.qpos]);return True
    def play_selected(self):
        ids=self.selected()
        if ids:self.start_collection(selected=ids[0])
    def update_cover(self,path):
        self.cover_image=None
        try:
            from PIL import ImageTk
            im=ps.thumbnail(path)
            if im:self.cover_image=ImageTk.PhotoImage(im)
        except Exception:pass
        self.cover_label.configure(image=self.cover_image or '',text='' if self.cover_image else '✧')
    def save_position(self):
        self.checkpoint(False)
        r=self.data.get('resume',{})
        if r.get('id'):
            lib.save(self.state.with_name('position.json'),{'id':r['id'],'position':r['position']})
    def restore_last(self):
        try:
            path=self.state.with_name('position.json')
            if path.stat().st_mtime_ns>self.state.stat().st_mtime_ns:
                r=json.loads(path.read_text(encoding='utf8'))
                if r['id']==self.data.get('resume',{}).get('id') and isinstance(r['position'],(int,float)):
                    self.data['resume']['position']=r['position']
        except (OSError,ValueError,KeyError,TypeError):pass
        i,pos=ps.resume_info(self.data,self.tracks)
        if not i:return
        self.current=i;self.restore_pos=pos;t=self.tracks[i];self.now.set(t['title']);self.artist.set(t['artist']);self.clock.set(lib.fmt(pos)+' / '+lib.fmt(t.get('sec')));self.seek.configure(to=max(1,t.get('sec',0),pos));self.pos.set(pos);self.update_cover(t['path']);self.mark_playing()
        q=[x for x in self.data.get('resume',{}).get('queue',[]) if x in self.tracks and self.exists(self.tracks[x])]
        self.playqueue=q if i in q else [i];self.qpos=self.playqueue.index(i)
        r=self.data.get('resume',{});self.play_context=r.get('context')
        self.reset_order()
        order=r.get('order');cursor=r.get('cursor')
        if (isinstance(order,list) and all(type(x) is int for x in order) and
                sorted(order)==list(range(len(self.playqueue))) and type(cursor) is int and
                0<=cursor<len(order) and self.playqueue[order[cursor]]==i and self.playqueue==r.get('queue')):
            self.order=order;self.cursor=cursor;self.qpos=order[cursor]
    def checkpoint(self,write=True):
        if self.current:
            try:p=self.audio.position() if self.audio.opened else self.restore_pos
            except Exception:p=self.pos.get()
            self.data['resume']={'id':self.current,'position':p,'queue':self.playqueue,'context':self.play_context,'order':self.order,'cursor':self.cursor}
        if write:self.save()
    def load(self,i,pos=0):
        t=self.tracks[i]
        try:
            self.audio.load(t['path']);self.audio.set_volume(0 if self.muted else self.volume.get());pos=min(max(0,pos),max(0,self.audio.length-.1));self.audio.play(pos if pos else None);self.playing=True;self.current=i;self.restore_pos=0;self.seek.configure(to=max(1,self.audio.length));self.pos.set(pos);self.now.set(t['title']);self.artist.set(t['artist'] or 'Local music');self.playbutton.configure(text=self.tr('Ⅱ  Duraklat'));self.data['history'][i]=self.data['history'].get(i,0)+1;self.update_cover(t['path']);self.checkpoint();self.status.set(self.tr('Çalıyor · Çevrimdışı'));self.mark_playing()
        except Exception as e:self.playing=False;self.playbutton.configure(text=self.tr('▶  Oynat'));self.status.set(self.tr('Oynatılamadı: ')+str(e));messagebox.showerror(self.tr('Ses motoru'),self.tr('Windows ses çıkışını ve FFmpeg kurulumunu kontrol et.')+'\n'+str(e))
    def toggle(self):
        if self.current and self.audio.opened:
            try:
                if self.playing:self.audio.pause();self.playing=False;self.playbutton.configure(text=self.tr('▶  Oynat'))
                else:self.audio.play();self.playing=True;self.playbutton.configure(text=self.tr('Ⅱ  Duraklat'))
                self.checkpoint()
            except Exception as e:self.status.set(str(e))
        elif self.current and self.exists(self.tracks[self.current]):self.load(self.current,self.restore_pos)
        elif self.selected():self.play_selected()
        else:
            self.start_collection()
    def stop(self):self.audio.stop();self.playing=False;self.restore_pos=0;self.pos.set(0);self.playbutton.configure(text=self.tr('▶  Oynat'));self.checkpoint()
    def paint_modes(self):
        en=self.lang=='en'
        labels={'off':('Tekrar kapalı','Repeat off'),'one':('Tek şarkı','Repeat one'),'all':('Listeyi tekrarla','Repeat list')}
        self.shuffle_btn.configure(text=('✓ ' if self.shuffle.get() else '')+('Shuffle' if en else 'Karıştır'))
        self.repeat_btn.configure(text='↻ '+labels[self.repeat.get()][en])
        self.order_play_btn.configure(text='▶ '+('Play in order' if en else 'Sırayla oynat'))
        self.shuffle_play_btn.configure(text='⤨ '+('Shuffle list' if en else 'Listeyi karıştır'))
    def reset_order(self):
        self.order=list(range(len(self.playqueue)))
        self.cursor=0
        if not self.order:return
        self.qpos=max(0,min(self.qpos,len(self.order)-1));self.cursor=self.qpos
        if self.shuffle.get():
            self.order.remove(self.qpos);random.shuffle(self.order)
            self.order.insert(0,self.qpos);self.cursor=0
    def flip_shuffle(self):
        # A newly selected playlist must not shuffle the previous library queue.
        if getattr(self,'view','all').startswith('list:') and getattr(self,'play_context',None)!=self.view:
            self.start_collection(True);return
        self.shuffle.set(not self.shuffle.get());self.apply_shuffle()
    def apply_shuffle(self):
        self.reset_order();self.paint_modes();self.data['shuffle']=self.shuffle.get()
        if self.data.get('resume',{}).get('id')==self.current and hasattr(self,'audio'):self.checkpoint()
        else:self.save()
    def cycle_repeat(self):
        value={'off':'all','all':'one','one':'off'}[self.repeat.get()]
        self.repeat.set(value);self.data['repeat_mode']=value;self.paint_modes();self.save()
    def advance(self,d,auto=False):
        n=len(self.playqueue)
        if not n:return
        if auto and self.repeat.get()=='one' and self.current in self.tracks and self.exists(self.tracks[self.current]):
            self.load(self.current);return
        if len(self.order)!=n or not 0<=self.cursor<n or self.order[self.cursor]!=self.qpos:self.reset_order()
        for _ in range(n):
            new=self.cursor+d
            if new>=n:
                if auto and self.repeat.get()!='all':
                    self.stop();return
                if self.shuffle.get() and n>1:
                    last=self.playqueue[self.order[-1]]
                    random.shuffle(self.order)
                    if self.playqueue[self.order[0]]==last:
                        other=next((k for k,i in enumerate(self.order) if self.playqueue[i]!=last),0)
                        self.order[0],self.order[other]=self.order[other],self.order[0]
            self.cursor=new%n;self.qpos=self.order[self.cursor]
            i=self.playqueue[self.qpos]
            if i in self.tracks and self.exists(self.tracks[i]):
                self.load(i);return
        self.stop()
    def seek_release(self,e):
        self.drag=False
        try:
            if self.audio.opened:self.audio.seek(self.pos.get(),self.playing)
            elif self.current:self.restore_pos=self.pos.get()
            self.checkpoint()
        except Exception as e:self.status.set(str(e))
    def set_vol(self,v):
        value=ps.volume(v);self.voltext.set(f'{value:.1f}%');
        try:self.audio.set_volume(0 if self.muted else value)
        except Exception:pass
    def change_vol(self,delta):
        self.volume.set(ps.volume(self.volume.get()+delta));self.set_vol(self.volume.get());self.save()
    def toggle_mute(self):
        self.muted=not self.muted;self.mutebutton.configure(text='🔇' if self.muted else '♪');self.set_vol(self.volume.get());self.save()
    def space(self,e):
        if isinstance(self.root.focus_get(),(tk.Entry,tk.Text,ttk.Entry,tk.Button,ttk.Button,ttk.Checkbutton)):return
        self.toggle();return 'break'
    def function_key(self,event,action):
        if event.state & 0x2000d:return
        if 200+action not in self.media.ids:self.media_action(100+action)
        return 'break'
    def media_action(self,k):
        if k>=200:k-=100
        actions={1:self.toggle,2:self.stop,3:lambda:self.advance(1),4:lambda:self.advance(-1),5:self.toggle_mute,6:lambda:self.change_vol(-2),7:lambda:self.change_vol(2),8:self.raise_player}
        if k>=100:
            k-=100
            if k in (6,7):self.change_vol(-5 if k==6 else 5);return
        if k in actions:actions[k]()
    def raise_player(self):self.root.deiconify();self.root.lift()
    def enable_media_if_saved(self):
        try:
            keys=dict(wi.MediaKeys.KEYS) if self.data.get('media_keys') else {}
            labels={k:'Medya '+str(k) for k in keys}
            if self.data.get('global_shortcuts',False):
                values=wi.configured_shortcuts(self.data)
                keys.update({100+k:v for k,v in wi.parse_shortcuts(values).items()})
                labels.update({100+int(k):v for k,v in values.items()})
            if self.data.get('global_function_keys'):
                keys.update(wi.function_keys())
                labels.update({200+k:f'F{i}' for i,k in enumerate(wi.FUNCTION_ACTIONS,1)})
            if keys:count=self.media.enable(keys)
            else:self.media.close();count=0
            self.shortcut_error=', '.join(labels[k] for k in keys if k not in self.media.ids)
            if self.shortcut_error:
                self.status.set(self.menu_text('Kullanılamıyor: ','Unavailable: ')+self.shortcut_error)
            elif keys:self.status.set(self.menu_text('Kısayollar etkin','Shortcuts enabled'))
            else:self.status.set(self.menu_text('Kısayollar kapalı','Shortcuts disabled'))
            return count,len(keys)
        except Exception as e:
            self.shortcut_error=str(e)
            self.status.set(self.shortcut_error)
            return 0,1
    def media_settings(self):
        w=tk.Toplevel(self.root);w.title('Shortcuts / Kısayollar')
        enabled=tk.BooleanVar(value=self.data.get('global_shortcuts',False));media=tk.BooleanVar(value=self.data.get('media_keys',False))
        t=self.menu_text
        plain=tk.BooleanVar(value=self.data.get('global_function_keys',False))
        ttk.Label(w,text=t('MaMu öndeyken F1–F8 doğrudan çalışır. Fn tuşunun işlevi klavyeye bağlıdır.',
                           'F1–F8 work in the player. Fn behavior depends on your keyboard.'),wraplength=390).pack(anchor='w',padx=12,pady=6)
        ttk.Checkbutton(w,text=t('F1–F8 diğer uygulamalarda da MaMu’yu yönetsin','Use F1–F8 globally for MaMu'),variable=plain).pack(anchor='w',padx=12)
        ttk.Label(w,text=t('Bu seçenek F5 ile yenileme gibi diğer işlevleri engeller.','Overrides other actions such as F5 to refresh.'),wraplength=390).pack(anchor='w',padx=12)
        ttk.Checkbutton(w,text=t('Aşağıdaki özel kısayolları her yerde kullan','Use the custom shortcuts below globally'),variable=enabled).pack(anchor='w',padx=12,pady=5)
        ttk.Checkbutton(w,text='Fn / Media keys / Medya tuşları',variable=media).pack(anchor='w',padx=12)
        values=wi.configured_shortcuts(self.data); fields={}
        for k,label in [(8,'Show / Aç'),(6,'Volume down / Ses azalt'),(7,'Volume up / Ses artır'),(5,'Mute / Sessiz'),(4,'Previous / Önceki'),(3,'Next / Sonraki'),(1,'Play / Pause'),(2,'Stop / Durdur')]:
            row=ttk.Frame(w);row.pack(fill='x',padx=12,pady=3);ttk.Label(row,text=f'F{wi.FUNCTION_ACTIONS.index(k)+1}  {label}').pack(side='left');v=tk.StringVar(value=values.get(str(k),values.get(k,wi.DEFAULT_SHORTCUTS[k])));fields[k]=v;ttk.Entry(row,textvariable=v,width=22).pack(side='right')
        def reset():
            plain.set(False);media.set(False)
            for k,v in fields.items():v.set(wi.DEFAULT_SHORTCUTS[k])
        def apply():
            new={str(k):v.get() for k,v in fields.items()}
            try:wi.parse_shortcuts(new)
            except ValueError as e:messagebox.showerror('MaMu',str(e),parent=w);return
            self.data.update(shortcuts=new,global_shortcuts=enabled.get(),media_keys=media.get(),global_function_keys=plain.get());self.save();count,total=self.enable_media_if_saved()
            if count!=total:
                messagebox.showwarning('MaMu',self.menu_text('Kaydedilemeyen tuşlar: ','Unavailable keys: ')+self.shortcut_error+self.menu_text('\nBaşka bir kombinasyon seç.','\nChoose another shortcut.'),parent=w)
                return
            w.destroy()
        ttk.Button(w,text='Defaults / Varsayılan',command=reset).pack(pady=5);ttk.Button(w,text='Save / Kaydet',command=apply).pack(pady=5)
    def offer_registration(self):
        if getattr(self,'installing_tools',False) or self.root.grab_current():return
        if os.name!='nt' or self.data.get('registration18') or not self.root.winfo_viewable():return
        if messagebox.askyesno('MaMu',self.tr('MaMu Windows varsayılan uygulamalar listesine eklensin mi? Açılan ayarlarda ses dosyaları için MaMu’yu seçebilirsin.'),parent=self.root):
            self.default_player()
        else:self.data['registration18']='later';self.save()
    def default_player(self):
        try:
            wi.settings()
            self.data['registration18']='registered';self.save()
        except Exception as e:messagebox.showerror('MaMu',str(e))
    def open_external(self,paths):
        self.raise_player();tracks={}
        for raw in paths:
            p=Path(raw)
            if p.is_file() and p.suffix.lower() in lib.EXTS:tracks[lib.path_id(p)]=lib.track(p)
        if tracks:
            self.tracks.update(tracks);self.play_context=None;self.playqueue=list(tracks);self.qpos=0;self.reset_order();self.load(self.playqueue[0]);self.refresh()
    def imported(self,source,rows):
        out=[]
        for n,r in rows:
            ids=[i for i,t in r]
            base=re.sub(r' \([0-9]+\)$','',n)
            mapping=self.data.get('imported_names',{}).get(source,{})
            existing=mapping.get(base,base)
            if base!=n and self.lists.get(existing)==ids:n=base
            ignored=self.data.get('ignored_sources',{}).get(source,[])
            if n in ignored:ignored.remove(n)
            target=ps.playlist_name(self.data,self.lists,source,n)
            self.data.get('playlist_exclusions',{}).pop(target,None)
            out.append((target,r))
        return out
    def timer(self):
        m=simpledialog.askinteger('Uyku zamanlayıcısı','Kaç dakika sonra dursun? (0 = iptal)',minvalue=0,maxvalue=1440,parent=self.root)
        if m is not None:self.sleep_at=time.monotonic()+m*60 if m else None;self.status.set(f'Uyku zamanlayıcısı: {m} dk' if m else 'Zamanlayıcı iptal')
    def toggle_mini(self):
        self.mini=not self.mini
        if self.mini:
            self.normal_geometry=self.root.geometry();self.body.pack_forget();self.deck.pack_forget();self.footer.pack_forget();self.layout_key=None;self.mini_panel.pack(fill='both',expand=True,padx=12,pady=8);self.root.minsize(300,135);self.root.geometry('350x150');self.root.attributes('-topmost',not self.eco.get())
        else:
            self.mini_panel.pack_forget();self.root.minsize(min(380,self.initial_size[0]),min(390,self.initial_size[1]))
            w,h=map(int,re.match(r'(\d+)x(\d+)',self.normal_geometry).groups())
            self.arrange(w,h);self.root.geometry(self.normal_geometry);self.root.attributes('-topmost',False)
    def context(self,e):
        item=self.table.identify_row(e.y)
        if item not in self.rowids or self.table.identify_region(e.x,e.y) not in ('cell','tree'):return 'break'
        if item not in self.table.selection():self.table.selection_set(item)
        self.table.focus(item)
        self.table.focus_set()
        t=self.menu_text
        entries=[(self.tr('Oynat'),self.play_selected),
                 (self.tr('Favori değiştir'),self.favorite_selected),(self.tr('Listeye ekle'),self.add_to_list),
                 (self.tr('Dosya konumu'),self.open_location),(self.tr('Yerel dosyayla eşleştir'),self.manual_match),
                 None,(self.remove_title(),self.remove_from_list)]
        return self.show_context_menu(e,entries)
    def open_location(self):
        ids=self.selected();
        if ids:self.reveal_file(self.tracks[ids[0]].get('path'))
    def manual_match(self):
        ids=self.selected();
        if len(ids)!=1:messagebox.showinfo('MaMu',self.menu_text('Eşleştirmek için tek şarkı seç.','Select exactly one song to match.'));return
        p=filedialog.askopenfilename(filetypes=[('Audio',' '.join('*'+e for e in sorted(lib.EXTS)))])
        if p and Path(p).suffix.lower() in lib.EXTS:self.tracks[ids[0]]['path']=str(Path(p).resolve());lib.match_all(self.tracks);self.save();self.refresh()
    def local_settings(self):
        w=tk.Toplevel(self.root);w.title(self.tr('Yerel müzik ayarları'));w.configure(bg=BG);w.geometry('470x330')
        self.label(w,'Otomatik yerel kütüphane',size=16,bold=True).pack(padx=12,pady=12)
        self.label(w,'Yalnızca Windows kullanıcı hesabının Müzikler ve İndirilenler klasörleri otomatik taranır. Dosyalar taşınmaz, silinmez veya yüklenmez.',color=MUTED,wraplength=430,justify='left').pack(padx=12,pady=5)
        flag=tk.BooleanVar(value=self.data.get('auto_local',False))
        def change():
            self.data['auto_local']=bool(flag.get());self.data['auto_local_checked']=0;self.save()
            if flag.get():self.sync_check(manual=True)
        ttk.Checkbutton(w,text=self.tr('Yerel müzikleri otomatik ekle'),variable=flag,command=change).pack(anchor='w',padx=16,pady=8)
        for p in local_music.folders():self.label(w,str(p),size=9,wraplength=430,anchor='w').pack(fill='x',padx=16)
        self.button(w,'Şimdi güncelle',lambda:self.sync_check(manual=True),True).pack(pady=6)
        self.button(w,'+ Klasör',self.add_folder).pack(pady=3)
    def sync_settings(self):
        w=tk.Toplevel(self.root);w.title('Otomatik eşzamanlama');w.configure(bg=BG);w.geometry('590x390');self.label(w,'Akıllı kütüphane',size=18,bold=True).pack(pady=12);self.label(w,'Yerel dosyaları ve dışa aktardığın liste dosyalarını takip et.',color=MUTED,wraplength=550).pack(pady=6)
        box=tk.Listbox(w,bg=PANEL,fg=INK,selectbackground=BORDER);box.pack(fill='both',expand=True,padx=15,pady=8)
        def refresh():
            box.delete(0,'end');[box.insert('end',x) for x in list(self.data['watch'])+list(self.data['watch_list'])]
        def folder():
            p=filedialog.askdirectory(parent=w)
            if p:self.data['watch'][p]=0;self.save();refresh();self.sync_check(manual=True)
        def file():
            p=filedialog.askopenfilename(parent=w,filetypes=[('Playlist','*.zip *.csv *.m3u *.m3u8')])
            if not p:return
            x=Path(p)
            if x.suffix.lower()=='.zip':
                try:names=[n for n,_ in lib.import_zip(x)]
                except Exception as e:messagebox.showerror('MaMu',str(e));return
                picker=tk.Toplevel(w);picker.title('İzlenecek listeleri seç');picker.configure(bg=BG);picker.geometry('440x440');lb=tk.Listbox(picker,bg=PANEL,fg=INK,selectmode='multiple',exportselection=False,selectbackground=BORDER);lb.pack(fill='both',expand=True,padx=10,pady=10)
                for n in names:lb.insert('end',n)
                previous=self.data['watch_list'].get(p,{}).get('names',names)
                for i,n in enumerate(names):
                    if n in previous:lb.selection_set(i)
                def confirm():
                    chosen=[names[i] for i in lb.curselection()]
                    if not chosen:return
                    self.data['watch_list'][p]={'stamp':0,'names':chosen};self.save();refresh();picker.destroy();self.sync_check(manual=True)
                self.button(picker,'Seçimi kaydet',confirm,True).pack(pady=8)
            else:self.data['watch_list'][p]={'stamp':0};self.save();refresh();self.sync_check(manual=True)
        def remove():
            if box.curselection():
                p=box.get(box.curselection()[0]);self.data['watch'].pop(p,None);self.data['watch_list'].pop(p,None);self.save();refresh()
        bar=self.frame(w);bar.pack(pady=6)
        for n,f in [('Klasör izle',folder),('Liste dosyası izle',file),('İzlemeyi kaldır',remove),('Şimdi güncelle',lambda:self.sync_check(manual=True))]:self.button(bar,n,f).pack(side='left',padx=2)
        refresh()
    def sync_check(self,manual=False):
        if not manual:self.root.after(60000,self.sync_check)
        if self.busy or (self.eco.get() and not manual):return
        now=time.time(); automatic=local_music.auto_due(self.data,now,manual); folders={p:v for p,v in self.data['watch'].items() if manual or now-v>=60};
        if automatic:folders.update({str(p):0 for p in local_music.folders() if str(p) not in folders});
        files={p:dict(v) for p,v in self.data['watch_list'].items() if manual or now-v.get('checked',0)>=86400}
        if not folders and not files:
            if automatic:self.data['auto_local_checked']=now;self.save()
            return
        def read():
            tracks={};incoming=[];stamps={};updated=[]
            for p in folders:
                if Path(p).is_dir():tracks.update(lib.scan(p,self.scan_cache,stop=lambda:self.eco_value and not manual));updated.append(p)
                if self.eco_value and not manual:return {},[],{},[]
            for p,v in files.items():
                x=Path(p)
                if not x.is_file():continue
                stamp=x.stat().st_mtime_ns
                if stamp!=v.get('stamp'):
                    rows=accounts.read_source(x,v['source']) if v.get('source') else (lib.import_zip(x) if x.suffix.lower()=='.zip' else [(x.stem,lib.read_rows(x.read_bytes()) if x.suffix.lower()=='.csv' else lib.m3u(x))])
                    incoming.extend((v.get('source') or 'local',n,r) for n,r in rows if 'names' not in v or n in v['names'])
                stamps[p]={**v,'stamp':stamp,'checked':now}
            return tracks,incoming,stamps,updated
        def done(result):
            tracks,incoming,stamps,updated=result
            incoming=self.sync_playlists(incoming)
            if automatic and not (self.eco_value and not manual):self.data['auto_local_checked']=now
            for p in updated:
                if p in self.data['watch']:self.data['watch'][p]=now
            for p,v in stamps.items():
                if p in self.data['watch_list']:self.data['watch_list'][p]=v
            if incoming or any(k not in self.tracks or self.tracks[k]!=v for k,v in tracks.items()):self.merged(tracks,incoming)
            else:self.save()
        self.job(read,done)
    def tick(self):
        if self.instance:
            for paths in self.instance.requests():self.open_external(paths)
        if time.monotonic()-self.last_checkpoint>=15 and self.current and self.playing:
            self.last_checkpoint=time.monotonic();self.save_position()
        try:
            while True:
                done,result,error=self.events.get_nowait();self.busy=False
                if error:self.status.set('Hata: '+error);messagebox.showerror('MaMu',error)
                else:
                    try:done(result)
                    except Exception as e:self.status.set('Hata: '+str(e));messagebox.showerror('MaMu',str(e))
        except queue.Empty:pass
        try:
            if self.audio.opened and (self.playing or not self.drag):
                p=self.audio.position();length=self.audio.length
                if not self.drag:self.pos.set(p)
                self.clock.set(lib.fmt(p)+' / '+lib.fmt(length))
                if self.playing and self.audio.mode()=='stopped' and length>0:self.advance(1,True)
            if self.sleep_at and time.monotonic()>=self.sleep_at:self.stop();self.sleep_at=None;self.status.set('Uyku zamanlayıcısı tamamlandı')
        except Exception as e:self.status.set(str(e))
        self.root.after(2000 if self.eco.get() or self.root.state()=='iconic' else 500,self.tick)
    def close(self):
        if self.busy and not messagebox.askyesno('MaMu','Arşiv işlemi devam ediyor. Çıkılsın mı?'):
            return
        self.checkpoint(False)
        try:self.media.close()
        except RuntimeError:pass
        self.audio.close();self.save()
        self.root.destroy()
def main():
    instance=Instance(APP)
    if not instance.acquire(sys.argv[1:]):return
    try:
        root=tk.Tk();root.withdraw()
        if not permissions_ui.review(root,STATE):
            root.destroy();return
        root.deiconify();player=Player(root);player.instance=instance
        if sys.argv[1:]:root.after(300,lambda:player.open_external(sys.argv[1:]))
        root.mainloop()
    finally:instance.close()
if __name__=='__main__':
    try:main()
    except Exception:
        APP.mkdir(parents=True,exist_ok=True);(APP/'error.log').write_text(traceback.format_exc(),encoding='utf8');raise
