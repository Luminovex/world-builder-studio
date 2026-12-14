"""Opt-in desktop events. CLI output remains unchanged by default."""
import json
import base64
from io import BytesIO
import os
import time

_enabled = os.environ.get("WBS_PROGRESS") == "1"
_received = 0
_last = 0


def emit(name, done=0, total=0, level=0, levels=0):
    if _enabled:
        print("WBS_PROGRESS", json.dumps([name, done, total, level, levels, _received]), flush=True)


def transfer(host, size):
    global _received, _last
    _received += size
    now = time.monotonic()
    if _enabled and (now - _last > .15 or not size):
        emit("download", level=host)
        _last = now



def frame(bitmap):
    if _enabled:
        image = bitmap.resize((480, max(1,round(bitmap.height*480/bitmap.width)))) if bitmap.width >= bitmap.height else bitmap.resize((max(1,round(bitmap.width*480/bitmap.height)),480))
        stream = BytesIO()
        image.save(stream,format="JPEG",quality=80)
        emit("frame",level=base64.b64encode(stream.getvalue()).decode("ascii"))
