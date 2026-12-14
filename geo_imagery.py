"""Country satellite and city orthophoto pyramids on an aligned geographic grid."""
import io
import json
import math
from pathlib import Path
from urllib.parse import urlencode
from urllib.error import HTTPError
import zipfile

import numpy as np
from PIL import Image, ImageFilter
from pyproj import CRS, Geod, Transformer
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.transform import from_origin
from rasterio.warp import reproject
from shapely import transform
from shapely.geometry import Point, box

from geo_sources import MIB, SourceUnavailable, dump, warp_window

TILE=256
GUTTER=1
WGS84=CRS.from_epsg(4326)
GEOD=Geod(ellps="WGS84")
SENTINEL={"name":"Sentinel-2 Quarterly Cloudless Mosaics 2025 Q2",
          "url":"https://source.coop/tge-labs/sentinel-2-quarterly-cloudless-mosaics",
          "license":"Copernicus Sentinel Data Terms","credit":"Modified Copernicus Sentinel data 2025"}


def meters_per_degree(lat):
    return (GEOD.inv(0,lat,1,lat)[2], GEOD.inv(0,lat-.5,0,lat+.5)[2])


def country_resolution(area_km2, budget):
    # 0.32 bytes per visible pixel plus lower levels, sea margin and ZIP headers.
    return max(30,math.ceil(math.sqrt(max(1,area_km2)*1e6*.55/budget)/5)*5)


def source_resolution(area_km2, budget):
    # COG block granularity and RGB overview reads have transfer overhead beyond
    # the visible land pixels. Reserve room for a complete base before city crops.
    return math.ceil(math.sqrt(max(1,area_km2)*1e6*30/budget)/5)*5


def grid(bounds, steps, anchor):
    dx,dy=steps
    left,top=anchor
    x0=math.floor((bounds[0]-left)/dx)
    y0=math.floor((top-bounds[3])/dy)
    x1=math.ceil((bounds[2]-left)/dx)
    y1=math.ceil((top-bounds[1])/dy)
    return from_origin(left+x0*dx,top-y0*dy,dx,dy),(y1-y0,x1-x0)


def grid_bounds(affine, shape):
    h,w=shape
    return affine.c,affine.f+h*affine.e,affine.c+w*affine.a,affine.f


def groups_for(land, mgrs):
    west,south,east,north=land.bounds
    if east-west>180 or south < -80 or north >= 84:
        raise SourceUnavailable("Satellite coverage needs regional source grids for this extent")
    # Sample an overlapping neighbourhood so narrow islands and UTM seams are represented.
    nearby=land.buffer(.20)
    ids=set()
    for lat in np.arange(max(-79.99,south-.18),min(83.99,north+.30),.18):
        for lon in np.arange(max(-179.99,west-.24),min(179.99,east+.32),.24):
            point=Point(lon,lat)
            if nearby.covers(point):
                ids.add(mgrs(point))
    return sorted(ids)


def satellite(cache, mosaic, groups, geometry, affine, shape):
    bounds=grid_bounds(affine,shape)
    land=rasterize([geometry],out_shape=shape,transform=affine,dtype="uint8").astype(bool)
    rgb=np.zeros((*shape,3),np.uint8)
    valid=land.copy()
    for index,band in enumerate(("B04","B03","B02")):
        samples=np.zeros(shape,np.uint16)
        for group in groups:
            for suffix in ("0_0","0_1","1_0","1_1"):
                url=f"{mosaic}/{group}_{suffix}/{band}.tif"
                if (cache.folder(url)/"missing-sentinel").exists():
                    continue
                try:
                    warp_window(cache,url,bounds,samples,affine,Resampling.bilinear,WGS84,
                                source_nodata=0,overview=True)
                except HTTPError as error:
                    if error.code==404:
                        (cache.folder(url)/"missing-sentinel").touch()
                        continue
                    if error.code==403:
                        continue
                    raise
                except (OSError,ValueError,RuntimeError) as error:
                    # Rasterio may wrap errors from the Python file opener. Do not
                    # accept its partly filled output as a verified country layer.
                    if cache.remaining<=0:
                        raise SourceUnavailable("Satellite transfer budget exhausted") from error
                    continue
            if np.all(samples[land]):
                break
        valid &= samples!=0
        rgb[:,:,index]=np.uint8(np.clip((samples.astype(np.float32)-150)/3100,0,1)**.78*255)
    filled=np.count_nonzero(land&~valid)
    if not land.any() or filled>np.count_nonzero(land)*.0005:
        raise SourceUnavailable(f"Full satellite coverage unavailable ({filled:,} missing land pixels)")
    # Repair isolated resampling/nodata seams with the nearest recorded sample.
    # The bound prevents extending an image over a real gap in source coverage.
    for _ in range(2):
        if np.all(valid[land]):
            break
        before=valid.copy()
        for target,neighbor in ((np.s_[1:,:],np.s_[:-1,:]),(np.s_[:-1,:],np.s_[1:,:]),
                                (np.s_[:,1:],np.s_[:,:-1]),(np.s_[:,:-1],np.s_[:,1:])):
            holes=land[target]&~valid[target]&before[neighbor]
            rgb[target][holes]=rgb[neighbor][holes]
            valid[target][holes]=True
    if not np.all(valid[land]):
        raise SourceUnavailable("A source coverage gap exceeds the two-pixel resampling allowance")
    return rgb,land,filled


def sample_image(rgb, source, target, shape):
    output=np.zeros((*shape,3),np.uint8)
    for band in range(3):
        reproject(np.ascontiguousarray(rgb[:,:,band]),output[:,:,band],src_transform=source,src_crs=WGS84,
                  dst_transform=target,dst_crs=WGS84,resampling=Resampling.bilinear)
    return output


def matched_colors(rgb, alpha, base):
    overlap=(alpha>25)&np.any(base,axis=2)
    if not overlap.any():
        raise SourceUnavailable("Detail image has no overlap with the country base")
    delta=np.clip(np.median(base[overlap].astype(np.int16)-rgb[overlap],axis=0),-24,24)
    return np.clip(rgb+delta,0,255).astype(np.uint8)


def blend_colors(rgb, alpha, base, pixels):
    adjusted=matched_colors(rgb,alpha,base)
    local=np.asarray(Image.fromarray(adjusted).filter(ImageFilter.GaussianBlur(max(2,pixels))))
    shift=np.clip(base.astype(np.int16)-local,-36,36)
    weight=(1-alpha.astype(np.float32)/255)**2*np.any(base,axis=2)
    return np.uint8(np.clip(adjusted+shift*weight[:,:,None],0,255))


def feather(x,y,bounds,transition):
    west,south,east,north=bounds
    u=(2*x-west-east)/(east-west)
    v=(2*y-south-north)/(north-south)
    t=np.clip((1-np.hypot(u,v))/transition,0,1)
    return t*t*(3-2*t)


def add_levels(archive, mode, rgb, alpha, source, bounds, steps, anchor, factors, first):
    levels=[]
    for offset,factor in enumerate(factors):
        affine,shape=grid(bounds,(steps[0]*factor,steps[1]*factor),anchor)
        if affine==source and rgb.shape[:2]==shape:
            colors,opacity=rgb,alpha
        else:
            colors=sample_image(rgb,source,affine,shape)
            opacity=np.zeros(shape,np.uint8)
            reproject(alpha,opacity,src_transform=source,src_crs=WGS84,dst_transform=affine,
                      dst_crs=WGS84,resampling=Resampling.max)
        h,w=shape
        columns,rows=math.ceil(w/TILE),math.ceil(h/TILE)
        image=np.dstack((colors,opacity))
        padded=np.pad(image,((GUTTER,rows*TILE-h+GUTTER),(GUTTER,columns*TILE-w+GUTTER),(0,0)),mode="constant")
        names=[]
        index=first+offset
        for row in range(rows):
            for col in range(columns):
                x,y=col*TILE,row*TILE
                if not opacity[y:y+TILE,x:x+TILE].any():
                    continue
                key=f"{col}-{row}"
                data=io.BytesIO()
                Image.fromarray(padded[y:y+TILE+2*GUTTER,x:x+TILE+2*GUTTER]).save(
                    data,format="WEBP",quality=82,method=3,exact=True)
                archive.writestr(f"{index}/{key}.webp",data.getvalue())
                names.append(key)
        levels.append(dict(index=index,west=affine.c,north=affine.f,stepX=affine.a,stepY=-affine.e,
                           columns=columns,rows=rows,files={mode:names}))
    return levels


def city_image(cache, provider, place, land, steps, anchor, parent, parent_grid):
    crs=CRS.from_user_input(provider["crs"])
    to_local=Transformer.from_crs(WGS84,crs,always_xy=True).transform
    to_world=Transformer.from_crs(crs,WGS84,always_xy=True).transform
    lon,lat=place["lon"],place["lat"]
    a,b=to_local(lon,lat)
    # Keep the same canonical WMS query as the former 1.2 km capital preview.
    source_bounds=(round(a)-600.0,round(b)-600.0,round(a)+600.0,round(b)+600.0)
    params=urlencode(dict(service="WMS",version="1.1.1",request="GetMap",layers=provider["layer"],styles="",
                          srs=crs.to_string(),bbox=",".join(map(str,source_bounds)),width=1200,height=1200,format="image/png"))
    joiner="&" if "?" in provider["service"] else "?"
    image=cache.file(provider["service"]+joiner+params,"orthophoto.png",6*MIB)
    with Image.open(image) as im:
        if im.size!=(1200,1200):
            raise SourceUnavailable("Unexpected orthophoto dimensions")
        raw=np.asarray(im.convert("RGB"))
    if np.std(raw)<4:
        raise SourceUnavailable("Orthophoto is nearly uniform")
    footprint=transform(box(*source_bounds),to_world,interleaved=False)
    affine,shape=grid(footprint.bounds,steps,anchor)
    rgb=np.zeros((*shape,3),np.uint8)
    for channel in range(3):
        reproject(np.ascontiguousarray(raw[:,:,channel]),rgb[:,:,channel],src_crs=crs,
                  src_transform=from_origin(source_bounds[0],source_bounds[3],1,1),dst_crs=WGS84,
                  dst_transform=affine,resampling=Resampling.bilinear)
    rows,cols=np.indices(shape,dtype=np.float32)
    x,y=to_local(affine.c+(cols+.5)*affine.a,affine.f+(rows+.5)*affine.e)
    opacity=feather(x,y,source_bounds,.54)*rasterize([land],out_shape=shape,transform=affine,dtype="uint8")
    base=sample_image(parent,parent_grid,affine,shape)
    alpha=np.uint8(opacity*255)
    pixel_metres=steps[0]*meters_per_degree(lat)[0]
    return blend_colors(rgb,alpha,base,26/pixel_metres),alpha,affine,footprint.bounds


def satellite_window(cache, mosaic, mgrs, place, land, steps, anchor, metric, parent, parent_grid):
    x,y=place["lon"],place["lat"]
    dx,dy=(2500/v for v in metric)
    bounds=(x-dx,y-dy,x+dx,y+dy)
    local=land.intersection(box(*bounds))
    affine,shape=grid(bounds,steps,anchor)
    image,covered,_=satellite(cache,mosaic,groups_for(local,mgrs),local,affine,shape)
    rows,cols=np.ogrid[:shape[0],:shape[1]]
    opacity=feather(affine.c+(cols+.5)*affine.a,affine.f+(rows+.5)*affine.e,bounds,.48)
    alpha=np.uint8(covered*opacity*255)
    base=sample_image(parent,parent_grid,affine,shape)
    return blend_colors(image,alpha,base,65/(steps[0]*metric[0])),alpha,affine,bounds


def generate_imagery(cache,dest,land,info,places,registry,mosaic,mgrs,boundary_source,report,budget,city_count):
    code=info["iso2"].lower()
    # One shared reference latitude per country keeps all levels and city crops aligned.
    latitude=(land.bounds[1]+land.bounds[3])/2
    metric=meters_per_degree(latitude)
    storage_target=country_resolution(info["areaKm2"],budget)
    source_target=source_resolution(info["areaKm2"],cache.remaining+cache.downloaded)
    meters=max(storage_target,source_target)
    bounds=land.bounds
    anchor=(bounds[0],bounds[3])
    groups=groups_for(land,mgrs)
    ultra=dest/f"{code}-ultra.zip"
    last_error=None
    for _ in range(4):
        steps=tuple(meters/v for v in metric)
        affine,shape=grid(bounds,steps,anchor)
        if shape[0]*shape[1]>36_000_000:
            meters=math.ceil(meters*math.sqrt(shape[0]*shape[1]/35_000_000))
            continue
        print(f"{info['name']}: satellite base {meters} m, {len(groups)} MGRS cells",flush=True)
        try:
            parent,covered,filled=satellite(cache,mosaic,groups,land,affine,shape)
        except SourceUnavailable as error:
            last_error=error
            if "budget" not in str(error) and not cache.offline:
                raise
            # A coarser COG overview can already be cached or cheaper to transfer.
            meters=math.ceil(meters*1.6)
            continue
        # Keep an overview over the whole country even at the minimum budget.
        with zipfile.ZipFile(ultra,"w",compression=zipfile.ZIP_STORED) as archive:
            levels=add_levels(archive,"ultra",parent,np.uint8(covered)*255,affine,bounds,steps,anchor,(4,2,1),0)
        if ultra.stat().st_size<=budget:
            break
        ultra.unlink()
        meters=math.ceil(meters*1.4)
    else:
        raise last_error or SourceUnavailable("A complete country pyramid exceeds the configured storage budget")
    def catalog(kind,area,stacks,credits,max_zoom):
        return dict(model="satellite-v2",kind=kind,tile=TILE,gutter=GUTTER,bounds=list(area),
                    referenceLatitude=latitude,layers=stacks,source=" / ".join(s["name"] for s in credits),
                    credit=" / ".join(s.get("credit",s["name"]) for s in credits),maxZoom=max_zoom)
    stacks=[dict(id="country",bounds=list(bounds),levels=levels)]
    patch_steps=tuple(v/2**max(0,math.floor(math.log2(meters/10))) for v in steps)
    if patch_steps!=steps:
        for place in places[:city_count]:
            if budget-ultra.stat().st_size<256*1024:
                break
            try:
                rgb,alpha,local_grid,area=satellite_window(cache,mosaic,mgrs,place,land,patch_steps,
                                                            anchor,metric,parent,affine)
                encoded=io.BytesIO()
                with zipfile.ZipFile(encoded,"w") as archive:
                    lods=add_levels(archive,"ultra",rgb,alpha,local_grid,area,patch_steps,anchor,(2,1),3+2*(len(stacks)-1))
                if ultra.stat().st_size+len(encoded.getbuffer())>budget:
                    continue
                with zipfile.ZipFile(encoded) as incoming, zipfile.ZipFile(ultra,"a") as archive:
                    for item in incoming.namelist():
                        archive.writestr(item,incoming.read(item))
                stacks.append(dict(id=str(place["id"]),name=place["name"],bounds=list(area),levels=lods))
            except (OSError,ValueError,RuntimeError) as error:
                report["missing"].append({"layer":"ultra-detail","city":place["name"],"reason":str(error)[:240]})
    base=catalog("country",bounds,stacks,[SENTINEL],.85/(patch_steps[0] if len(stacks)>1 else steps[0]))
    result={"ultra":{"archive":ultra.name,"catalog":"photos.json","sources":[SENTINEL,boundary_source]}}
    catalogs={"ultra":base}
    report["imagery"]["ultra"]={"coverage":"country","landCoverage":1,"metersPerPixel":meters,"seamPixels":int(filled),
                                "storageTarget":storage_target,"sourceTarget":source_target,"bytes":ultra.stat().st_size,
                                "groups":groups,"detailedCities":[s["name"] for s in stacks[1:]]}
    providers=json.loads(Path(registry).read_text(encoding="utf-8"))["aerial"].get(info["iso2"],[])
    windows=[];sources=[]
    if city_count and providers:
        # Use the supplied city list order, or the caller's ranked settlements.
        detail_steps=tuple(v/(2**max(0,round(math.log2(meters)))) for v in steps)
        cinematic=dest/f"{code}-nasa.zip"
        with zipfile.ZipFile(cinematic,"w",compression=zipfile.ZIP_STORED) as archive:
            for place in places[:city_count]:
                for provider in providers:
                    try:
                        rgb,alpha,city_grid,area=city_image(cache,provider,place,land,detail_steps,anchor,parent,affine)
                    except (OSError,ValueError,RuntimeError) as error:
                        report["missing"].append({"layer":"nasa","city":place["name"],"reason":str(error)[:240]})
                        continue
                    lods=add_levels(archive,"nasa",rgb,alpha,city_grid,area,detail_steps,anchor,(4,2,1),3*len(windows))
                    windows.append(dict(id=str(place["id"]),name=place["name"],bounds=list(area),levels=lods))
                    credit={k:provider[k] for k in ("name","url","license","credit")}
                    if credit not in sources:
                        sources.append(credit)
                    break
        if windows:
            catalogs["nasa"]=catalog("city",bounds,windows,sources,.85/detail_steps[0])
            result["nasa"]={"archive":cinematic.name,"catalog":"photos.json","sources":[*sources,boundary_source],
                            "requires":[f"wb_{code}_ultra"]}
            report["imagery"]["nasa"]={"cities":[w["name"] for w in windows],"bytes":cinematic.stat().st_size}
        else:
            cinematic.unlink()
    elif city_count:
        report["missing"].append({"layer":"nasa","reason":"No verified regional orthophoto adapter"})
    dump(dest/"photos.json",catalogs)
    return result
