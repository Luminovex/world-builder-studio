"""Local process, monitoring and map preview support for Studio."""
from contextlib import ExitStack
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import time
import zipfile

from translations import tr

import psutil
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
PYTHON = Path(sys.executable).with_name("python.exe")
GENERATOR = ROOT / "geo_builder.py"
BUILDER = ROOT / "world_builder.py"
STATE = Path(os.environ["LOCALAPPDATA"]) / "WorldBuilderStudio"
DEFAULT_CACHE = STATE / "cache"
DEFAULT_OUTPUT = STATE / "maps" if os.environ.get("WBS_DESKTOP") == "1" else ROOT / "output"
HIDDEN = subprocess.CREATE_NO_WINDOW
NVIDIA = next((str(p) for p in (
    Path(os.environ["SystemRoot"]) / "System32/nvidia-smi.exe",
    Path(os.environ["ProgramFiles"]) / "NVIDIA Corporation/NVSMI/nvidia-smi.exe") if p.is_file()), None)
ISO = re.compile(r"[A-Z]{2}\Z")


def read_json(path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        if default is None:
            raise
        return default


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".part")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def size(n):
    return f"{n / 1048576:,.1f} {tr('MiB')}" if n >= 1048576 else f"{n / 1024:,.0f} {tr('KiB')}"


def job_folder(output, code):
    """Never delete or reuse incomplete work. Ignore links in abandoned runs."""
    target = output / code.lower()
    if target.is_dir() and not reparse(target):
        return target
    for path in output.glob(".geo-build-*"):
        if not reparse(path) and path.is_dir():
            return path
    return output


def command(code, cache, output, offline, photos, budget):
    if code == "ISLAND":
        return [str(PYTHON), str(ROOT/"demo.py"), str(output)]
    if not ISO.fullmatch(code) or not 2 <= budget <= 32:
        raise ValueError(tr('Check the ISO code and pack size.'))
    args = [str(GENERATOR), code, "--cache", str(cache), "--output", str(output),
            "--photos", "adaptive" if photos else "none", "--standard-mib", str(budget), "--ultra-mib", str(budget)]
    if offline:
        args.append("--offline")
    return [str(PYTHON), *args]


def start(line, cwd=ROOT):
    env = os.environ.copy()
    env.update(WBS_PROGRESS="1", PYTHONUTF8="1", PYTHONUNBUFFERED="1")
    return subprocess.Popen(
        line, cwd=cwd, env=env,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        encoding="utf-8", errors="replace", creationflags=HIDDEN)


def stop(process):
    if process.poll() is not None:
        return
    # Geo Builder runs directly, without a shell or subprocess tree.
    process.terminate()
    process.wait(timeout=12)


def reparse(path):
    return bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def clear_cache(cache):
    cache = cache.resolve(strict=True)
    http = cache / "http"
    if not http.is_dir() or reparse(http):
        raise ValueError(tr('No regular HTTP cache folder found.'))
    for child in http.iterdir():
        if reparse(child) or not child.is_dir() or not re.fullmatch(r"[0-9a-f]{64}", child.name):
            raise ValueError(tr('The cache contains unexpected files or links.'))
        if any(reparse(p) or not p.is_file() for p in child.iterdir()):
            raise ValueError(tr('The cache contains nested directories or links.'))
    detached = http.with_name(f"http-studio-delete-{time.time_ns()}")
    http.rename(detached)
    shutil.rmtree(detached)


def sources(cache, active_since=0):
    http = cache / "http"
    result = []
    total = 0
    for folder in http.iterdir() if http.is_dir() else ():
        try:
            if not folder.is_dir() or reparse(folder):
                continue
            meta = read_json(folder / "source.json", {})
            if "url" not in meta:
                continue
            entries = [(p,p.stat()) for p in folder.iterdir() if p.is_file() and not reparse(p)]
            total += sum(s.st_size for _,s in entries)
            stats = [s for p,s in entries if p.suffix != ".part" and p.name not in ("source.json", "ranges.json")]
            updated = max((s.st_mtime for s in stats), default=0)
            result.append((meta["url"], sum(s.st_size for s in stats), bool(active_since and updated >= active_since)))
        except OSError:
            continue
    return sorted(result, key=lambda item: (not item[2], item[0])),total


class Monitor:
    def __init__(self):
        self.last = None

    def read(self, output, cache):
        cpu = psutil.cpu_percent()
        mem = psutil.virtual_memory()
        disk = psutil.disk_io_counters()
        net = psutil.net_io_counters()
        now = time.monotonic()
        snap = now, (disk.read_bytes + disk.write_bytes) if disk else None, net.bytes_recv if net else None
        rates = ["—", "—"]
        if self.last:
            for pos in (1, 2):
                if snap[pos] is not None and self.last[pos] is not None:
                    rates[pos-1] = size(max(0, (snap[pos]-self.last[pos])/(now-self.last[0]))) + tr('/s')
        self.last = snap
        gpu = vram = temperature = tr('Unavailable')
        if NVIDIA:
            try:
                query = "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu"
                out = subprocess.check_output([NVIDIA, query, "--format=csv,noheader,nounits"],
                                              encoding="utf-8", errors="replace", timeout=2, creationflags=HIDDEN)
                rows = [line.split(", ") for line in out.splitlines()]
                def values(field, pattern):
                    return " · ".join(pattern.format(*r) for r in rows if len(r)==5 and field(r)) or tr('Unavailable')
                gpu = values(lambda r:r[1].isdigit(), "{0} {1}%")
                vram = values(lambda r:r[2].isdigit() and r[3].isdigit(), tr('{2}/{3} MiB'))
                temperature = values(lambda r:r[4].isdigit(), "{4} °C GPU")
            except (OSError, subprocess.SubprocessError):
                pass
        if hasattr(psutil, "sensors_temperatures"):
            try:
                sensors = [f"{t.label or name} {t.current:g} °C"
                           for name, group in psutil.sensors_temperatures().items() for t in group]
                if sensors:
                    temperature = " · ".join(sensors + ([] if temperature==tr('Unavailable') else [temperature]))
            except (NotImplementedError, OSError):
                pass
        disks = []
        for path in (output,cache):
            if path.anchor not in [name for name, _ in disks]:
                try:
                    d = shutil.disk_usage(path.anchor)
                    disks.append((path.anchor, f"{size(d.used)} {tr('used')} · {size(d.free)} {tr('free')}"))
                except OSError:
                    disks.append((path.anchor, tr('Unavailable')))
        return [f"{cpu:.0f}%", f"{mem.percent:.0f}% · {size(mem.used)} / {size(mem.total)}",
                gpu, vram, temperature, rates[1], rates[0], "   |   ".join(n + " " + v for n,v in disks)]


def preview(folder, code, mode):
    manifest = read_json(folder / "manifest.json")
    country = next(p for k,p in manifest["countries"].items() if k.lower() == code.lower())
    packs = manifest["packs"]
    with ExitStack() as close:
        archives = {}
        def payload(asset):
            owner = asset["pack"]
            if owner not in archives:
                zip_path = (folder / packs[owner]["archive"]).resolve()
                if zip_path.parent != folder.resolve():
                    raise ValueError(tr('The archive is outside the package folder.'))
                archives[owner] = close.enter_context(zipfile.ZipFile(zip_path))
            return archives[owner].read(asset["path"])

        if mode in ("low", "medium", "high"):
            pack = packs[country["packs"]["standard"]]
            catalog = json.loads(payload(pack["assets"]["catalog/map.json"]))
        else:
            pack = packs[country["packs"][mode]]
            catalog = pack["tileCatalog"]
        if catalog.get("model") == "satellite-v2":
            return adaptive_preview(catalog, pack, packs, country, mode, payload)
        if mode == "low":
            vector = catalog["vector"]
            paths = lambda value: [list(zip(nums[::2], nums[1::2])) for segment in value.split("M") if segment
                                   for nums in [[float(x) for x in re.findall(r"-?\d+(?:\.\d+)?",segment)]]]
            rings = paths(vector["border"])
            pts = [p for ring in rings for p in ring]
            xs,ys = zip(*pts)
            x0,y0 = min(xs),min(ys)
            factor = min(650/max(1,max(xs)-x0), 500/max(1,max(ys)-y0))
            result = Image.new("RGB",(round((max(xs)-x0)*factor)+20,round((max(ys)-y0)*factor)+20),catalog.get("colors",{}).get(mode,{}).get("outside","#0a1721"))
            draw = ImageDraw.Draw(result)
            pixels = lambda path: [((a-x0)*factor+10,(b-y0)*factor+10) for a,b in path]
            for ring in rings:
                if len(ring)>=3:
                    draw.polygon(pixels(ring),fill="#183443",outline="#50c4bf")
            for line in paths(vector.get("water","")):
                if len(line)>=3:
                    draw.polygon(pixels(line),fill="#164f64")
            for group in vector.get("roads",[]):
                for line in paths(group):
                    if len(line)>1:
                        draw.line(pixels(line),fill="#6b8b95")
            return result
        available = [(i,l) for i,l in enumerate(catalog["levels"]) if l["files"].get(mode)]
        index, level = min(available,key=lambda p: abs(p[1]["columns"]*p[1]["rows"]-16))
        tile = min(512, 3072 // max(level["columns"],level["rows"]))
        if level["columns"] * level["rows"] > 200:
            raise ValueError(tr('Too many tiles for local preview.'))
        background = "#0a1721"
        if mode in ("medium","high"):
            from tiles import map_style
            background = map_style(mode,index==0)["outside"]
        result = Image.new("RGBA",(level["columns"]*tile,level["rows"]*tile),background)
        for cell in level["files"][mode]:
            path=f"{index}/{cell}.webp"
            key=f"map-tiles/{code.lower()}/{mode}/{path}" if mode in ("medium","high") else path
            img = Image.open(BytesIO(payload(pack["assets"][key]))).convert("RGBA")
            a,b=map(int,cell.split("-"))
            result.alpha_composite(img.resize((tile,tile),Image.Resampling.LANCZOS),(a*tile,b*tile))
        if mode in ("medium","high"):
            from PIL import ImageChops
            sample = result.convert("RGB")
            sample.thumbnail((512,512))
            diff = ImageChops.difference(sample,Image.new("RGB",sample.size,background))
            bounds = diff.convert("L").point(lambda i: 255 if i>12 else 0).getbbox()
            if bounds:
                x,y,r,d = bounds
                sx,sy = result.width/sample.width,result.height/sample.height
                result = result.crop((max(0,int((x-6)*sx)),max(0,int((y-6)*sy)),
                                      min(result.width,int((r+6)*sx)),min(result.height,int((d+6)*sy))))
        return result


def adaptive_preview(catalog, pack, packs, country, mode, payload):
    base = packs[country["packs"]["ultra"]]
    base_catalog = base["tileCatalog"]
    west,south,east,north = base_catalog["bounds"]
    if mode == "nasa":
        stack = catalog["layers"][0]
        west,south,east,north = stack["bounds"]
        dx,dy = (east-west)*.65,(north-south)*.65
        west,south,east,north = west-dx,south-dy,east+dx,north+dy
    reference = base_catalog["layers"][0]["levels"][-1]
    aspect = (east-west)*reference["stepY"]/((north-south)*reference["stepX"])
    width,height = (680,max(1,round(680/aspect))) if aspect>=680/500 else (max(1,round(500*aspect)),500)
    result = Image.new("RGBA",(width,height),catalog.get("colors",{}).get(mode,{}).get("outside","#0a1721"))
    sx,sy = width/(east-west),height/(north-south)

    def draw(owner, data, stack, kind):
        grid = next((level for level in stack["levels"] if max(level["stepX"]*sx,level["stepY"]*sy)<=1.4),
                    stack["levels"][-1])
        tile,gutter=data["tile"],data["gutter"]
        cell_w,cell_h=tile*grid["stepX"],tile*grid["stepY"]
        for cell in grid["files"][kind]:
            col,row=map(int,cell.split("-"))
            x=grid["west"]+col*cell_w
            y=grid["north"]-row*cell_h
            if x>=east or x+cell_w<=west or y<=south or y-cell_h>=north:
                continue
            left,right=round((x-west)*sx),round((x+cell_w-west)*sx)
            top,bottom=round((north-y)*sy),round((north-y+cell_h)*sy)
            if right<=left or bottom<=top:
                continue
            asset=owner["assets"][f"{grid['index']}/{cell}.webp"]
            image=Image.open(BytesIO(payload(asset))).convert("RGBA").crop((gutter,gutter,tile+gutter,tile+gutter))
            result.alpha_composite(image.resize((right-left,bottom-top),Image.Resampling.LANCZOS),(left,top))

    for layer in base_catalog["layers"]:
        draw(base,base_catalog,layer,"ultra")
    if mode == "nasa":
        draw(pack,catalog,stack,"nasa")
    return result


def countries(language="en"):
    """Read country names and codes from Windows without bundling a database."""
    import ctypes as c
    api = c.WinDLL("kernel32")
    result = {}
    try:
        display = c.CDLL("icu").uloc_getDisplayCountry
        display.argtypes = [c.c_char_p, c.c_char_p, c.c_wchar_p, c.c_int, c.POINTER(c.c_int)]
    except (OSError, AttributeError):
        display = None

    @c.WINFUNCTYPE(c.c_int, c.c_long)
    def collect(geo):
        def field(kind):
            buf = c.create_unicode_buffer(256)
            if api.GetGeoInfoW(geo, kind, buf, len(buf), 0x409):
                return buf.value
            return ""
        code, alpha3, name = field(4), field(5), field(8)
        if ISO.fullmatch(code) and re.fullmatch("[A-Z]{3}", alpha3) and name and code != "XX":
            if display:
                buf, error = c.create_unicode_buffer(256), c.c_int()
                display(("und_"+code).encode(), language.encode(), buf, len(buf), c.byref(error))
                if error.value <= 0 and buf.value and buf.value != code:
                    name = buf.value
            result[code] = dict(iso=code, iso3=alpha3, name=name)
        return 1

    if not api.EnumSystemGeoID(16, 0, collect):
        raise OSError("Windows country enumeration failed")
    return list(result.values())
