"""Build standard map ZIPs and independent optional packs from prepared local inputs."""
import argparse
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import zipfile


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_hash(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file,"sha256").hexdigest()


def dump(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n",encoding="utf-8")


def safe(name):
    path=PurePosixPath(name)
    if str(path)!=name or not path.parts or any(ord(c)<32 for c in name) or path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
        raise ValueError(f"Invalid asset path: {name}")
    return name


def entries(root,source,mode,country):
    if "manifest" in source:
        manifest_path=root/safe(source["manifest"])
        manifest=json.loads(manifest_path.read_text(encoding="utf-8"))
        origin=manifest["packs"][source["pack"]]
        if origin["kind"]!=mode:
            raise ValueError("A package reference must point to the same package kind")
        with ExitStack() as stack:
            archives={}
            for name,asset in origin["assets"].items():
                owner=asset["pack"]
                if owner not in archives:
                    owner_pack=manifest["packs"][owner]
                    path=manifest_path.parent/safe(owner_pack["archive"])
                    if file_hash(path)!=owner_pack["sha256"]:
                        raise ValueError(f"{owner}: invalid archive checksum")
                    archives[owner]=stack.enter_context(zipfile.ZipFile(path))
                data=archives[owner].read(safe(asset["path"]))
                if len(data)!=asset["bytes"] or digest(data)!=asset["sha256"]:
                    raise ValueError(f"Referenced resource is corrupt: {name}")
                yield name,data
        return
    if mode!="standard":
        with zipfile.ZipFile(root/safe(source["archive"])) as archive:
            for name in sorted(archive.namelist()):
                if not re.fullmatch(r"\d+/\d+-\d+\.webp",name):
                    raise ValueError(f"Invalid photo tile: {name}")
                yield name,archive.read(name)
        return
    text=(root/safe(source["catalog"])).read_text(encoding="utf-8").strip()
    map_data=json.loads(text)
    yield "catalog/map.json",json.dumps(map_data,separators=(",",":")).encode()
    if source.get("boundary"):
        yield "catalog/boundary.geojson",(root/safe(source["boundary"])).read_bytes()
    for item in source.get("data",[]):
        yield "catalog/"+safe(item),(root/item).read_bytes()
    for tree in source["trees"]:
        folder=root/safe(tree["path"])
        if not folder.is_dir():
            raise ValueError(f"Missing source tree: {folder}")
        for file in sorted(folder.rglob("*.webp")):
            yield f"{tree['prefix']}/{file.relative_to(folder).as_posix()}",file.read_bytes()


def pack(root,out,name,job,mode,owners):
    src=job[mode]
    sources=src["sources"]
    if not sources or any(not all(s.get(k) for k in ("name","url","license")) for s in sources):
        raise ValueError(f"{name}: each source needs a name, URL and license")
    archive=out/f"{name}.zip"
    temporary=archive.with_suffix(".part")
    resources={}
    requires=set(src.get("requires",()))
    stored=0
    try:
        with zipfile.ZipFile(temporary,"w") as writer:
            for path,body in entries(root,src,mode,job["id"]):
                safe(path)
                checksum=digest(body)
                if path in resources:
                    raise ValueError(f"Duplicate logical path: {path}")
                owner=owners.get(checksum)
                if owner is None:
                    compression=zipfile.ZIP_DEFLATED if mode=="standard" and not path.endswith(".webp") else zipfile.ZIP_STORED
                    writer.writestr(zipfile.ZipInfo(path),body,compress_type=compression)
                    owner={"pack":name,"path":path}
                    owners[checksum]=owner
                    stored+=len(body)
                elif owner["pack"]!=name:
                    requires.add(owner["pack"])
                resources[path]={"bytes":len(body),"sha256":checksum,**owner}
        temporary.replace(archive)
    finally:
        temporary.unlink(missing_ok=True)
    record=dict(id=name,version=job["version"],kind=mode,delivery="standard" if mode=="standard" else "on-demand",
                sources=sources,archive=archive.name,bytes=archive.stat().st_size,sha256=file_hash(archive),
                storedBytes=stored,logicalBytes=sum(x["bytes"] for x in resources.values()),
                requires=sorted(requires),assets=resources)
    if mode!="standard" and src.get("manifest"):
        origin=json.loads((root/safe(src["manifest"])).read_text(encoding="utf-8"))["packs"][src["pack"]]
        if "tileCatalog" in origin:
            record["tileCatalog"]=origin["tileCatalog"]
        record["requires"]=sorted(set(record["requires"])|set(origin["requires"]))
    elif mode!="standard" and src.get("catalog"):
        text=(root/safe(src["catalog"])).read_text(encoding="utf-8").strip()
        catalog=json.loads(text)
        record["tileCatalog"]={key:catalog[mode][key] for key in
                               ("west","north","tile","levels","bounds","footprint","source","credit","maxZoom",
                                "model","kind","gutter","referenceLatitude","layers")
                               if key in catalog[mode]}
    return record


def build(recipe,out,prepared=None):
    jobs=json.loads(recipe.read_text(encoding="utf-8"))["countries"]
    out.mkdir(parents=True,exist_ok=True)
    owners={}
    countries={}
    packs={}
    for job in jobs:
        country=job["id"]
        if not re.fullmatch(r"[a-z][a-z0-9-]{1,44}",country) or country in countries or job["version"]<1:
            raise ValueError(f"Invalid country record: {country}")
        countries[country]={"version":job["version"],"packs":{}}
    for mode in ("standard","ultra","nasa"):
        for job in jobs:
            if mode not in job:
                continue
            name="wb_"+job["id"].replace("-","_")+"_"+mode
            if name in packs:
                raise ValueError(f"Conflicting pack name {name}")
            if job.get("prepared") and prepared is None:
                raise ValueError(f"{job['id']}: provide --prepared with the local input folder")
            packs[name]=pack(prepared if job.get("prepared") else recipe.parent,out,name,job,mode,owners)
            countries[job["id"]]["packs"][mode]=name
    dump(out/"manifest.json",{"schema":1,"countries":countries,"packs":packs})
    export_credits(out)


def export_credits(folder):
    """Produce a reviewable sidecar only after verifying the package."""
    verified = verify(folder)
    sources = {}
    for name, pack in sorted(verified["packs"].items()):
        for source in pack["sources"]:
            values = tuple(str(source.get(key) or "").strip() for key in
                           ("name", "url", "license", "credit", "licenseUrl"))
            sources.setdefault(values, set()).add(name)
    lines = ["World Builder Studio | Map credits",
             "Review license terms and modifications before distribution.",
             "This inventory does not establish permission to redistribute."]
    for values, packs in sorted(sources.items()):
        name, url, license_name, credit, terms = values
        lines.extend(["", name or "Unnamed source", "Packs: " + ", ".join(sorted(packs))])
        for label, value in zip(("Source", "License", "Credit", "License URL"), values[1:]):
            lines.append(f"{label}: {value or '[missing - review required]'}")
        if "glo-90" in name.lower() or "worlddem" in credit.lower():
            lines.append("REVIEW REQUIRED: Include the full applicable notice for modified "
                         "Copernicus DEM data before distribution.")
    path = folder / "CREDITS.txt"
    path.write_text("\n".join(lines) + "\n", encoding="utf8", newline="\n")


def verify(folder):
    value=json.loads((folder/"manifest.json").read_text(encoding="utf-8"))
    if value.get("schema") != 1 or not value.get("packs"):
        raise ValueError("Missing packs or unsupported schema")
    for country in value["countries"].values():
        for kind, owner in country["packs"].items():
            if value["packs"].get(owner, {}).get("kind") != kind:
                raise ValueError("Unknown country pack")
    stored={}
    for name,pack in value["packs"].items():
        if pack["id"] != name or pack["archive"] != name+".zip":
            raise ValueError("Invalid pack identity")
        for logical, asset in pack["assets"].items():
            safe(logical)
            safe(asset["path"])
        path=folder/safe(pack["archive"])
        if path.resolve().parent != folder.resolve():
            raise ValueError("Archive outside pack directory")
        if path.stat().st_size!=pack["bytes"] or file_hash(path)!=pack["sha256"]:
            raise ValueError(f"{name}: archive hash mismatch")
        expected={x["path"]:x for x in pack["assets"].values() if x["pack"]==name}
        with zipfile.ZipFile(path) as archive:
            if sorted(archive.namelist())!=sorted(expected):
                raise ValueError(f"{name}: archive contents mismatch")
            for asset in expected.values():
                body=archive.read(asset["path"])
                checksum=digest(body)
                if checksum!=asset["sha256"] or len(body)!=asset["bytes"] or checksum in stored:
                    raise ValueError(f"{name}: asset corrupt or duplicated")
                stored[checksum]=(name,asset["path"])
    for pack in value["packs"].values():
        if any(dep not in value["packs"] or dep==pack["id"] for dep in pack["requires"]):
            raise ValueError(f"{pack['id']}: unresolved package dependency")
        for asset in pack["assets"].values():
            if stored.get(asset["sha256"])!=(asset["pack"],asset["path"]):
                raise ValueError(f"Unresolved asset: {asset}")
    return value


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=("build","verify"))
    parser.add_argument("folder",type=Path)
    parser.add_argument("input",type=Path,nargs="?")
    parser.add_argument("--prepared",type=Path)
    args=parser.parse_args()
    if args.action!="verify" and args.input is None:
        parser.error("build needs a recipe")
    if args.action=="build":
        build(args.input.resolve(),args.folder,args.prepared)
    else:
        for name,pack in verify(args.folder)["packs"].items():
            print(name,pack["bytes"],"stored",pack["storedBytes"],"logical",pack["logicalBytes"])


if __name__=="__main__":
    main()
