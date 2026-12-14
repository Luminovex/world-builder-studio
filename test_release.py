import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from demo import demo
import studio_backend as ui
from geo_sources import Cache, SourceUnavailable
from world_builder import build, dump, safe, verify


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_repeatable_render_and_preview(self):
        a, b = self.root/"first", self.root/"second"
        self.assertEqual(demo(a), demo(b))
        for mode in ("low", "medium", "high"):
            self.assertGreater(ui.preview(a,"island",mode).width, 100)

    def test_corrupt_package(self):
        demo(self.root)
        pack = next(self.root.glob("*.zip"))
        pack.write_bytes(pack.read_bytes()[:-1])
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            verify(self.root)

    def test_shared_resource(self):
        dump(self.root/"map.json", {"layers":[]})
        src = dict(catalog="map.json", trees=[],
                   sources=[dict(name="fixture", license="MIT", url="test_release.py")])
        recipe = self.root/"recipe.json"
        dump(recipe, dict(countries=[dict(id=k, version=1, standard=src) for k in ("aa","bb")]))
        build(recipe,self.root)
        second = verify(self.root)["packs"]["wb_bb_standard"]
        self.assertEqual(second["storedBytes"],0)
        self.assertEqual(second["requires"],["wb_aa_standard"])
        src["sources"] = []
        dump(recipe, dict(countries=[dict(id="aa", version=1, standard=src)]))
        with self.assertRaises(ValueError):
            build(recipe,self.root)

    def test_paths(self):
        for path in ("../file","/file","a\\b","c:file","a//b","a/./b","bad\x00"):
            with self.assertRaises(ValueError):
                safe(path)

    def test_offline(self):
        with patch("geo_sources.urlopen") as fetch:
            with self.assertRaises(SourceUnavailable):
                Cache(self.root,True,1000).request("https://example.org",100)
            fetch.assert_not_called()

    def test_child_process(self):
        out = self.root/"output & spaces"
        line = ui.command("MT",self.root/"cache",out,True,False,12)
        with ui.start(line) as child:
            log = child.communicate(timeout=45)[0]
            self.assertNotEqual(child.returncode,0)
            self.assertIn("Not in the local cache",log)
        self.assertFalse((out/"mt").exists())

    def test_cache_guard(self):
        folder = self.root/"http"
        folder.mkdir()
        marker = folder/"keep"
        marker.touch()
        with self.assertRaises(ValueError):
            ui.clear_cache(self.root)
        self.assertTrue(marker.exists())

    def test_catalog(self):
        self.assertIn("MT",{row["iso"] for row in ui.countries()})

    def test_translation_coverage(self):
        import ast
        from translations import set_language, tr, history_status
        self.addCleanup(set_language, "en")
        self.assertEqual(set_language("unknown"), "en")
        self.assertEqual(history_status("Ошибка (1)"), "Failed (1)")
        set_language("ru")
        self.assertEqual(history_status("Complete"), "Готово")
        for module in ("studio.py", "studio_backend.py"):
            tree = ast.parse(Path(__file__).with_name(module).read_text("utf8"))
            for call in ast.walk(tree):
                if isinstance(call, ast.Call) and getattr(call.func, "id", "") == "tr":
                    self.assertTrue(tr(ast.literal_eval(call.args[0])))

    def test_language_switch(self):
        import tkinter as tk
        from studio import Studio
        from translations import set_language
        self.addCleanup(set_language, "en")
        root = tk.Tk()
        root.withdraw()
        def close():
            for timer in root.tk.call("after", "info"):
                root.after_cancel(timer)
            root.destroy()
        self.addCleanup(close)
        demo(self.root/"maps/island/packages")
        ui.save_json(self.root/"settings.json", {"output":str(self.root/"maps")})
        with patch.object(Studio, "monitor", return_value=None):
            app = Studio(root, self.root)
        self.addCleanup(app.reader.shutdown)
        root.update()
        self.assertEqual(app.tabs.tab(0, "text"), "Workspace")
        app.chosen.add("MT")
        app.enqueue()
        app.tabs.select(2)
        app.map_mode.current(1)
        app.language_box.current(1)
        app.language_box.event_generate("<<ComboboxSelected>>")
        root.update()
        self.assertEqual(app.tabs.tab(2, "text"), "Подробности")
        self.assertEqual(app.tabs.index("current"), 2)
        self.assertEqual(app.map_mode.get(), "Средняя")
        self.assertEqual(app.artifacts[app.map_choice.get()][1], "island")
        self.assertEqual(list(app.jobs), ["MT"])
        self.assertEqual(ui.read_json(self.root/"settings.json")["language"], "ru")
        self.assertEqual(app.settings()["language"], "ru")
        app.language_box.current(0)
        app.switch_language()
        root.update()
        self.assertEqual(app.map_mode.get(), "Medium")
        self.assertEqual(app.settings()["language"], "en")
        self.assertTrue(app.offline.get())

    def test_non_destructive_render(self):
        from workspace import compose
        from PIL import Image
        source = Image.new("RGB", (120,80), "#606060")
        image = compose(source, (50,100,100), [[(.1,.5),(.9,.5)]])
        self.assertEqual(image.getpixel((60,40)), (255,210,103))
        self.assertEqual(image.getpixel((0,0)), (48,48,48))
        self.assertEqual(source.getpixel((60,40)), (96,96,96))

    def test_terrain_buffer(self):
        import numpy as np
        import json
        from shapely.geometry import box
        from terrain3d import write_terrain
        target = self.root / "terrain.wbs"
        write_terrain(target,box(0,0,1,1),[],[],(0,0,1,1),"EPSG:4326",
                      np.ones((8,8),"u1"),np.full((16,16),123,"f4"),1025)
        with target.open("rb") as f:
            meta = json.loads(f.readline())
            self.assertEqual(meta["size"],1025)
            data = f.read()
        self.assertEqual(len(data),1025*1025*4)
        self.assertEqual(np.frombuffer(data,"<u2")[512*1025+512],123)
        self.assertEqual(data[2*1025**2],255)

    def test_credit_inventory(self):
        from world_builder import export_credits
        shared=dict(name="Example",url="https://example.org",license="MIT",credit="A",licenseUrl="urn:test")
        source=dict(catalog="map.json",trees=[],sources=[shared])
        dump(self.root/"map.json",{})
        recipe=self.root/"recipe.json"
        jobs=[dict(id=k, version=1, standard=source) for k in ("aa","bb")]
        jobs[1]["standard"]=dict(source,sources=[shared,dict(shared,credit="B"),
            dict(name="DEM GLO-90",url="urn:synthetic",license="example")])
        dump(recipe,dict(countries=jobs))
        build(recipe,self.root)
        path=self.root/"CREDITS.txt"
        data=path.read_text("utf8")
        self.assertEqual(data.count("Credit: A"),1)
        for text in ("wb_aa_standard, wb_bb_standard","Credit: B","urn:test",
                     "missing - review required","modified Copernicus DEM"):
            self.assertIn(text,data)
        export_credits(self.root)
        self.assertEqual(data,path.read_text("utf8"))
        next(self.root.glob("*.zip")).write_bytes(b"broken")
        with self.assertRaises(ValueError):
            export_credits(self.root)

    def test_cache_integrity(self):
        from geo_sources import RangeFile
        url="https://example.org/data.tif?auth=private"
        cache=Cache(self.root,True,0)
        folder=cache.folder(url)
        meta=folder/"ranges.json"
        data=folder/"0.bin"
        with patch("geo_sources.urlopen") as fetch:
            for info,payload in [({"size":5},b"ab"),({"size":3},None),
                                 ({"size":0},b"abc"),({"size":3,"block":2},b"abc"),
                                 ({"size":3,"source":"another"},b"abc"),({},b"abc")]:
                dump(meta,info)
                if payload is None:
                    data.unlink(missing_ok=True)
                else:
                    data.write_bytes(payload)
                with self.assertRaises(SourceUnavailable) as error:
                    cache.open(url).read()
                self.assertIn("example.org",str(error.exception))
                self.assertNotIn("private",str(error.exception))
            meta.unlink()
            with self.assertRaises(SourceUnavailable):
                RangeFile(cache,url)
            dump(meta,{"size":3})
            with cache.open(url) as stream:
                self.assertEqual(stream.read(),b"abc")
            fetch.assert_not_called()

    def test_cancel_and_retry(self):
        import time
        import tkinter as tk
        from studio import Studio
        root=tk.Tk()
        root.withdraw()
        def close():
            for timer in root.tk.call("after", "info"):
                root.after_cancel(timer)
            root.destroy()
        self.addCleanup(close)
        ui.save_json(self.root/"settings.json",dict(cache=str(self.root/"cache"),
                     output=str(self.root/"maps"),budget=7,offline=True))
        with patch.object(Studio,"monitor",return_value=None):
            app=Studio(root,self.root)
        self.addCleanup(app.shutdown.set)
        def wait_for(condition):
            end=time.monotonic()+35
            while not condition() and time.monotonic()<end:
                root.update()
                time.sleep(.02)
            self.assertTrue(condition())
        for phase in ("preparing","packaging"):
            with patch.object(ui,"command",side_effect=lambda c,k,o,*args:[
                    str(ui.PYTHON),"-c",
                    "import time,sys;from pathlib import Path;p=Path(sys.argv[1])/'.geo-build-test';"
                    "p.mkdir(parents=True);(p/'step').write_text(sys.argv[2]);time.sleep(60)",str(o),phase]):
                app.jobs.append("MT")
                app.run()
                staging=app.active["output"]/".geo-build-test"
                wait_for(lambda:(staging/"step").exists())
                app.request_stop()
                wait_for(lambda: app.active is None)
            self.assertEqual(app.history[0]["status"],"Stopped")
            self.assertEqual(Path(app.history[0]["path"]),staging)
            self.assertFalse(app.artifacts)
            app.budget.set("12")
            app.history_table.selection_set("0")
            with patch("studio.messagebox.askyesno",return_value=True):
                app.retry()
            self.assertNotEqual(staging.parent,app.active["output"])
            self.assertEqual(app.active["settings"]["budget"],7)
            wait_for(lambda:app.active is None)
            self.assertEqual((staging/"step").read_text(),phase)
            self.assertFalse(app.artifacts)
