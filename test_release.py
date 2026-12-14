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
