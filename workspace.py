"""Map workspace. Only the UI thread owns Tk objects."""
import threading
import base64
from io import BytesIO
from concurrent.futures import ThreadPoolExecutor
import tkinter as tk
from tkinter import ttk, filedialog
from pathlib import Path
from uuid import uuid4
from PIL import Image, ImageTk, ImageEnhance, ImageDraw

import studio_backend as b
from translations import tr


def compose(source, values, lines):
    image = source.convert("RGB")
    for cls, value in zip((ImageEnhance.Brightness, ImageEnhance.Contrast, ImageEnhance.Color), values):
        if value != 100:
            image = cls(image).enhance(value / 100)
    draw = ImageDraw.Draw(image)
    width = max(2, round(min(image.size) / 220))
    for line in lines:
        points = [(round(x * image.width), round(y * image.height)) for x, y in line]
        for color, size in (("#102636", width+2), ("#ffd267", width)):
            draw.line(points, fill=color, width=size, joint="curve")
            for x, y in (points[0], points[-1]):
                draw.ellipse((x-size,y-size,x+size,y+size), fill=color)
    return image


class Workspace:
    def workspace(self, job, details):
        if not hasattr(self, 'reader'):
            self.reader = ThreadPoolExecutor(max_workers=1)
        self.queue_table = self.table(details, ("ISO",tr("Status")), (80,420), 3)
        self.map_info = self.text(details, 7)
        self.log = self.text(details, 8)
        self.pending = tk.StringVar(value=tr("Pending")+" · 0")
        self.detail = tk.StringVar()
        self.notice = tk.StringVar()
        self.coverage = tk.StringVar()
        self.live = None
        self.pen = tk.BooleanVar()
        self.edits = getattr(self, "edits", {})
        self.ticket = getattr(self, "ticket", 0)+1
        self.source = self.key = None
        self.lines = []
        self.adjust = [tk.DoubleVar(value=100) for _ in range(3)]
        self.zoom = 1
        self.dx = self.dy = 0
        self.redraw_id = None
        style = ttk.Style()
        style.configure("Compact.TButton", padding=(5,4))
        style.configure("Horizontal.TProgressbar", background="#69e3ce", troughcolor="#234052")
        left = ttk.Frame(job)
        left.pack(side="left", fill="y", padx=(0,14))
        self.label(left,tr("Search by name or ISO code")).pack(anchor="w")
        ttk.Entry(left,textvariable=self.query).pack(fill="x",pady=4)
        self.catalog = self.table(left,("ISO",),(82,),3,tree=True)
        self.catalog.bind("<<TreeviewSelect>>",self.selection)
        self.catalog.bind("<Double-Button-1>",lambda _:self.enqueue())
        counts = ttk.Frame(left)
        counts.pack(fill="x")
        self.count = self.label(counts)
        self.count.pack(side="left")
        self.label(counts,textvariable=self.pending).pack(side="right")
        for text,var in (("Offline",self.offline),("Satellite and aerial imagery",self.photos)):
            ttk.Checkbutton(left,text=tr(text),variable=var).pack(anchor="w",pady=3)
        budget = ttk.Frame(left)
        budget.pack(fill="x",pady=4)
        self.label(budget,tr("Pack limit (MiB)")).pack(side="left")
        ttk.Entry(budget,textvariable=self.budget,width=6).pack(side="right")
        for title,callback in (("Add to queue",self.enqueue),("Clear pending",self.clear_queue)):
            ttk.Button(left,text=tr(title),command=callback,style="Compact.TButton").pack(fill="x",pady=2)
        self.run_button = ttk.Button(left,text=tr("Build map"),command=self.run,style="Action.TButton")
        self.run_button.pack(fill="x",pady=4)
        self.stop_button = ttk.Button(left,text=tr("Stop"),command=self.request_stop,state="disabled")
        self.stop_button.pack(fill="x")

        main = ttk.Frame(job)
        main.pack(fill="both",expand=True)
        def row():
            frame = ttk.Frame(main)
            frame.pack(fill="x",pady=3)
            return frame
        def button(frame,title,callback):
            ttk.Button(frame,text=tr(title),command=callback,style="Compact.TButton",width=0).pack(side="left",padx=2)
        top = row()
        self.map_choice = ttk.Combobox(top,state="readonly",width=12)
        self.map_mode = ttk.Combobox(top,state="readonly",values=list(self.modes),width=12)
        self.map_mode.set(tr("High"))
        for box in (self.map_choice,self.map_mode):
            box.pack(side="left",fill="x",expand=box is self.map_choice,padx=(0,5))
            box.bind("<<ComboboxSelected>>",lambda _:self.load_map())
        button(top,"Find maps",self.scan)
        button(top,"Open folder",self.open_map)
        button(top,"Verify SHA-256",self.verify_map)
        tools = row()
        for name,callback in (("−",lambda:self.scale(.8)),("+",lambda:self.scale(1.25)),("Fit",self.fit)):
            button(tools,name,callback)
        ttk.Checkbutton(tools,text=tr("Draw"),variable=self.pen).pack(side="left",padx=5)
        button(tools,"Undo",self.undo)
        button(tools,"Reset",self.reset)
        self.export = ttk.Button(tools,text=tr("Render PNG"),command=self.save_png,style="Action.TButton",state="disabled")
        self.export.pack(side="right")
        self.canvas = tk.Canvas(main,width=1,height=1,bg="#0a1721",highlightbackground="#234052",highlightthickness=1,cursor="crosshair")
        self.canvas.pack(fill="both",expand=True,pady=4)
        self.canvas.bind("<Configure>",lambda _:self.schedule())
        self.canvas.bind("<MouseWheel>",lambda e:self.scale(1.25 if e.delta>0 else .8))
        self.canvas.bind("<ButtonPress-1>",self.begin)
        self.canvas.bind("<B1-Motion>",self.drag)
        self.canvas.bind("<ButtonRelease-1>",lambda _:self.schedule())
        sliders = row()
        for name,var in zip(("Brightness","Contrast","Saturation"),self.adjust):
            self.label(sliders,tr(name)).pack(side="left",padx=(6,4))
            ttk.Scale(sliders,from_=0,to=200,length=55,variable=var,command=self.schedule).pack(side="left",fill="x",expand=True)
        self.label(main,textvariable=self.coverage,foreground="#ffcf86").pack(anchor="w")
        self.label(main,textvariable=self.notice,foreground="#9ab5c2",width=1).pack(fill="x")
        status = row()
        self.label(status,textvariable=self.clock,font=("Consolas",12)).pack(side="right")
        self.label(status,textvariable=self.stage,foreground="#69e3ce",font=("Segoe UI Semibold",12)).pack(side="left")
        self.bar = ttk.Progressbar(main)
        self.bar.pack(fill="x")
        self.label(main,textvariable=self.detail,width=1).pack(fill="x")

    def busy(self):
        self.bar.stop()
        self.bar.configure(mode="indeterminate")
        self.bar.start(16)

    def progress(self, event):
        name,done,total,level,levels,received = event
        if name=="frame":
            self.live = Image.open(BytesIO(base64.b64decode(level))).convert("RGB")
            self.schedule()
            return
        titles = dict(imagery="Satellite tiles",landCover="Land cover",elevation="Elevation",medium="Medium",high="High",
                      download="Downloading",pack="Packaging",verify="Verification")
        title = tr(titles.get(name,"Rendering"))
        if levels:
            title = f"{tr('Rendering')} · {title} · {level}/{levels}"
        self.stage.set(self.active["code"]+" · "+title)
        if total:
            self.bar.stop()
            self.bar.configure(mode="determinate",value=100*done/total)
        elif str(self.bar["mode"])!="indeterminate":
            self.busy()
        detail = f"{done}/{total}  ·  " if total else ""
        if name=="download":
            detail = str(level)+"  ·  "
        self.detail.set(detail+tr("Downloaded")+" "+b.size(received))

    def empty_map(self):
        self.ticket += 1
        self.key = self.source = None
        self.export.state(["disabled"])
        self.coverage.set("")
        self.notice.set(tr("Choose a country and build a map, or build the demo."))
        self.detail.set(tr("First build needs data. Turn off Offline to download it."))
        self.schedule()

    def render_map(self,folder,code,mode,report):
        self.ticket += 1
        ticket = self.ticket
        self.source = self.key = None
        self.export.state(["disabled"])
        cover = report.get("coverage",{})
        self.coverage.set("    ·    ".join(f"{tr(label)} {cover[k]:.2%}" for k,label in
                          (("landCover","Land cover"),("elevation","Elevation")) if k in cover))
        self.notice.set(tr("Loading map…"))
        self.schedule()
        def read():
            try:
                image = b.preview(folder,code,mode)
            except Exception as error:
                image = str(error) or mode
            self.events.put(("rendered",(ticket,(folder,code,mode),image)))
        if hasattr(self,"pending_read"):
            self.pending_read.cancel()
        self.pending_read = self.reader.submit(read)

    def rendered(self,ticket,key,image):
        if ticket!=self.ticket:
            return
        if isinstance(image,str):
            self.notice.set(tr("Preview unavailable")+" · "+image)
            self.schedule()
            return
        self.source,self.key = image,key
        values,self.lines = self.edits.get(key,([100]*3,[]))
        for var,value in zip(self.adjust,values):
            var.set(value)
        if not getattr(self,"saving",False):
            self.export.state(["!disabled"])
        self.notice.set(f"{image.width} × {image.height} px   ·   "+tr("Wheel to zoom, drag to pan. Draw to add a point or line."))
        self.fit()

    def fit(self):
        self.zoom,self.dx,self.dy = 1,0,0
        self.schedule()

    def scale(self,factor):
        old = self.zoom
        self.zoom = min(6,max(.5,old*factor))
        self.dx *= self.zoom/old
        self.dy *= self.zoom/old
        self.schedule()

    def schedule(self,*_):
        if self.key:
            self.edits[self.key] = ([v.get() for v in self.adjust], self.lines)
        if not self.redraw_id:
            self.redraw_id = self.root.after(25,self.draw)

    def draw(self):
        self.redraw_id = None
        c = self.canvas
        w,h = c.winfo_width(),c.winfo_height()
        c.delete("all")
        if self.live and self.active:
            preview = self.live.copy()
            preview.thumbnail((max(1,w//3 if self.source else w),max(1,h//3 if self.source else h)))
            self.live_photo = ImageTk.PhotoImage(preview)
            def overlay():
                if not self.source:
                    c.create_image(w/2,h/2,image=self.live_photo)
                else:
                    c.create_image(w-8,8,anchor="ne",image=self.live_photo)
                c.create_text(w-14,14,anchor="ne",text=self.active["code"],fill="#091520",font=("Segoe UI Semibold",12))
            if not self.source:
                overlay()
                return
        if not self.source:
            c.create_text(w/2,h/2,text=self.notice.get(),width=max(1,w-30),fill="#9ab5c2",font=("Segoe UI",12))
            return
        ratio = min(w/self.source.width,h/self.source.height)*self.zoom
        W,H = [max(1,round(x*ratio)) for x in self.source.size]
        x,y = (w-W)/2+self.dx,(h-H)/2+self.dy
        self.rect = x,y,W,H
        # Only resample the visible area at high zoom.
        a,bottom = max(0,int(-x)),max(0,int(-y))
        r,d = min(W,int(w-x)),min(H,int(h-y))
        if r<=a or d<=bottom:
            return
        sx,sy = self.source.width/W,self.source.height/H
        image = self.source.convert("RGB") if self.source.mode=="P" else self.source
        view = image.resize((r-a,d-bottom),Image.Resampling.BILINEAR,
                            box=(a*sx,bottom*sy,min(image.width,r*sx),min(image.height,d*sy)))
        lines = [[((u*W-a)/(r-a),(v*H-bottom)/(d-bottom)) for u,v in line] for line in self.lines]
        self.photo = ImageTk.PhotoImage(compose(view,[v.get() for v in self.adjust],lines))
        c.create_image(x+a,y+bottom,image=self.photo,anchor="nw")
        if self.live and self.active:
            overlay()

    def begin(self,e):
        self.last = e.x,e.y
        self.stroke = None
        if self.source and self.pen.get() and hasattr(self,"rect"):
            x,y,w,h = self.rect
            if x<=e.x<x+w and y<=e.y<y+h:
                self.stroke = [((e.x-x)/w,(e.y-y)/h)]
                self.lines.append(self.stroke)
                self.schedule()

    def drag(self,e):
        if self.pen.get():
            if self.stroke:
                x,y,w,h = self.rect
                self.stroke.append((min(1,max(0,(e.x-x)/w)),min(1,max(0,(e.y-y)/h))))
        else:
            self.dx += e.x-self.last[0]
            self.dy += e.y-self.last[1]
            self.last = e.x,e.y
        self.schedule()

    def undo(self):
        if self.lines:
            self.lines.pop()
            self.schedule()

    def reset(self):
        self.lines = []
        for var in self.adjust:
            var.set(100)
        self.fit()

    def save_png(self):
        if not self.source or getattr(self,"saving",False):
            return
        path = filedialog.asksaveasfilename(parent=self.root,defaultextension=".png",
                filetypes=[("PNG","*.png")],initialfile=self.key[1]+"-"+self.key[2]+".png")
        if not path:
            return
        target = Path(path).with_suffix(".png")
        if Path(path)!=target or target.resolve().is_relative_to(self.key[0].resolve()):
            self.notice.set(tr("Choose a .png file outside the map package."))
            return
        image = self.source
        values = [v.get() for v in self.adjust]
        lines = [line.copy() for line in self.lines]
        self.saving = True
        self.export.state(["disabled"])
        self.notice.set(tr("Rendering")+" PNG…")
        def write():
            tmp = target.with_name(uuid4().hex+".tmp")
            try:
                compose(image,values,lines).save(tmp,format="PNG")
                tmp.replace(target)
                result = "PNG · "+str(target)
            except Exception as error:
                result = tr("Failed")+" · "+str(error)
            finally:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
            self.events.put(("saved",result))
        threading.Thread(target=write,daemon=True).start()

    def saved(self,result):
        self.saving = False
        self.notice.set(result)
        if self.source:
            self.export.state(["!disabled"])
