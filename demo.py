"""Generate a fictional island with no network calls or downloaded data."""
from pathlib import Path
import tempfile
import progress

import numpy as np
from shapely.geometry import LineString, Polygon, Point

from tiles import compile_tiles, flattened_path
from world_builder import build, dump, verify


def demo(output):
    island = Polygon([(0.08,.43),(.18,.66),(.42,.72),(.54,.92),(.72,.74),
                      (.65,.61),(.94,.48),(.78,.30),(.52,.32),(.32,.08),
                      (.23,.29),(.31,.41)])
    lake = Point(.49,.55).buffer(.081)
    roads = [LineString(coords) for coords in [
        [(.14,.49),(.36,.58),(.44,.44),(.67,.48),(.84,.40)],
        [(.31,.24),(.44,.44),(.61,.61),(.55,.81)]]]
    y, x = np.mgrid[1:0:256j, 0:1:256j]
    height = 510*np.exp(-14*((x-.41)**2+(y-.68)**2))+30*np.cos(x*26+y*12)
    labels = np.where(height>280,1,np.where(height>115,3,4)).astype("uint8")
    labels[(x-.44)**2+(y-.44)**2 < .003] = 7
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        tree = "map-tiles/island"
        catalog = compile_tiles(root/tree, "EPSG:4326", (0,0,1,1), labels,
                                height, island, [lake], [(road,1) for road in roads],
                                [], levels=[1536])
        catalog["vector"] = dict(border=flattened_path(island,"Polygon"),
                                 water=flattened_path(lake,"Polygon"),
                                 roads=[flattened_path(road,"LineString") for road in roads])
        dump(root/"map.json",catalog)
        source = dict(name="Synthetic island", url="demo.py", license="MIT")
        standard = dict(catalog="map.json", trees=[dict(path=tree,prefix=tree)], sources=[source])
        dump(root/"recipe.json",dict(countries=[dict(id="island",version=1,standard=standard)]))
        progress.emit("pack")
        build(root/"recipe.json",output)
    progress.emit("verify")
    return verify(output)


if __name__ == "__main__":
    import sys
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent/"output"
    output.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(prefix=".geo-build-", dir=output) as stage:
        folder = Path(stage)/"island"
        result = demo(folder/"packages")
        target = output/"island"
        if len(sys.argv) == 1 and target.exists():
            # Refresh only files belonging to this sample.
            (target/"packages").mkdir(exist_ok=True)
            for item in (folder/"packages").iterdir():
                item.replace(target/"packages"/item.name)
        else:
            folder.rename(target)
    print(result["packs"]["wb_island_standard"]["sha256"])
