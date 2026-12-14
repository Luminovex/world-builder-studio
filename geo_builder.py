"""Generate World Builder data and packages from an ISO 3166 country code."""
import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from urllib.parse import urlencode
import zipfile

import numpy as np
from PIL import Image
from pyogrio.errors import DataSourceError
from pyogrio.raw import read
from pyproj import CRS, Transformer
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.transform import from_bounds
from rasterio.warp import transform_bounds
from shapely import from_wkb, make_valid, transform, union_all
from shapely.errors import ShapelyError
from shapely.geometry import Point, box, mapping, shape

import progress
from tiles import compile_tiles, flattened_path
import progress
from tiles import archive
import progress
from tiles import map_style, parts
from geo_sources import Cache, MIB, SourceUnavailable, dump, warp_window
from geo_imagery import generate_imagery
import progress
from tiles import COLORS
from world_builder import build, verify

ROOT=Path(__file__).resolve().parent
NE="https://naciscdn.org/naturalearth/10m/"
GN="https://download.geonames.org/export/dump/"
GB="https://www.geoboundaries.org/api/current/gbOpen/"
WC="https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{tile}_Map.tif"
DEM="https://copernicus-dem-90m.s3.amazonaws.com/{stem}/{stem}.tif"
MOSAIC="https://data.source.coop/tge-labs/sentinel-2-quarterly-cloudless-mosaics/2025/Q2"
LAYERS={
    "boundary":"cultural/ne_10m_admin_0_countries",
    "roads":"cultural/ne_10m_roads",
    "lakes":"physical/ne_10m_lakes",
    "urban":"cultural/ne_10m_urban_areas",
}
EXPECTED_FAILURE=(OSError,ValueError,RuntimeError,zipfile.BadZipFile,DataSourceError,ShapelyError)


def natural_earth(cache,layer):
    url=NE+LAYERS[layer]+".zip"
    path=cache.file(url,"data.zip",20*MIB)
    return f"/vsizip/{path.resolve().as_posix()}", {
        "name":"Natural Earth 1:10m "+layer,"url":url,"license":"Public Domain"}


def country_info(cache,code):
    data=cache.file(GN+"countryInfo.txt","countries.txt",MIB).read_text(encoding="utf-8-sig")
    for line in data.splitlines():
        if line.startswith("#"):
            continue
        fields=line.split("\t")
        if len(fields)>=7 and code in fields[:2]:
            if not re.fullmatch("[A-Z]{2}",fields[0]) or not re.fullmatch("[A-Z]{3}",fields[1]):
                raise ValueError("Invalid country metadata")
            return dict(iso2=fields[0],iso3=fields[1],name=fields[4],capital=fields[5],areaKm2=float(fields[6] or 0))
    raise ValueError(f"ISO country code not found: {code}")


def boundary(cache,iso,report):
    try:
        info=json.loads(cache.file(GB+iso+"/ADM0/","metadata.json",MIB).read_text(encoding="utf-8"))
        license_name=info.get("boundaryLicense","")
        # Keep the standard artifact reusable without applying share-alike terms to adjoining layers.
        if (not re.search(r"\bcc\s*[- ]?\s*by\s*[- ]?\s*4\.0\b|attribution 4\.0|public domain|\bcc0\b",license_name,re.I)
                or re.search(r"\b(?:SA|NC|ND|Noncommercial|ShareAlike|NoDerivatives)\b",license_name,re.I)):
            raise SourceUnavailable(f"Boundary terms outside default profile: {license_name}")
        url=info["simplifiedGeometryGeoJSON"]
        doc=json.loads(cache.file(url,"boundary.geojson",8*MIB).read_text(encoding="utf-8"))
        land=union_all([make_valid(shape(f["geometry"])) for f in doc["features"]])
        if land.is_empty:
            raise ValueError("Empty boundary")
        return land,{"name":"geoBoundaries gbOpen ADM0","url":url,"license":license_name,
                     "credit":info.get("boundarySource","geoBoundaries"),"licenseUrl":info.get("licenseSource")}
    except (*EXPECTED_FAILURE,KeyError) as error:
        report["fallbacks"].append({"layer":"boundary","reason":str(error),"selected":"Natural Earth"})
        path,source=natural_earth(cache,"boundary")
        _,_,raw,(codes,)=read(path,columns=["ADM0_A3"],force_2d=True)
        geometry=union_all(from_wkb(raw[codes==iso]))
        if geometry.is_empty:
            raise SourceUnavailable("No compatible ADM0 boundary found")
        return make_valid(geometry),source


def settlements(cache,code):
    url=GN+code+".zip"
    path=cache.file(url,"settlements.zip",64*MIB)
    result=[]
    with zipfile.ZipFile(path) as archive,archive.open(code+".txt") as stream:
        for line in stream:
            fields=line.decode("utf-8").rstrip("\r\n").split("\t")
            if len(fields)<19 or fields[6]!="P" or fields[8]!=code:
                continue
            lat,lon=float(fields[4]),float(fields[5])
            if not (-90<=lat<=90 and -180<=lon<=180):
                continue
            result.append(dict(id=int(fields[0]),name=fields[1],lat=lat,lon=lon,featureCode=fields[7],
                               population=int(fields[14]) if fields[14].isdigit() and int(fields[14])>0 else None))
    return sorted(result,key=lambda record:(-(record["population"] or 0),record["id"])),{
        "name":"GeoNames populated places","url":url,"license":"CC BY","credit":"GeoNames"}


def plan(land,area_km2,budget):
    west,south,east,north=land.bounds
    wide=east-west>150 or north-south>95
    anchor=land.representative_point()
    crs=CRS.from_epsg(4087) if wide else CRS.from_proj4(
        f"+proj=laea +lat_0={anchor.y} +lon_0={anchor.x} +datum=WGS84 +units=m +type=crs")
    convert=Transformer.from_crs(4326,crs,always_xy=True)
    native=transform(land,convert.transform,interleaved=False)
    x0,y0,x1,y1=native.bounds
    margin=max(50,math.hypot(x1-x0,y1-y0)*.018)
    if wide:
        left,bottom=convert.transform(-180,-90)
        right,top=convert.transform(180,90)
        bounds=(max(left,x0-margin),max(bottom,y0-margin),min(right,x1+margin),min(top,y1+margin))
    else:
        bounds=(x0-margin,y0-margin,x1+margin,y1+margin)
    # Bound the raster working set before any data transfer. Smaller countries keep a finer level.
    target=max(400,min(3600,round(2900*(budget/(12*MIB))**.5)))
    extent=transform_bounds(crs,4326,*bounds)
    span=max(extent[2]-extent[0],extent[3]-extent[1],.007)
    top=min(12000,max(12,round(target/span)))
    levels=sorted({max(4,round(top*ratio)) for ratio in (.22,.48,1)})
    metres=max(bounds[2]-bounds[0],bounds[3]-bounds[1])
    grid=min(1400,max(128,round(metres/max(35,math.sqrt(max(area_km2,1))*1.12))))
    width=max(32,round(grid*(bounds[2]-bounds[0])/metres))
    height=max(32,round(grid*(bounds[3]-bounds[1])/metres))
    return crs,native,bounds,(width,height),levels


def layer_vectors(cache,land,report,sources):
    rendered={}
    for layer in ("roads","lakes","urban"):
        try:
            path,source=natural_earth(cache,layer)
            _,_,geometries,_=read(path,bbox=land.bounds,columns=[],force_2d=True)
            rendered[layer]=[g.intersection(land) for g in from_wkb(geometries) if g is not None and g.intersects(land)]
            sources.append(source)
            if not rendered[layer]:
                report["notes"].append(f"{layer}: no features in this source at this scale")
        except EXPECTED_FAILURE as error:
            rendered[layer]=[]
            report["missing"].append({"layer":layer,"reason":str(error)})
    water=[p for g in rendered["lakes"] for p in parts(g,"Polygon")]
    built=[p for g in rendered["urban"] for p in parts(g,"Polygon")]
    roads=[(line,1) for g in rendered["roads"] for line in parts(g,"LineString")]
    return water,built,roads


def coord(value,axis):
    return (("N" if value>=0 else "S")+f"{abs(value):02d}") if axis=="lat" else (
        ("E" if value>=0 else "W")+f"{abs(value):03d}")


def grid_cells(geometry,spacing):
    west,south,east,north=geometry.bounds
    for lat in range(math.floor(south/spacing)*spacing,math.ceil(north/spacing)*spacing,spacing):
        for lon in range(math.floor(west/spacing)*spacing,math.ceil(east/spacing)*spacing,spacing):
            if geometry.intersects(box(lon,lat,lon+spacing,lat+spacing)):
                yield lat,lon


def terrain(cache,land,native,crs,bounds,size,report,sources,dem_only=False):
    grid=from_bounds(*bounds,*size)
    region=rasterize([native],out_shape=size[::-1],transform=grid,dtype="uint8").astype(bool)
    raw=np.zeros(size[::-1],np.uint8)
    dem=np.full(size[::-1],np.nan,np.float32)
    for name,spacing,data,method,fill in (("landCover",3,raw,Resampling.nearest,0),("elevation",1,dem,Resampling.bilinear,np.nan)):
        if dem_only and name=="landCover":
            continue
        cells=list(grid_cells(land,spacing))
        count_limit=36
        for n,(lat,lon) in enumerate(cells[:count_limit]):
            progress.emit(name,n,min(len(cells),count_limit))
            directory=coord(lat,"lat")+coord(lon,"lon")
            url=WC.format(tile=directory) if name=="landCover" else DEM.format(
                stem=f"Copernicus_DSM_COG_30_{coord(lat,'lat')}_00_{coord(lon,'lon')}_00_DEM")
            try:
                if name=="elevation":
                    try:
                        cache.prefill_small_raster(url)
                    except EXPECTED_FAILURE:
                        pass  # Keep the windowed path available even if bulk prefill will not fit.
                warp_window(cache,url,bounds,data,grid,method,crs,nodata=fill)
            except EXPECTED_FAILURE as error:
                report["missing"].append({"layer":name,"tile":directory,"reason":str(error)[:350]})
                if cache.remaining<=0:
                    break
        progress.emit(name,min(len(cells),count_limit),min(len(cells),count_limit))
        if len(cells)>count_limit:
            report["missing"].append({"layer":name,"reason":f"{len(cells)-count_limit} cells exceed the per-layer cell limit"})
        valid=np.isfinite(data) if name=="elevation" else data!=0
        coverage=float(np.count_nonzero(valid&region)/max(1,np.count_nonzero(region)))
        report["coverage"][name]=round(coverage,4)
        if coverage<.98:
            report["missing"].append({"layer":name,"reason":f"Valid cells cover {coverage:.1%} of the country grid"})
        if coverage:
            sources.append({"name":"ESA WorldCover 2021 v200","url":"https://esa-worldcover.org/en/data-access",
                            "license":"CC BY 4.0","credit":"© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium"}
                           if name=="landCover" else
                           {"name":"Copernicus DEM GLO-90","url":"https://registry.opendata.aws/copernicus-dem/",
                            "license":"Copernicus DEM GLO-90 License","credit":"Modified WorldDEM-90. Before distribution include the full notice in the adapted-data clause of the GLO-90 licence."})
    labels=np.zeros_like(raw)
    for code,kind in {10:"wood",20:"shrubs",30:"grass",40:"field",50:"urban",60:"bare",
                      80:"water",90:"grass",95:"wood",100:"bare"}.items():
        labels[raw==code]=list(COLORS).index(kind)+1
    return labels,dem


def center(land,places,capital):
    for place in sorted(places,key=lambda p:(p["featureCode"]!="PPLC",p["name"].casefold()!=capital.casefold(),-(p["population"] or 0))):
        point=Point(place["lon"],place["lat"])
        if land.covers(point):
            return point,place["name"]
    return land.representative_point(),"country interior"


def mgrs(point):
    x,y=point.x,point.y
    if not -80<=y<84:
        raise SourceUnavailable("Sentinel-2 MGRS imagery is unavailable above UTM latitude limits")
    zone=min(60,max(1,math.floor((x+180)/6)+1))
    if 56<=y<64 and 3<=x<12:
        zone=32
    elif 72<=y<84 and 0<=x<42:
        zone=31 if x<9 else 33 if x<21 else 35 if x<33 else 37
    easting,northing=Transformer.from_crs(4326,(32600 if y>=0 else 32700)+zone,always_xy=True).transform(x,y)
    band="CDEFGHJKLMNPQRSTUVWXX"[int((y+80)//8)]
    column=("ABCDEFGH","JKLMNPQR","STUVWXYZ")[(zone-1)%3][int(easting//100000)-1]
    row="ABCDEFGHJKLMNPQRSTUV"[(int(northing//100000)+(5 if zone%2==0 else 0))%20]
    return f"{zone:02d}{band}{column}{row}"


def photos(cache,output,land,info,crs,places,catalog,report,registry):
    point,name=center(land,places,info["capital"])
    providers=json.loads(registry.read_text(encoding="utf-8"))["aerial"]
    tiles={}
    recipe={}
    for mode in ("ultra","nasa"):
        aerial=providers.get(info["iso2"],[])
        candidates=[None] if mode=="ultra" else aerial
        if not candidates:
            report["missing"].append({"layer":mode,"reason":"No verified open aerial adapter in the source registry"})
            continue
        for provider in candidates:
            try:
                photo_crs=CRS.from_user_input(provider["crs"]) if provider else crs
                a,b=Transformer.from_crs(4326,photo_crs,always_xy=True).transform(point.x,point.y)
                side,step=(5000,10) if mode=="ultra" else (1200,1)
                bounds=(round(a)-side/2,round(b)-side/2,round(a)+side/2,round(b)+side/2)
                px=side//step
                grid=from_bounds(*bounds,px,px)
                to_world=Transformer.from_crs(photo_crs,4326,always_xy=True)
                clip=land.intersection(transform(box(*bounds),to_world.transform,interleaved=False))
                if clip.is_empty:
                    raise SourceUnavailable("The selected window does not intersect the country")
                if provider:
                    params=urlencode(dict(service="WMS",version="1.1.1",request="GetMap",layers=provider["layer"],styles="",
                                          srs=photo_crs.to_string(),bbox=",".join(map(str,bounds)),width=px,height=px,format="image/png"))
                    joiner="&" if "?" in provider["service"] else "?"
                    image=cache.file(provider["service"]+joiner+params,"orthophoto.png",6*MIB)
                    with Image.open(image) as im:
                        if im.size!=(px,px):
                            raise SourceUnavailable("Unexpected response image dimensions")
                        rgb=np.asarray(im.convert("RGB"))
                    used={k:provider[k] for k in ("name","url","license","credit")}
                else:
                    rgb=np.empty((px,px,3),np.uint8)
                    ids=sorted({mgrs(Point(*to_world.transform(x,y))) for x,y in [(a,b),(bounds[0],bounds[1]),
                                  (bounds[0],bounds[3]),(bounds[2],bounds[1]),(bounds[2],bounds[3])]})
                    for channel,band in enumerate(("B04","B03","B02")):
                        values=np.zeros((px,px),np.uint16)
                        for group in ids:
                            for suffix in ("0_0","0_1","1_0","1_1"):
                                url=f"{MOSAIC}/{group}_{suffix}/{band}.tif"
                                try:
                                    warp_window(cache,url,bounds,values,grid,Resampling.bilinear,photo_crs,source_nodata=0)
                                except EXPECTED_FAILURE:
                                    continue
                                if np.count_nonzero(values)>values.size*.98:
                                    break
                            if np.count_nonzero(values)>values.size*.98:
                                break
                        if np.count_nonzero(values)<values.size*.98:
                            raise SourceUnavailable(f"Sentinel-2 window incomplete for {','.join(ids)}")
                        rgb[:,:,channel]=np.uint8(np.clip((values.astype(np.float32)-150)/3100,0,1)**.78*255)
                    used={"name":"Sentinel-2 Quarterly Cloudless Mosaics 2025 Q2",
                          "url":"https://source.coop/tge-labs/sentinel-2-quarterly-cloudless-mosaics",
                          "license":"Copernicus Sentinel Data Terms","credit":"Modified Copernicus Sentinel data 2025"}
                if np.std(rgb)<4:
                    raise SourceUnavailable("Imagery response is nearly uniform")
                extent=transform_bounds(photo_crs,4326,*bounds)
                top=round(px/max(extent[2]-extent[0],extent[3]-extent[1]))
                meta=archive(output,info["iso2"].lower(),mode,rgb,grid,bounds,clip,
                             (round(top/5),round(top/2),top),used["name"],{"en":name,"ru":name},
                             top,used["credit"],photo_crs)
                if meta["bytes"]>4*MIB:
                    (output/meta["archive"]).unlink()
                    raise SourceUnavailable("Preview archive exceeds the 4 MiB package limit")
                tiles[mode]=meta
                recipe[mode]={"archive":meta["archive"],"catalog":"photos.json","sources":[used,catalog]}
                report["imagery"][mode]={"center":name,"windowMeters":side,"metersPerPixel":step,"bytes":meta["bytes"]}
                break
            except EXPECTED_FAILURE as error:
                report["missing"].append({"layer":mode,"reason":str(error)[:350]})
    if tiles:
        dump(output/"photos.json",tiles)
    return recipe


def generate(args,target):
    report={"schema":1,"missing":[],"fallbacks":[],"notes":[],"coverage":{},"imagery":{}}
    shared=Cache(args.cache/"http",args.offline,args.source_mib*MIB)
    photo=Cache(args.cache/"http",args.offline,args.photo_source_mib*MIB)
    try:
        info=country_info(shared,args.iso)
        identifier=info["iso2"].lower()
        print(f"{info['name']}: boundaries and populated places",flush=True)
        land,boundary_source=boundary(shared,info["iso3"],report)
        sources=[boundary_source, {"name":"GeoNames country metadata", "url":GN+"countryInfo.txt",
                                  "license":"CC BY", "credit":"GeoNames"}]
        try:
            places,place_source=settlements(shared,info["iso2"])
            sources.append(place_source)
            if not places:
                raise SourceUnavailable("No populated places in the country dump")
        except EXPECTED_FAILURE as error:
            places=[]
            report["missing"].append({"layer":"settlements","reason":str(error)})
        report.update(country=info,settlements=len(places),missingPopulation=sum(p["population"] is None for p in places))
        report["settlementClasses"]=dict(Counter(p["featureCode"] for p in places))
        dump(target/"settlements.json",places)
        dump(target/"boundary.geojson",{"type":"FeatureCollection","features":[
            {"type":"Feature","geometry":mapping(land),"properties":{"iso":info["iso3"]}}]})
        budget=args.standard_mib*MIB
        crs,native,bounds,size,levels=plan(land,info["areaKm2"],budget)
        report["mapPlan"]={"crs":crs.to_string(),"bounds":bounds,"inputPixels":size,"densities":levels,"standardBudgetBytes":budget}
        print(f"{info['name']}: cover and relief, grid {size[0]} x {size[1]}",flush=True)
        water,built,roads=layer_vectors(shared,land,report,sources)
        labels,dem=terrain(shared,land,native,crs,bounds,size,report,sources)
        from terrain3d import write_terrain
        grid_size = getattr(args,"terrain_size",1025)
        hq_labels,hq_dem = labels,dem
        if grid_size>1025:
            hq_report={"coverage":{},"missing":[]}
            _,hq_dem=terrain(shared,land,native,crs,bounds,(grid_size,grid_size),hq_report,[],dem_only=True)
            hq_report["coverage"]["landCover"]=report["coverage"]["landCover"]
            report["terrain3D"]=hq_report
            print("3D coverage",hq_report["coverage"],flush=True)
        write_terrain(target/'terrain.wbs',land,roads,water,bounds,crs,hq_labels,hq_dem,grid_size)
        del hq_labels,hq_dem
        low=map_style("low",True)
        vector={"border":flattened_path(land.simplify(.00008,preserve_topology=True),"Polygon"),
                "water":"".join(flattened_path(p,"Polygon") for p in water),
                "roads":["","".join(flattened_path(line,"LineString") for line,_ in roads),""]}
        recipe={"id":identifier,"version":1,
                "standard":{"catalog":"map.json","boundary":"boundary.geojson",
                            "data":["settlements.json"],"trees":[{"path":f"map-tiles/{identifier}","prefix":f"map-tiles/{identifier}"}],
                            "sources":sources}}
        if args.photos=="adaptive":
            print(f"{info['name']}: adaptive country imagery",flush=True)
            cities=sorted(places,key=lambda p:(p["name"].casefold()!=info["capital"].casefold(),-(p["population"] or 0)))
            if args.cities_file:
                data=json.loads(args.cities_file.read_text(encoding="utf-8"))
                data=data["cities"] if isinstance(data,dict) else data
                cities=[{**city,"name":city.get("en",city.get("name"))} for city in data]
            try:
                recipe.update(generate_imagery(photo,target,land,info,cities,args.providers,MOSAIC,mgrs,
                                               boundary_source,report,args.ultra_mib*MIB,args.photo_cities))
            except EXPECTED_FAILURE as error:
                report["missing"].append({"layer":"ultra","reason":str(error)[:350]})
                print(f"{info['name']}: {error}",flush=True)
        elif args.photos=="preview":
            print(f"{info['name']}: bounded photo previews",flush=True)
            recipe.update(photos(photo,target,land,info,crs,places,boundary_source,report,args.providers))
        else:
            report["notes"].append("Photo previews disabled by command line")
        dump(target/"recipe.json",{"countries":[recipe]})
        output=target/"map-tiles"/identifier
        for attempt in range(4):
            if output.exists():
                # This directory belongs to the new, temporary build, outside the final output.
                shutil.rmtree(output)
            tiles=compile_tiles(output,crs,bounds,labels,dem,land,water,roads,built,levels=levels)
            tiles.update(vector=vector,colors={mode:{"outside":map_style(mode,True)["outside"]} for mode in ("low","medium","high")},
                         ink={name:low[name] for name in ("land","border","water","water_edge","road")})
            dump(target/"map.json",tiles)
            progress.emit("pack")
            build(target/"recipe.json",target/"packages")
            progress.emit("verify")
            result=verify(target/"packages")
            standard=result["packs"][f"wb_{identifier}_standard"]["bytes"]
            if standard<=budget:
                break
            levels=sorted({max(4,round(level*.72)) for level in levels})
        else:
            raise ValueError(f"The standard data cannot fit in {args.standard_mib} MiB")
        # Keep the recipe reusable and the tile bytes only in their verified owner archives.
        for mode,pack_name in result["countries"][identifier]["packs"].items():
            recipe[mode].update(manifest="packages/manifest.json",pack=pack_name)
            if mode!="standard":
                (target/recipe[mode].pop("archive")).unlink()
            else:
                for field in ("trees","catalog","boundary","data"):
                    del recipe[mode][field]
        shutil.rmtree(output.parent)
        dump(target/"recipe.json",{"countries":[recipe]})
        report["mapPlan"]["densities"]=levels
        report["packages"]={name:{"bytes":pack["bytes"],"sha256":pack["sha256"]} for name,pack in result["packs"].items()}
    finally:
        report["transfers"]={"standardBytes":shared.downloaded,"photoBytes":photo.downloaded,"offline":args.offline}
        dump(target/"report.json",report)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("iso",type=str.upper,help="ISO alpha-2 or alpha-3")
    parser.add_argument("--output",type=Path,default=ROOT/"output")
    parser.add_argument("--cache",type=Path,default=Path(os.environ.get("LOCALAPPDATA",Path.home()/".cache"))/"WorldBuilderStudio"/"cache")
    parser.add_argument("--providers",type=Path,default=ROOT/"geo-providers.json")
    parser.add_argument("--offline",action="store_true")
    parser.add_argument("--photos",choices=("none","preview","adaptive"),default="none")
    parser.add_argument("--ultra-mib",type=int,choices=range(2,33),default=12)
    parser.add_argument("--photo-cities",type=int,choices=range(0,26),default=4)
    parser.add_argument("--cities-file",type=Path,help="Optional JSON list of cities, in priority order")
    parser.add_argument("--terrain-size",type=int,choices=(1025,2049,4097),default=1025)
    parser.add_argument("--standard-mib",type=int,choices=range(2,33),default=12)
    parser.add_argument("--source-mib",type=int,choices=range(16,257),default=96)
    parser.add_argument("--photo-source-mib",type=int,choices=range(1,257),default=160)
    args=parser.parse_args()
    if not re.fullmatch(r"[A-Z]{2,3}",args.iso):
        parser.error("Supply an ISO alpha-2 or alpha-3 code")
    args.output.mkdir(parents=True,exist_ok=True)
    target=args.output/args.iso.lower()
    if target.exists():
        parser.error(f"Output already exists: {target}. Use another --output directory.")
    with tempfile.TemporaryDirectory(prefix=".geo-build-",dir=args.output) as work:
        stage=Path(work)/"country"
        stage.mkdir()
        try:
            generate(args,stage)
        except EXPECTED_FAILURE as error:
            report=stage/"report.json"
            if report.exists():
                failure=json.loads(report.read_text(encoding="utf-8"))
                failure["error"]=str(error)
                dump(args.output/(args.iso.lower()+"-error.json"),failure)
            print(f"Geo Builder: {error}",file=sys.stderr)
            return 1
        stage.rename(target)
    print(target)
    return 0


if __name__=="__main__":
    sys.stdout.reconfigure(errors="backslashreplace")
    sys.exit(main())
