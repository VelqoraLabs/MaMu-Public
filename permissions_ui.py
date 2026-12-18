import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json
import library,updater
ROOT=Path(__file__).resolve().parent
def document(root,name):
    w=tk.Toplevel(root);w.title(name);w.geometry('650x490')
    t=ScrolledText(w,wrap='word',font=('Segoe UI',11),padx=14,pady=12)
    t.pack(fill='both',expand=True);t.insert('1.0',(ROOT/name).read_text(encoding='utf8'));t.configure(state='disabled')
    ttk.Button(w,text='Kapat',command=w.destroy).pack(pady=6)
    w.transient(root);w.grab_set();w.wait_window()
    if root.winfo_exists():root.grab_set() if getattr(root,'is_notice',False) else None
def preferences(data,auto,scan,keys,revision):
    data.update(auto_update=bool(auto),auto_local=bool(scan),global_shortcuts=bool(keys),privacy_notice_seen=True,
                terms_accepted=revision,terms_time=datetime.now(timezone.utc).isoformat())
def review(root,state):
    data=json.loads(state.read_text(encoding='utf8')) if state.exists() else {}
    revision=hashlib.sha256((ROOT/'TERMS.md').read_bytes()+b'\0'+(ROOT/'PRIVACY.md').read_bytes()).hexdigest()
    if data.get('terms_accepted')==revision:return True
    w=tk.Toplevel(root);w.is_notice=True;w.title('MaMu • İlk açılış ve izinler');w.resizable(False,False)
    box=ttk.Frame(w,padding=18);box.pack()
    w.logo=tk.PhotoImage(file=str(ROOT/'assets'/'mamu.png')).subsample(12,12)
    w.iconphoto(False,w.logo)
    ttk.Label(box,image=w.logo,compound='left',text=' MaMu '+updater.VERSION,font=('Segoe UI',16,'bold')).pack(anchor='w')
    ttk.Label(box,text='Müzik dinlemek için hesap gerekmez. Bu sürümde sosyal bağlantı yoktur.\nAşağıdaki tercihleri daha sonra menüden değiştirebilirsin.',wraplength=485).pack(anchor='w',pady=8)
    for name,title in [('PRIVACY.md','Gizlilik ve aydınlatma metnini oku'),('TERMS.md','Kullanım koşullarını oku')]:
        ttk.Button(box,text=title,command=lambda n=name:document(w,n)).pack(fill='x',pady=3)
    auto=tk.BooleanVar(w,value=False);scan=tk.BooleanVar(w,value=data.get('auto_local',False));keys=tk.BooleanVar(w,value=data.get('global_shortcuts',False));accept=tk.BooleanVar(w,value=False)
    for var,label in [(scan,'Müzikler ve İndirilenler klasörlerini otomatik tara'),(keys,'MaMu açıkken genel klavye kısayollarını etkinleştir')]:
        ttk.Checkbutton(box,text=label,variable=var).pack(anchor='w',pady=5)
    ttk.Label(box,text='Bu kaynak önizlemesi otomatik güncelleme veya sosyal sunucu bağlantısı kullanmaz.',wraplength=460).pack(anchor='w')
    result=[]
    def save():
        if not accept.get():return
        preferences(data,auto.get(),scan.get(),keys.get(),revision)
        library.save(state,data);result.append(True);w.destroy()
    ttk.Checkbutton(box,text='Kullanım koşullarını kabul ediyorum',variable=accept,command=lambda:go.configure(state='normal' if accept.get() else 'disabled')).pack(anchor='w',pady=12)
    go=ttk.Button(box,text='Tercihlerimi kaydet ve aç',command=save,state='disabled');go.pack(fill='x')
    ttk.Button(box,text='Çıkış',command=w.destroy).pack(fill='x',pady=4)
    w.grab_set();w.wait_window();return bool(result)
