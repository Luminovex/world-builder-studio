"""Bounded, cached access to the open data consumed by Geo Builder."""
import hashlib
import io
import json
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

import rasterio as rio
from rasterio.transform import from_bounds
from rasterio.warp import reproject, transform_bounds
from rasterio.windows import from_bounds as window_for

MIB=1024**2


class SourceUnavailable(OSError):
    pass


def store(path,data):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as stream:
        temp=Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def dump(path,value):
    store(path,(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n").encode())


def source_id(url):
    # No URL credentials, object paths or signed query strings in offline errors.
    return (urlsplit(url).hostname or "source") + " #" + hashlib.sha256(url.encode()).hexdigest()[:12]


import progress
from urllib.parse import urlsplit

class Cache:
    def __init__(self, root, offline, limit):
        self.root=Path(root)
        self.root.mkdir(parents=True,exist_ok=True)
        self.offline=offline
        self.remaining=limit
        self.downloaded=0

    def folder(self,url):
        if not url.startswith("https://"):
            raise SourceUnavailable("Only HTTPS data sources are supported")
        directory=self.root/hashlib.sha256(url.encode()).hexdigest()
        directory.mkdir(exist_ok=True)
        if not (directory/"source.json").exists():
            dump(directory/"source.json",{"url":url})
        return directory

    def request(self,url,limit,headers=None,expected=None):
        if self.offline:
            raise SourceUnavailable(f"Not in the local cache: {source_id(url)}")
        allowance=min(self.remaining,limit)
        if allowance<1:
            raise SourceUnavailable("Source transfer budget exhausted")
        request=Request(url,headers={"User-Agent":"WorldBuilderStudio/0.1","Accept-Encoding":"identity",**(headers or {})})
        progress.transfer(urlsplit(url).hostname,0)
        with urlopen(request,timeout=20) as response:
            if expected and response.status not in expected:
                raise SourceUnavailable("The provider did not honor the bounded byte-range request")
            length=response.headers.get("Content-Length")
            if length and int(length)>allowance:
                raise SourceUnavailable("Provider response exceeds the source transfer budget")
            chunks=bytearray()
            while len(chunks)<allowance:
                part=response.read(min(65536, allowance-len(chunks)))
                if not part:
                    break
                chunks.extend(part)
                progress.transfer(urlsplit(url).hostname,len(part))
            payload=bytes(chunks)
            self.downloaded+=len(payload)
            self.remaining-=len(payload)
            if length and len(payload)!=int(length):
                raise SourceUnavailable("The provider response ended before its declared length")
            if not length and len(payload)==allowance:
                raise SourceUnavailable("Unknown response length reached the source transfer limit")
            return payload,response.headers

    def file(self,url,name,limit):
        file=self.folder(url)/name
        if not file.exists():
            data,_=self.request(url,limit)
            store(file,data)
        return file

    def open(self,url,mode="rb"):
        if not urlsplit(url).path.lower().endswith((".tif",".tiff")):
            raise FileNotFoundError(url)
        return io.BufferedReader(RangeFile(self,url))

    def prefill_small_raster(self,url,cap=4*MIB):
        if self.offline:
            return
        # Small public elevation tiles can fill their ordinary range cache in one request.
        raster=RangeFile(self,url)
        if raster.size>cap:
            return
        count=(raster.size+raster.block-1)//raster.block
        missing=[i for i in range(count) if not (raster.directory/f"{i}.bin").exists()]
        if not missing:
            return
        first=missing[0]*raster.block
        last=min(raster.size,(missing[-1]+1)*raster.block)-1
        headers={"Range":f"bytes={first}-{last}"}
        if raster.etag:
            headers["If-Match"]=raster.etag
        data,response=self.request(url,last-first+1,headers,{206})
        if response.get("Content-Range")!=f"bytes {first}-{last}/{raster.size}" or len(data)!=last-first+1:
            raise SourceUnavailable("Unexpected elevation range response")
        if raster.etag and response.get("ETag")!=raster.etag:
            raise SourceUnavailable("Elevation data changed during download")
        for index in missing:
            start=index*raster.block-first
            store(raster.directory/f"{index}.bin",data[start:start+raster.block])


class RangeFile(io.RawIOBase):
    # Fetch only the parts of a COG actually touched by GDAL's window/overview read.
    block=256*1024

    def __init__(self,cache,url):
        self.cache,self.url=cache,url
        self.directory=cache.folder(url)
        self.position=0
        self.size=None
        self.etag=None
        meta=self.directory/"ranges.json"
        if meta.exists():
            try:
                info=json.loads(meta.read_text(encoding="utf8"))
                self.size,self.etag=info["size"],info.get("etag")
                if type(self.size) is not int or not 0 < self.size < 2**63:
                    raise ValueError
                if self.etag is not None and not isinstance(self.etag, str):
                    raise ValueError
                if info.get("block", self.block) != self.block:
                    raise ValueError
                if info.get("source", source_id(url)) != source_id(url):
                    raise ValueError
            except (ValueError, TypeError, KeyError) as error:
                raise SourceUnavailable(f"Invalid range metadata: {source_id(url)}") from error
        else:
            if any(self.directory.glob("*.bin")):
                raise SourceUnavailable(f"Missing range metadata: {source_id(url)}")
            self.chunk(0)

    def chunk(self,index):
        start=index*self.block
        item=self.directory/f"{index}.bin"
        if item.exists():
            expected = min(self.block, self.size - start)
            if expected <= 0 or item.stat().st_size != expected:
                raise SourceUnavailable(f"Invalid cached block {index}: {source_id(self.url)}")
            data = item.read_bytes()
            if len(data) != expected:
                raise SourceUnavailable(f"Incomplete cached block {index}: {source_id(self.url)}")
            return data
        end=start+self.block-1 if self.size is None else min(start+self.block-1,self.size-1)
        params={"Range":f"bytes={start}-{end}"}
        if self.etag:
            params["If-Match"]=self.etag
        body,headers=self.cache.request(self.url,end-start+1,params,{206})
        match=re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)",headers.get("Content-Range",""))
        if not match:
            raise SourceUnavailable("Invalid Content-Range")
        first,last,total=map(int,match.groups())
        if first!=start or last!=min(end,total-1) or len(body)!=last-first+1 or self.size not in (None,total):
            raise SourceUnavailable("Inconsistent response byte range")
        if self.etag and self.etag!=headers.get("ETag"):
            raise SourceUnavailable("The remote dataset changed. Use a fresh cache or a versioned URL.")
        self.size,self.etag=total,headers.get("ETag")
        dump(self.directory/"ranges.json",{"size":self.size,"etag":self.etag,"block":self.block, "source":source_id(self.url)})
        store(item,body)
        return body

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.position

    def seek(self,offset,whence=0):
        base=(0,self.position,self.size)[whence]
        if base+offset<0:
            raise ValueError("Negative raster position")
        self.position=base+offset
        return self.position

    def readinto(self,target):
        count=min(len(target),max(0,self.size-self.position))
        filled=0
        while filled<count:
            index,offset=divmod(self.position,self.block)
            chunk=self.chunk(index)
            part=chunk[offset:offset+count-filled]
            if not part:
                raise SourceUnavailable("Corrupt local range cache")
            target[filled:filled+len(part)]=part
            self.position+=len(part)
            filled+=len(part)
        return filled


def warp_window(cache,url,bounds,destination,grid,method,crs,*,nodata=0,bands=(1,),source_nodata=None,
                overview=False):
    if overview:
        # Report HTTP 404 to the caller before GDAL can wrap it as a generic opener error.
        RangeFile(cache,url).close()
    with rio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"):
        with rio.open(url,opener=cache.open) as src:
            envelope=transform_bounds(crs,src.crs,*bounds)
            clipped=(max(envelope[0],src.bounds.left),max(envelope[1],src.bounds.bottom),
                     min(envelope[2],src.bounds.right),min(envelope[3],src.bounds.top))
            if clipped[0]>=clipped[2] or clipped[1]>=clipped[3]:
                return
            window=window_for(*clipped,src.transform)
            h,w=destination.shape[-2:]
            if overview:
                w=max(1,round(w*(clipped[2]-clipped[0])/(envelope[2]-envelope[0])))
                h=max(1,round(h*(clipped[3]-clipped[1])/(envelope[3]-envelope[1])))
            else:
                h,w=h*2,w*2
            sample=src.read(list(bands),window=window,out_shape=(len(bands),min(h,int(window.height)+1),
                            min(w,int(window.width)+1)),resampling=method)
            reproject(sample if destination.ndim==3 else sample[0],destination,
                      src_transform=from_bounds(*clipped,sample.shape[2],sample.shape[1]),src_crs=src.crs,
                      src_nodata=src.nodata if source_nodata is None else source_nodata,
                      dst_transform=grid,dst_crs=crs,dst_nodata=nodata,resampling=method,init_dest_nodata=False)
