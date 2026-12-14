"""Vector paths and WebP tile rendering."""
from io import BytesIO
import hashlib
import progress
import math
from math import ceil, floor
import zipfile

import numpy as np
from PIL import Image, ImageColor, ImageDraw
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.transform import from_bounds
from rasterio.warp import reproject, transform_bounds

COLORS = {
    "wood": (32, 140, 80), "shrubs": (123, 160, 37), "grass": (163, 185, 45),
    "field": (223, 149, 39), "orchard": (183, 80, 133), "bare": (175, 123, 79),
    "urban": (177, 72, 55), "water": (25, 125, 225),
}
PRESETS={
    "low": {
        "outside":"#080f1b","land":"#101e30","grid":"#2c4260","border":"#7addd7",
        "water":"#214e76","water_edge":"#3b83ae","road":["#9dbee4","#607c9e","#324966","#263950"],
        "road_casing":"#101c2c","label":"#d8e8f7","halo":"#101a2a","building":None,
    },
    "medium": {
        "outside":"#111f23","land":"#293a37","grid":None,"border":"#9ed4b5",
        "water":"#286889","water_edge":"#4698b8","road":["#e3d7aa","#c4ba91","#897f66","#62685a"],
        "road_casing":"#263331","label":"#fbf0d6","halo":"#23362f","building":None,
        "cover":{"wood":"#2d6350","shrubs":"#537359","grass":"#506043","field":"#a69362","orchard":"#927963",
                 "bare":"#887e6d","urban":"#866f60","water":"#286889"}, "cover_edge":"#263930",
    },
    "high": {
        "outside":"#b3b5a6","land":"#e5ddc6","grid":None,"border":"#4b7c77",
        "water":"#68a7bc","water_edge":"#3c7d93","road":["#fff2ca","#fcf8e8","#f9f3e4","#f6f0dd"],
        "road_casing":"#8a7963","label":"#303e37","halo":"#f4ecd9","building":"#776561",
        "cover":{"wood":"#7f9f70","shrubs":"#a3b384","grass":"#c3c79a","field":"#d9c787","orchard":"#cca981",
                 "bare":"#c4afa0","urban":"#c6ae9c","water":"#68a7bc"}, "cover_edge":"#8c8169",
    }
}

def map_style(mode, overview=False):
    style=PRESETS[mode]
    if not overview:
        return style
    if mode=="high":
        return {**style,"outside":"#98a39a","land":"#d5c9a8","border":"#36665f",
                "water":"#4593b1","water_edge":"#286279",
                "road":["#fff4ca","#fff4dc","#eae3cd","#f6f0dd"],"road_casing":"#89745a",
                "cover":{**style["cover"],"wood":"#71905f","shrubs":"#94a174","grass":"#acb489",
                         "field":"#ccb970","urban":"#b39680","water":"#4593b1"}}
    if mode=="medium":
        return {**style,"cover":{**style["cover"],"wood":"#2e6954","field":"#af9962","urban":"#937869"},
                "road":["#f0dfb1","#cfc095","#897f66","#62685a"]}
    return {**style,"road":["#b3d0ee","#748eae","#324966","#263950"]}

def parts(geometry,kind):
    if geometry.is_empty:
        return
    if geometry.geom_type==kind:
        yield geometry
    elif hasattr(geometry,"geoms"):
        for child in geometry.geoms:
            yield from parts(child,kind)

def coordinate_path(points,project,closed=False):
    return "M"+"L".join(f"{x:.1f},{y:.1f}" for x,y in (project(*p[:2]) for p in points))+("Z" if closed else "")

def poly_path(geometry,project):
    return "".join(coordinate_path(r.coords,project,True) for poly in parts(geometry,"Polygon")
                   for r in (poly.exterior,*poly.interiors))
TILE=512

LEVELS=(1024,2560,5120)

def flattened_path(geometry,kind):
    def pixel(lon,lat):
        return round(lon*10000,1),round(-lat*10000,1)
    if kind=="Polygon":
        return poly_path(geometry,pixel)
    return "".join(coordinate_path(line.coords,pixel) for line in parts(geometry,"LineString"))

def draw_roads(bitmap,roads,western,northern,resolution,palette):
    stroke=ImageDraw.Draw(bitmap)
    widths=(5,4,2,1)
    for rank in (3,2,1,0):
        lines=[[(round((x-western)*resolution),round((northern-y)*resolution)) for x,y,*_ in line.coords]
               for line,r in roads if r==rank]
        for line in lines:
            stroke.line(line,palette["road_casing"],width=widths[rank]+2,joint="curve")
        for line in lines:
            stroke.line(line,palette["road"][rank],width=widths[rank],joint="curve")

def compile_tiles(output,src_crs,bounds,labels,dem,land,water,roads,buildings,levels=LEVELS):
    h,w=dem.shape
    native=from_bounds(*bounds,w,h)
    extent=transform_bounds(src_crs,"EPSG:4326",*bounds)
    west=floor(extent[0]*100)/100
    north=ceil(extent[3]*100)/100
    summaries=[]
    fill=np.nan_to_num(dem,nan=300)
    meters=(bounds[2]-bounds[0])/w
    dy,dx=np.gradient(fill/meters)
    shade=np.clip((.70+.42*(dx-dy))/np.sqrt(1+dx*dx+dy*dy),.27,1.1)
    factor=(.58+shade*.56).astype(np.float32)
    factor[~np.isfinite(dem)]=1
    contours=(np.abs((fill+12.5)%25-12.5)<np.minimum(np.hypot(dx,dy)*meters*.6,2.2)) & np.isfinite(dem)
    for index,resolution in enumerate(levels):
        columns=ceil((extent[2]-west)*resolution/TILE)
        rows=ceil((north-extent[1])*resolution/TILE)
        width,height=columns*TILE,rows*TILE
        projected=from_bounds(west,north-height/resolution,west+width/resolution,north,width,height)
        shape=(height,width)
        options=dict(src_transform=native,src_crs=src_crs,dst_transform=projected,dst_crs="EPSG:4326",num_threads=2)
        theme=np.zeros(shape,np.uint8)
        reproject(labels,theme,resampling=Resampling.nearest,**options)
        light=np.ones(shape,np.float32)
        reproject(factor,light,resampling=Resampling.bilinear,**options)
        contour_mask=np.zeros(shape,np.uint8)
        reproject(contours.astype(np.uint8),contour_mask,resampling=Resampling.nearest,**options)
        inside=rasterize([land],out_shape=shape,transform=projected,dtype="uint8").astype(bool)
        aquatic=rasterize(water,out_shape=shape,transform=projected,dtype="uint8").astype(bool) if len(water) else np.zeros(shape,bool)
        built=None
        if index>0 and len(buildings):
            built=rasterize(buildings,out_shape=shape,transform=projected,dtype="uint8").astype(bool)
        files=[]
        for mode in ("medium","high"):
            palette=map_style(mode,index==0)
            colors=np.array([ImageColor.getrgb(palette["land"])]+
                            [ImageColor.getrgb(palette["cover"][key]) for key in COLORS],np.uint8)
            pixels=colors[theme]
            if mode=="high":
                pixels=np.uint8(np.clip(pixels*light[:,:,None],0,255))
                pixels[contour_mask!=0]=(pixels[contour_mask!=0]*.84).astype(np.uint8)
                if built is not None:
                    pixels[built]=ImageColor.getrgb(palette["building"])
            pixels[aquatic]=ImageColor.getrgb(palette["water"])
            bitmap=Image.fromarray(pixels)
            draw_roads(bitmap,[(line,rank) for line,rank in roads if index>0 or rank<3],west,north,resolution,palette)
            pixels=np.array(bitmap)
            pixels[~inside]=ImageColor.getrgb(palette["outside"])
            bitmap=Image.fromarray(pixels)
            progress.frame(bitmap)
            folder=output/mode/str(index)
            folder.mkdir(parents=True,exist_ok=True)
            available=[]
            for row in range(rows):
                progress.emit(mode,row,rows,index+1,len(levels))
                for col in range(columns):
                    x,y=col*TILE,row*TILE
                    if not inside[y:y+TILE,x:x+TILE].any():
                        continue
                    name=f"{col}-{row}"
                    bitmap.crop((x,y,x+TILE,y+TILE)).save(folder/(name+".webp"),quality=86,method=4)
                    available.append(name)
            progress.emit(mode,rows,rows,index+1,len(levels))
            files.append((mode,available))
        summaries.append({"density":resolution,"columns":columns,"rows":rows,"files":dict(files)})
    return {"west":west,"north":north,"tile":TILE,"levels":summaries}
def archive(dest,identifier,mode,rgb,transform,bounds,clip,densities,source,area=None,max_zoom=None,
            credit=None,crs="EPSG:4326",upload=None):
    west,south,east,north=transform_bounds(crs,4326,*bounds)
    levels=[]
    path=dest/f"{identifier}-{mode}.zip"
    with zipfile.ZipFile(path,"w",compression=zipfile.ZIP_STORED) as bundle:
        for index,density in enumerate(densities):
            columns=math.ceil((east-west)*density/TILE)
            rows=math.ceil((north-south)*density/TILE)
            width,height=columns*TILE,rows*TILE
            grid=from_bounds(west,north-height/density,west+width/density,north,width,height)
            valid=rasterize([clip],out_shape=(height,width),transform=grid,dtype="uint8")
            pixels=np.zeros((height,width,4),np.uint8)
            for channel in range(3):
                rgb_plane=np.ascontiguousarray(rgb[:,:,channel])
                reproject(rgb_plane,pixels[:,:,channel],src_transform=transform,src_crs=crs,
                          dst_transform=grid,dst_crs=4326,resampling=Resampling.bilinear,num_threads=2)
            pixels[:,:,3]=valid*255
            image=Image.fromarray(pixels)
            names=[]
            for row in range(rows):
                progress.emit("imagery",row,rows,index+1,len(densities))
                for col in range(columns):
                    x,y=col*TILE,row*TILE
                    if not valid[y:y+TILE,x:x+TILE].any():
                        continue
                    key=f"{col}-{row}"
                    output=BytesIO()
                    image.crop((x,y,x+TILE,y+TILE)).save(output,format="WEBP",quality=85,method=3)
                    bundle.writestr(zipfile.ZipInfo(f"{index}/{key}.webp"),output.getvalue())
                    names.append(key)
            levels.append(dict(density=density,columns=columns,rows=rows,files={mode:names}))
    with path.open("rb") as stream:
        digest=hashlib.file_digest(stream,"sha256").hexdigest()
    footprint=list(clip.exterior.coords)[:-1] if mode=="nasa" and clip.geom_type=="Polygon" and len(clip.exterior.coords)==5 else None
    return dict(upload=upload,archive=path.name,bytes=path.stat().st_size,sha256=digest,footprint=footprint,
                source=source,credit=credit,area=area,maxZoom=max_zoom,bounds=[west,south,east,north],
                west=west,north=north,tile=TILE,levels=levels)
