import os
from pathlib import Path
from collections import deque
from datetime import datetime
from queue import Queue, Empty
import subprocess
import threading
import time
from uuid import uuid4
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from PIL import Image, ImageTk
import studio_backend as b
from release import VERSION
from translations import LANGUAGES, history_status, set_language, tr


BG,PANEL,EDGE,FG,MUTED,ACCENT="#091520","#112434","#234052","#e0edef","#9ab5c2","#69e3ce"


class Studio:
    def __init__(self,root,state=b.STATE):
        self.root,self.state=root,state
        root.title("World Builder Studio")
        self.brand = tk.PhotoImage(file=b.ROOT/"docs/mark.png")
        root.iconphoto(True, self.brand)
        root.geometry("1210x800")
        root.minsize(1000,680)
        root.configure(bg=BG)
        self.theme()
        cfg=b.read_json(state/"settings.json",{})
        self.language=set_language(cfg.get("language", "en"))
        self.cache=tk.StringVar(value=cfg.get("cache",str(b.DEFAULT_CACHE)))
        self.output=tk.StringVar(value=cfg.get("output",str(b.DEFAULT_OUTPUT)))
        self.offline=tk.BooleanVar(value=cfg.get("offline",True))
        self.photos=tk.BooleanVar(value=cfg.get("photos",False))
        self.budget=tk.StringVar(value=str(cfg.get("budget",12)))
        self.stage=tk.StringVar(value=tr('Ready'))
        self.clock=tk.StringVar(value="00:00")
        self.query=tk.StringVar()
        self.jobs=deque()
        self.events=Queue()
        self.requests=Queue(maxsize=1)
        self.cancel=threading.Event()
        self.shutdown=threading.Event()
        self.process=self.active=None
        self.maintenance=self.closing=False
        self.chosen=set()
        self.filtering=False
        self.history=b.read_json(state/"history.json",[])

        self.artifacts={}
        self.build()
        self.search()
        self.query.trace_add("write",lambda *_:self.search())
        self.refresh_history()
        self.scan()
        root.protocol("WM_DELETE_WINDOW",self.close)
        threading.Thread(target=self.monitor,daemon=True).start()
        root.after(100,self.tick)
        root.after(300,self.request_monitor)

    def theme(self):
        s=ttk.Style()
        s.theme_use("clam")
        s.configure(".",background=BG,foreground=FG,bordercolor=EDGE,font=("Segoe UI",10),focuscolor=ACCENT)
        s.configure("TButton",background=PANEL,padding=(12,6))
        s.configure("Action.TButton",background=ACCENT,foreground=BG)
        s.map("TButton",background=[("active",EDGE)],foreground=[("disabled",MUTED)])
        s.configure("TEntry",fieldbackground=PANEL,insertcolor=FG,padding=5)
        s.configure("TCombobox",fieldbackground=PANEL,arrowcolor=ACCENT)
        s.map("TCombobox",fieldbackground=[("readonly",PANEL)],foreground=[("readonly",FG)])
        s.configure("Treeview",background=PANEL,fieldbackground=PANEL,rowheight=27,borderwidth=0)
        s.configure("Treeview.Heading",background=EDGE,foreground=FG,relief="flat")
        s.map("Treeview",background=[("selected","#255158")],foreground=[("selected","#ecfffa")])
        s.configure("TNotebook.Tab",padding=(15,8),background=PANEL)
        s.map("TNotebook.Tab",background=[("selected",EDGE)],foreground=[("selected",ACCENT)])

    def label(self,parent,text="",**kw):
        return ttk.Label(parent,text=text,**kw)

    def table(self,parent,cols,widths,rows,tree=False):
        pane=ttk.Frame(parent)
        pane.pack(fill="both",expand=True,pady=(5,4))
        view=ttk.Treeview(pane,columns=cols,show="tree headings" if tree else "headings",height=rows,
                          selectmode="extended" if tree else "browse")
        if tree:
            view.heading("#0",text=tr('Country'))
            view.column("#0",width=216)
        for name,width in zip(cols,widths):
            view.heading(name,text=name)
            view.column(name,width=width,minwidth=45,stretch=name==cols[-1] and not tree)
        sb=ttk.Scrollbar(pane,command=view.yview)
        view["yscrollcommand"]=sb.set
        view.pack(side="left",fill="both",expand=True)
        sb.pack(side="right",fill="y")
        return view

    def text(self,parent,height):
        panel=ttk.Frame(parent)
        panel.pack(fill="both",expand=True)
        box=tk.Text(panel,height=height,wrap="word",bg=PANEL,fg=FG,font=("Consolas",10),
                    padx=10,pady=8,relief="flat",state="disabled")
        sb=ttk.Scrollbar(panel,command=box.yview)
        box["yscrollcommand"]=sb.set
        box.pack(side="left",fill="both",expand=True)
        sb.pack(side="right",fill="y")
        return box

    @staticmethod
    def show(box,text,append=False):
        box.configure(state="normal")
        if not append:
            box.delete("1.0","end")
        box.insert("end",text)
        if append:
            box.see("end")
        box.configure(state="disabled")

    def switch_language(self, event=None):
        code = list(LANGUAGES)[self.language_box.current()]
        if code == self.language:
            return
        if self.active or self.maintenance:
            self.language_box.set(LANGUAGES[self.language])
            messagebox.showinfo("World Builder Studio",
                tr("Wait for the current task to finish before switching languages."), parent=self.root)
            return
        selected = self.tabs.index("current")
        mode = self.map_mode.current()
        artifact = self.artifacts.get(self.map_choice.get())
        log = self.log.get("1.0", "end-1c")
        settings = b.read_json(self.state/"settings.json", {})
        settings["language"] = code
        try:
            b.save_json(self.state/"settings.json", settings)
        except OSError as error:
            self.language_box.set(LANGUAGES[self.language])
            messagebox.showerror("World Builder Studio", str(error), parent=self.root)
            return
        self.language = set_language(code)
        self.displayed_sources = None
        self.shell.destroy()
        self.stage.set(tr("Ready"))
        self.clock.set("00:00")
        self.build()
        self.search()
        self.queue_view()
        self.refresh_history()
        self.show(self.log, log)
        self.map_mode.current(mode)
        self.scan()
        for label, item in self.artifacts.items():
            if item == artifact:
                self.map_choice.set(label)
                self.load_map()
                break
        self.tabs.select(selected)

    def build(self):
        self.countries = sorted(b.countries(self.language), key=lambda r:r["name"].casefold())
        self.modes={tr('Low'):"low",tr('Medium'):"medium",tr('High'):"high","Ultra":"ultra","Cinematic":"nasa"}
        self.stages={"boundaries and populated places":tr('Boundaries and settlements'),
                "cover and relief":tr('Land cover and elevation'),"bounded photo previews":tr('Satellite imagery and orthophotos'),
                "adaptive country imagery":tr('Country imagery'),"satellite base":tr('Satellite tiles')}
        self.shell=shell=ttk.Frame(self.root,padding=(20,14))
        shell.pack(fill="both",expand=True)
        header=ttk.Frame(shell);header.pack(fill="x",pady=(0,12))
        self.symbol = self.brand.subsample(8)
        tk.Label(header,image=self.symbol,bg=BG).pack(side="left")
        self.label(header,"World Builder Studio",font=("Segoe UI Semibold",22)).pack(side="left",padx=14)
        ttk.Button(header,text=tr("Build demo"),command=self.sample).pack(side="right")
        self.language_box = ttk.Combobox(header, state="readonly", width=10,
                                          values=list(LANGUAGES.values()))
        self.language_box.set(LANGUAGES[self.language])
        self.language_box.pack(side="right", padx=(12, 0))
        self.language_box.bind("<<ComboboxSelected>>", self.switch_language)
        self.label(header,VERSION,foreground=MUTED,font=("Consolas",10)).pack(side="right")
        self.tabs=ttk.Notebook(shell);self.tabs.pack(fill="both",expand=True)
        job,res,maps,history=[ttk.Frame(self.tabs,padding=12) for _ in range(4)]
        for page,title in zip((job,res,maps,history),(tr('Generate'),tr('Resources'),tr('Maps'),tr('History'))):
            self.tabs.add(page,text=title)
        split=ttk.Panedwindow(job,orient="horizontal");split.pack(fill="both",expand=True)
        left=ttk.Frame(split,padding=(0,0,12,0));right=ttk.Frame(split)
        split.add(left,weight=1);split.add(right,weight=3)
        self.label(left,tr('Countries'),font=("Segoe UI Semibold",13)).pack(anchor="w")
        ttk.Entry(left,textvariable=self.query).pack(fill="x",pady=7)
        self.label(left,tr('Search by name or ISO code'),foreground=MUTED).pack(anchor="w")
        self.catalog=self.table(left,("ISO",),(83,),12,tree=True)
        self.catalog.bind("<<TreeviewSelect>>",self.selection)
        self.catalog.bind("<Double-Button-1>",lambda _:self.enqueue())
        self.count=self.label(left,"",foreground=MUTED)
        self.count.pack(anchor="w")
        ttk.Button(left,text=tr('Add to queue'),command=self.enqueue).pack(fill="x",pady=(5,0))
        bar=ttk.Frame(right);bar.pack(fill="x")
        self.label(bar,textvariable=self.stage,foreground=ACCENT,font=("Segoe UI Semibold",13)).pack(side="left")
        self.label(bar,textvariable=self.clock,font=("Consolas",13)).pack(side="right")
        options=ttk.Frame(right);options.pack(fill="x",pady=(7,0))
        ttk.Checkbutton(options,text=tr('Offline'),variable=self.offline).pack(side="left")
        ttk.Checkbutton(options,text=tr('Satellite and aerial imagery'),variable=self.photos).pack(side="left",padx=12)
        self.label(options,tr('Pack limit (MiB)')).pack(side="left")
        ttk.Entry(options,textvariable=self.budget,width=5).pack(side="left",padx=6)
        self.queue_table=self.table(right,("ISO",tr('Status')),(70,440),4)
        actions=ttk.Frame(right);actions.pack(fill="x",pady=6)
        self.run_button=ttk.Button(actions,style="Action.TButton",text=tr('Start queue'),command=self.run)
        self.run_button.pack(side="left")
        self.stop_button=ttk.Button(actions,text=tr('Stop'),command=self.request_stop,state="disabled")
        self.stop_button.pack(side="left",padx=8)
        ttk.Button(actions,text=tr('Clear pending'),command=self.clear_queue).pack(side="right")
        self.log=self.text(right,9)
        for title,var in ((tr('Cache and source data'),self.cache),(tr('Map output folder'),self.output)):
            row=ttk.Frame(res);row.pack(fill="x",pady=5)
            self.label(row,title,width=24).pack(side="left")
            ttk.Entry(row,textvariable=var).pack(side="left",fill="x",expand=True,padx=6)
            ttk.Button(row,text=tr('Choose folder'),command=lambda v=var:self.pick(v)).pack(side="left")
            ttk.Button(row,text=tr('Open'),command=lambda v=var:self.open_path(Path(v.get()))).pack(side="left",padx=(6,0))
        options=ttk.Frame(res);options.pack(fill="x",pady=6)
        self.cache_caption=self.label(options,tr('Cache'))
        self.cache_caption.pack(side="left")
        ttk.Button(options,text=tr('Clear cache…'),command=self.confirm_clear).pack(side="right")
        self.sources=self.table(res,(tr('Status'),tr('Downloaded'),tr('Source')),(110,95,650),12)
        self.sources.bind("<Double-Button-1>",self.copy_source)
        actions=ttk.Frame(maps);actions.pack(fill="x")
        self.map_choice=ttk.Combobox(actions,state="readonly",width=36)
        self.map_choice.pack(side="left")
        self.map_mode=ttk.Combobox(actions,state="readonly",values=list(self.modes),width=16)
        self.map_mode.set(tr('High'));self.map_mode.pack(side="left",padx=7)
        for box in (self.map_choice,self.map_mode):
            box.bind("<<ComboboxSelected>>",lambda _:self.load_map())
        ttk.Button(actions,text=tr('Open folder'),command=self.open_map).pack(side="right")
        ttk.Button(actions,text=tr('Verify SHA-256'),command=self.verify_map).pack(side="right",padx=6)
        ttk.Button(actions,text=tr('Find maps'),command=self.scan).pack(side="right")
        self.picture=self.label(maps,tr('Select a map'),anchor="center")
        self.picture.pack(fill="both",expand=True,pady=8)
        self.map_info=self.text(maps,6)
        self.history_table=self.table(history,(tr('Date'),"ISO",tr('Outcome'),tr('Duration'),tr('Output')),(155,62,115,75,410),10)
        self.history_table.bind("<<TreeviewSelect>>",lambda _:self.history_log())
        tools=ttk.Frame(history)
        tools.pack(fill="x",pady=5)
        ttk.Button(tools,text=tr('Open job folder'),command=self.open_history).pack(side="left")
        ttk.Button(tools,text=tr("Retry in new folder"),command=self.retry).pack(side="left",padx=6)
        self.history_text=self.text(history,8)
        meter=ttk.Frame(shell,padding=(0,10,0,0));meter.pack(fill="x")
        self.metrics=[]
        for i,title in enumerate(("CPU",tr('RAM'),"GPU","VRAM",tr('Sensors'),tr('Network ↓'),tr('Disk R+W'),tr('Storage'))):
            row,col=divmod(i,4)
            cell=ttk.Frame(meter,padding=(0,0,10,4));cell.grid(row=row,column=col,sticky="w")
            self.label(cell,title,foreground=MUTED).pack(side="left",padx=(0,7))
            var=tk.StringVar(value="—")
            self.label(cell,textvariable=var).pack(side="left")
            self.metrics.append(var);meter.columnconfigure(col,weight=1)

    def search(self):
        self.filtering=True
        self.catalog.delete(*self.catalog.get_children())
        query=self.query.get().strip().casefold()
        for row in self.countries:
            code=row["iso"]
            if query not in f'{row["name"]} {code} {row["iso3"]}'.casefold():
                continue
            self.catalog.insert("", "end",iid=code,text=row["name"],values=(f'{code} / {row["iso3"]}',))
        self.catalog.selection_set([code for code in self.catalog.get_children() if code in self.chosen])
        self.root.after_idle(self.end_filter)

    def end_filter(self):
        self.filtering=False
        self.count.configure(text=f"{tr('Selected')} · {len(self.chosen)}")

    def selection(self,_):
        if not self.filtering:
            self.chosen.difference_update(self.catalog.get_children())
            self.chosen.update(self.catalog.selection())
            self.end_filter()

    def enqueue(self):
        excluded=set(self.jobs)|({self.active["code"]} if self.active else set())
        self.jobs.extend(sorted(self.chosen-excluded))
        self.queue_view()

    def queue_view(self):
        self.queue_table.delete(*self.queue_table.get_children())
        if self.active:
            self.queue_table.insert("", "end",values=(self.active["code"],tr('Running')))
        for code in self.jobs:
            self.queue_table.insert("", "end",values=(code,tr('Pending')))

    def clear_queue(self):
        self.jobs.clear();self.queue_view()

    def settings(self):
        return {k:getattr(self,k).get() for k in ("cache","output","offline","photos","budget")} | {"language":self.language}

    def run(self):
        if self.active or self.maintenance or not self.jobs:
            return
        try:
            cfg=self.settings()
            if not cfg["cache"].strip() or not cfg["output"].strip():
                raise ValueError(tr('Choose cache and map folders.'))
            cache,output=[Path(cfg[key]).resolve() for key in ("cache","output")]
            if cache==output or cache in output.parents:
                raise ValueError(tr('Choose a map folder outside the cache.'))
            self.options=(cache,output,cfg["offline"],cfg["photos"],int(cfg["budget"]))
            b.command(self.jobs[0],*self.options)
            b.save_json(self.state/"settings.json",cfg)
            self.cancel.clear()
            self.next_job()
        except (OSError,ValueError) as error:
            messagebox.showerror(tr('Start'),str(error),parent=self.root)

    def sample(self):
        if self.active or self.maintenance or self.jobs:
            messagebox.showinfo("Studio", tr("Finish or clear the queue first."), parent=self.root)
            return
        self.tabs.select(0)
        self.jobs.append("ISLAND")
        self.run()

    def retry(self):
        selected = self.history_table.selection()
        entry = self.history[int(selected[0])] if selected else {}
        cfg = entry.get("settings")
        if self.active or self.maintenance or self.jobs or not cfg:
            messagebox.showinfo("Studio", tr("Select a recent job and clear the queue first."), parent=self.root)
            return
        mode = tr("Offline") if cfg["offline"] else tr("Online")
        summary = f"{entry['code']} · {mode} · {cfg['budget']} MiB\n{cfg['output']}"
        if not messagebox.askyesno(tr("Retry in new folder"),
                tr("Retry with the original settings?") + "\n" + summary, parent=self.root):
            return
        for key in ("cache", "output", "offline", "photos", "budget"):
            getattr(self, key).set(cfg[key])
        self.tabs.select(0)
        self.jobs.append(entry["code"])
        self.run()

    def next_job(self):
        if not self.jobs or self.cancel.is_set():
            self.stage.set(tr('Queue stopped') if self.cancel.is_set() else tr('Queue complete'))
            self.run_button.state(["!disabled"]);self.stop_button.state(["disabled"])
            self.queue_view()
            if self.closing:
                self.finish_close()
            return
        code=self.jobs.popleft()
        cache,output,offline,photos,budget=self.options
        uid=datetime.now().strftime("%Y%m%d-%H%M%S")+"-"+uuid4().hex[:6]
        out=output/"studio-runs"/uid
        line=b.command(code,cache,out,offline,photos,budget)
        settings = dict(cache=str(cache), output=str(output), offline=offline, photos=photos, budget=budget)
        if code == "ISLAND":
            settings.update(offline=True, photos=False)
        self.active={"settings":settings,"code":code,"id":uid,"output":out,"since":time.time(),"clock":time.monotonic()}
        self.stage.set(f"{code} · {tr('Starting Geo Builder')}")
        self.run_button.state(["disabled"]);self.stop_button.state(["!disabled"])
        self.queue_view()
        self.show(self.log,f"> {code}\n",True)
        threading.Thread(target=self.worker,args=(self.active.copy(),line),daemon=True).start()

    def worker(self,job,line):
        log=self.state/"logs"/(job["id"]+".log")
        result=tr('Failed')
        try:
            log.parent.mkdir(parents=True,exist_ok=True)
            with log.open("w",encoding="utf-8") as f:
                f.write("> "+subprocess.list2cmdline(line)+"\n")
                self.process=process=b.start(line)
                if self.cancel.is_set():
                    b.stop(process)
                with process.stdout:
                    for message in process.stdout:
                        f.write(message);f.flush();self.events.put(("line",message))
                code=process.wait()
                result=tr('Stopped') if self.cancel.is_set() else tr('Complete') if code==0 else f"{tr('Failed')} ({code})"
        except (OSError,subprocess.SubprocessError) as error:
            self.events.put(("line",f"{error}\n"))
        finally:
            self.process=None
            try:
                out=b.job_folder(job["output"],job["code"])
            except OSError:
                out=job["output"]
            if self.cancel.is_set() and not (out/"packages/manifest.json").is_file():
                result=tr("Stopped")
            self.events.put(("done",dict(date=datetime.now().isoformat(timespec="seconds"),code=job["code"],status=result,
                seconds=round(time.monotonic()-job["clock"]),path=str(out),settings=job["settings"],log=str(log))))

    def request_stop(self):
        self.cancel.set();self.clear_queue()
        self.stage.set(tr('Stopping process'))
        self.stop_button.state(["disabled"])
        process=self.process
        if process:
            def halt():
                try:
                    b.stop(process)
                except (OSError,subprocess.SubprocessError) as error:
                    self.events.put(("line",f"{tr('Stopping')}: {error}\n"))
            threading.Thread(target=halt,daemon=True).start()

    def tick(self):
        if self.active:
            seconds=int(time.monotonic()-self.active["clock"])
            self.clock.set(f"{seconds//60:02d}:{seconds%60:02d}")
        try:
            for _ in range(100):
                kind,value=self.events.get_nowait()
                if kind=="line":
                    self.show(self.log,value,True)
                    if self.active and not self.cancel.is_set():
                        for key,title in self.stages.items():
                            if key in value:
                                self.stage.set(f'{self.active["code"]} · {title}')
                elif kind=="done":
                    self.active=None
                    self.history.insert(0,value)
                    b.save_json(self.state/"history.json",self.history)
                    self.refresh_history();self.scan()
                    if value["code"]=="ISLAND" and not self.closing:
                        for label,(folder,_) in self.artifacts.items():
                            if folder.parent==Path(value["path"]):
                                self.map_choice.set(label)
                                self.load_map()
                                self.tabs.select(2)
                                break
                    self.next_job()
                    if self.shutdown.is_set():
                        return
                elif kind=="monitor":
                    readings,sources=value
                    for var,reading in zip(self.metrics,readings):
                        var.set(reading)
                    self.refresh_sources(sources)
                elif kind=="clean":
                    self.maintenance=False
                    if value:
                        messagebox.showerror(tr('Cache'),value,parent=self.root)
                    else:
                        self.refresh_sources(([],0))
                    if self.closing:
                        self.finish_close()
                        return
                elif kind=="verify":
                    if value[0]==self.map_choice.get():
                        self.show(self.map_info,value[1],True)
        except Empty:
            pass
        if not self.closing or self.active or self.maintenance:
            self.root.after(100,self.tick)

    def request_monitor(self):
        if not self.requests.full():
            self.requests.put((Path(self.output.get()),Path(self.cache.get()),self.active["since"] if self.active else 0))
        if not self.closing:
            self.root.after(1500,self.request_monitor)

    def monitor(self):
        monitor=b.Monitor()
        while not self.shutdown.is_set():
            try:
                output,cache,since=self.requests.get(timeout=1)
                self.events.put(("monitor",(monitor.read(output,cache),b.sources(cache,since))))
            except (Empty,OSError,ValueError):
                continue

    def refresh_sources(self,snapshot):
        items,total=snapshot
        self.cache_caption.configure(text=tr('Persistent cache · ')+b.size(total))
        if self.tabs.index(self.tabs.select())!=1 or items==getattr(self,"displayed_sources",None):
            return
        chosen=self.sources.selection()
        self.sources.delete(*self.sources.get_children())
        for url,n,active in items:
            self.sources.insert("", "end",iid=url,values=(tr('Updated') if active else tr('Cache'),b.size(n),url))
        self.sources.selection_set([i for i in chosen if self.sources.exists(i)])
        self.displayed_sources=items

    def copy_source(self,_):
        if self.sources.selection():
            self.root.clipboard_clear();self.root.clipboard_append(self.sources.selection()[0])

    def pick(self,var):
        if self.active or self.maintenance:
            return
        folder=filedialog.askdirectory(parent=self.root,initialdir=var.get())
        if folder:
            var.set(str(Path(folder)));b.save_json(self.state/"settings.json",self.settings());self.scan()

    def open_path(self,path):
        try:
            os.startfile(path)
        except OSError as error:
            messagebox.showerror(tr('Opening folder'),str(error),parent=self.root)

    def confirm_clear(self):
        if self.active or self.maintenance:
            return
        directory=Path(self.cache.get())
        if not self.cache.get().strip() or not messagebox.askyesno(tr('Clear cache'),
                tr('Delete cached sources in {folder}?\nStop any external Geo Builder jobs first. Finished maps will be kept.').format(folder=directory/"http"),
                parent=self.root):
            return
        self.maintenance=True
        def clean():
            try:
                b.clear_cache(directory)
                self.events.put(("clean",""))
            except (OSError,ValueError) as error:
                self.events.put(("clean",str(error)))
        threading.Thread(target=clean,daemon=True).start()

    def scan(self):
        self.artifacts={}
        folder=Path(self.output.get())
        paths=list(folder.glob("*/packages/manifest.json"))+list(folder.glob("studio-runs/*/*/packages/manifest.json"))
        names={r["iso"].lower():r["name"] for r in self.countries}
        for path in paths:
            if any(part.startswith(".geo-build-") for part in path.relative_to(folder).parts):
                continue
            data=b.read_json(path,{})
            for code in data.get("countries",{}):
                name=names.get(code,code.title())
                label=f"{name} · {code.upper()} · "+(path.parents[2].name if path.parent.name=="packages" else tr('archive'))
                self.artifacts[label]=(path.parent,code)
        self.map_choice["values"]=list(self.artifacts)
        if self.artifacts and self.map_choice.get() not in self.artifacts:
            self.map_choice.current(0);self.load_map()
        elif not self.artifacts:
            self.map_choice.set("");self.picture.configure(image="",text=tr('No maps found'))
            self.show(self.map_info,"")

    def open_map(self):
        current=self.artifacts.get(self.map_choice.get())
        if current:
            self.open_path(current[0])

    def load_map(self):
        current=self.artifacts.get(self.map_choice.get())
        if not current:
            return
        folder,code=current
        mode=self.modes[self.map_mode.get()]
        manifest=b.read_json(folder/"manifest.json",{})
        report=b.read_json(folder.parent/"report.json",{})
        lines=[]
        for kind,pid in manifest.get("countries",{}).get(code,{}).get("packs",{}).items():
            pack=manifest["packs"][pid]
            lines.append(f"{kind} · {b.size(pack['bytes'])} · v{pack['version']}\n")
            for source in pack["sources"]:
                lines.append(f"  {source['name']} · {source['license']}\n  {source['url']}\n")
        for gap in report.get("missing",[]):
            lines.append(f"{gap['layer']} · {gap['reason']}\n")
        if "transfers" in report:
            transfers=report["transfers"]
            lines.append(f"{tr('Downloaded for this build · map')} {b.size(transfers['standardBytes'])}"
                         f" · {tr('imagery')} {b.size(transfers['photoBytes'])}\n")
        self.show(self.map_info,"".join(lines))
        try:
            image=b.preview(folder,code,mode)
            image.thumbnail((820,400),Image.Resampling.LANCZOS)
            self.photo=ImageTk.PhotoImage(image)
            self.picture.configure(image=self.photo,text="")
        except (OSError,ValueError,KeyError,StopIteration) as error:
            self.picture.configure(image="",text=f"{tr('Preview unavailable')} · {error}")

    def verify_map(self):
        name=self.map_choice.get()
        current=self.artifacts.get(name)
        if not current:
            return
        def verify():
            try:
                result=subprocess.run([str(b.PYTHON),str(b.BUILDER),"verify",str(current[0])],
                    encoding="utf-8",errors="replace",capture_output=True,timeout=90,creationflags=b.HIDDEN)
                title=tr('Integrity verified') if result.returncode==0 else tr('Verification failed')
                self.events.put(("verify",(name,f"\n{title}\n{result.stdout}{result.stderr}")))
            except (OSError,subprocess.SubprocessError) as error:
                self.events.put(("verify",(name,f"\n{tr('Verification')}: {error}\n")))
        threading.Thread(target=verify,daemon=True).start()

    def refresh_history(self):
        self.history_table.delete(*self.history_table.get_children())
        for i,record in enumerate(self.history):
            self.history_table.insert("", "end",iid=str(i),values=(record["date"].replace("T"," "),record["code"],
                history_status(record["status"]),str(record["seconds"])+tr(' s'),record["path"]))

    def history_log(self):
        selection=self.history_table.selection()
        if selection:
            entry=self.history[int(selection[0])]
            path=Path(entry["log"])
            self.show(self.history_text,tr("Working folder")+" · "+entry["path"]+"\n")
            self.show(self.history_text,path.read_text(encoding="utf-8",errors="replace") if path.is_file() else tr('Log unavailable.'), True)

    def open_history(self):
        selection=self.history_table.selection()
        if selection:
            self.open_path(Path(self.history[int(selection[0])]["path"]))

    def finish_close(self):
        self.shutdown.set()
        self.root.destroy()

    def close(self):
        if self.active and not messagebox.askyesno(tr('Exit'),tr('Stop the queue and close Studio?'),parent=self.root):
            return
        self.closing=True
        if self.active:
            self.request_stop()
        elif not self.maintenance:
            self.finish_close()


if __name__=="__main__":
    root=tk.Tk()
    Studio(root)
    root.mainloop()
