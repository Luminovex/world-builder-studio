"""Embed only application sources, test fixtures and license notices."""
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

root = Path(__file__).resolve().parents[1]
(root/"dist").mkdir(exist_ok=True)
with ZipFile(root/"dist/studio.zip", "w") as archive:
    for name in """LICENSE THIRD_PARTY.md README.md SECURITY.md demo.py release.py
        geo_builder.py geo_sources.py geo_imagery.py geo-providers.json studio.py workspace.py progress.py
        terrain3d.py studio_backend.py translations.py world_builder.py tiles.py test_release.py
        requirements.txt docs/mark.png""".split():
        archive.writestr(ZipInfo(name), (root/name).read_bytes(), compress_type=ZIP_DEFLATED)
