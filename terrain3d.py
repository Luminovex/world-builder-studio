"""Portable north-up geographic terrain for the Godot workspace."""
import json
import numpy as np
from rasterio.features import rasterize
from rasterio.transform import from_bounds
from rasterio.warp import reproject, Resampling

def write_terrain(path, land, roads, water, bounds, crs, labels, dem, size=1025):
    west, south, east, north = land.bounds
    side = max(east-west, north-south)*1.035
    x, y = (west+east)/2, (south+north)/2
    box = [x-side/2, y-side/2, x+side/2, y+side/2]
    grid = from_bounds(*box, size, size)
    kwargs = dict(src_transform=from_bounds(*bounds, *dem.shape[::-1]), src_crs=crs,
                  dst_transform=grid, dst_crs="EPSG:4326")
    shape = (size, size)
    def mask(shapes):
        return rasterize(shapes, out_shape=shape, transform=grid, dtype="uint8") if shapes else np.zeros(shape,"u1")
    inside = mask([land]).astype(bool)
    h = np.full(shape, np.nan, dtype="f4")
    classes = np.zeros(shape, dtype="u1")
    reproject(dem,h,src_nodata=np.nan,dst_nodata=np.nan,resampling=Resampling.bilinear,**kwargs)
    kwargs["src_transform"]=from_bounds(*bounds, *labels.shape[::-1])
    reproject(labels,classes,**kwargs)
    classes[mask(water)>0] = 8
    classes[~inside] = 255
    height = np.clip(np.nan_to_num(h),0,9000).astype("<u2")
    height[~np.isfinite(h) & inside] = 65535
    with path.open("wb") as file:
        file.write((json.dumps(dict(wbs=1,bounds=box,size=size))+"\n").encode())
        file.write(height.tobytes())
        file.write(classes.tobytes())
        file.write(mask([line for line,_ in roads]).tobytes())
