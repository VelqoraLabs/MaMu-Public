"""Live Tk and ttk palettes. Keep existing windows, bindings and playback."""
import tkinter as tk
from tkinter import ttk
ORIGINAL='#100b19 #181320 #241b30 #30243e #49365e #573380 #68478e #8355ae #8457ba #9266d9 #a08eae #a67be7 #b4a3c9 #b782ed #c6a0ff #dec0ff #e1baff #e4c8ff #e5c8ff #ebcaff #f0e8fb #f6dfff'.split()
NAVY='#030916 #071225 #0d1d35 #152b49 #204670 #235386 #275489 #396499 #3679ad #4d93ca #95a9c6 #4da2ea #b2c7e0 #62b0ef #82ccff #b3dfff #99d8ff #b6e1ff #b9e4ff #c0e8ff #ebf5ff #e3f4ff'.split()
def palette(name):
    return dict(zip(ORIGINAL+NAVY,(NAVY if name=='navy' else ORIGINAL)*2))
class Appearance:
    def __init__(self,player):
        self.player=player
        self.apply(player.data.get('theme','violet'))
        player.root.bind_all('<Map>',self.mapped,add='+')
    def mapped(self,event):
        if isinstance(event.widget,tk.Misc):self.paint(event.widget)
    def paint(self,w):
        c=self.colors
        if isinstance(w,ttk.Widget):return
        try:
            options=w.keys();updates={}
            for opt in ('background','foreground','activebackground','activeforeground','insertbackground','selectbackground','selectforeground','highlightbackground'):
                if opt in options:
                    v=str(w.cget(opt)).lower()
                    if v in c and v!=c[v]:updates[opt]=c[v]
            if isinstance(w,tk.Toplevel):updates['background']=c['#181320']
            if isinstance(w,tk.Listbox):updates.update(background=c['#241b30'],foreground=c['#f0e8fb'],selectbackground=c['#68478e'],selectforeground=c['#f0e8fb'])
            if updates:w.configure(**updates)
            if isinstance(w,tk.Canvas):
                for i in w.find_all():
                    for prop in ('fill','outline'):
                        if prop not in w.itemconfigure(i):continue
                        v=w.itemcget(i,prop).lower()
                        if v in c:w.itemconfigure(i,**{prop:c[v]})
            if isinstance(w,tk.Menu) and w.index('end') is not None:
                for i in range(w.index('end')+1):
                    if w.type(i)!='separator':w.entryconfigure(i,background=c['#30243e'],foreground=c['#f0e8fb'],activebackground=c['#68478e'],activeforeground=c['#f0e8fb'])
        except tk.TclError:pass
    def apply(self,name):
        self.colors=c=palette(name)
        bg,panel,card,fg,accent,sel=[c[v] for v in ('#181320','#241b30','#30243e','#f0e8fb','#c6a0ff','#68478e')]
        st=ttk.Style(self.player.root)
        st.configure('.',background=bg,foreground=fg)
        st.configure('Treeview',background=panel,fieldbackground=panel,foreground=fg)
        st.map('Treeview',background=[('selected',sel)],foreground=[('selected',fg)])
        st.configure('Treeview.Heading',background=card,foreground=fg)
        st.map('Treeview.Heading',background=[('active',sel)])
        for cls in ['TButton','TCheckbutton','TRadiobutton','TMenubutton']:
            st.configure(cls,background=card if cls=='TButton' else bg,foreground=fg)
            st.map(cls,background=[('pressed',sel),('active',sel)],foreground=[('disabled',c['#a08eae']),('active',fg)])
        st.configure('TEntry',fieldbackground=panel,foreground=fg,insertcolor=fg,selectbackground=sel,selectforeground=fg)
        st.configure('Vertical.TScrollbar',background=card,troughcolor=panel,arrowcolor=fg,bordercolor=panel)
        st.configure('Horizontal.TScale',background=accent,troughcolor=sel)
        st.configure('Horizontal.TProgressbar',background=accent,troughcolor=card)
        self.player.table.tag_configure('missing',foreground=c['#a08eae'])
        self.player.table.tag_configure('playing',foreground=accent)
        def walk(w):
            self.paint(w)
            for child in w.winfo_children():walk(child)
        walk(self.player.root)
    def settings(self):
        p=self.player
        if getattr(self,'window',None) and self.window.winfo_exists():
            self.window.deiconify();self.window.lift();return
        w=self.window=tk.Toplevel(p.root);w.title('MaMu • Ayarlar / Settings');w.resizable(False,False)
        f=ttk.Frame(w,padding=12);f.pack(fill='both',expand=True)
        ttk.Label(f,text='Görünüm / Appearance',font=('Consolas',14,'bold')).pack(anchor='w',pady=(0,8))
        choice=tk.StringVar(w,value=p.data.get('theme','violet'))
        def select():
            p.data['theme']=choice.get();self.apply(choice.get());p.save()
        for key,text in [('violet','Mor / Violet'),('navy','Karanlık • Koyu lacivert / Midnight navy')]:
            ttk.Radiobutton(f,text=text,value=key,variable=choice,command=select).pack(anchor='w',pady=5)
        w.choice=choice
        mode=tk.StringVar(w,value=p.data.get('layout','auto'));w.layout_var=mode
        row=ttk.Frame(f);row.pack(fill='x',pady=5)
        for key,title in [('auto','Otomatik'),('vertical','Dikey'),('horizontal','Yatay')]:
            ttk.Radiobutton(row,text=title,variable=mode,value=key,command=lambda:p.change_layout(mode.get())).pack(side='left',padx=3)
        ttk.Separator(f).pack(fill='x',pady=5)
        ttk.Button(f,text='Windows varsayılan oynatıcı / Default player',command=p.default_player).pack(fill='x',pady=2)
        ttk.Button(f,text='Kısayollar / Shortcuts',command=p.media_settings).pack(fill='x',pady=2)
        ttk.Button(f,text='Dil / Language',command=p.language_dialog).pack(fill='x',pady=2)
        ttk.Button(f,text='Güncellemeler / Updates',command=p.update_settings).pack(fill='x',pady=2)
        ttk.Button(f,text='Gizlilik / Privacy',command=p.privacy_dialog).pack(fill='x',pady=2)
        ttk.Button(f,text='Kapat / Close',command=w.destroy).pack(fill='x',pady=2)
