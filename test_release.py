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
        self.addCleanup(root.destroy)
        demo(self.root/"maps/island/packages")
        ui.save_json(self.root/"settings.json", {"output":str(self.root/"maps")})
        with patch.object(Studio, "monitor", return_value=None):
            app = Studio(root, self.root)
        root.update()
        self.assertEqual(app.tabs.tab(0, "text"), "Generate")
        app.chosen.add("MT")
        app.enqueue()
        app.tabs.select(2)
        app.map_mode.current(1)
        app.language_box.current(1)
        app.language_box.event_generate("<<ComboboxSelected>>")
        root.update()
        self.assertEqual(app.tabs.tab(2, "text"), "Карты")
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
