"""Create a normalized source distribution from reviewed files only."""
import hashlib
from pathlib import Path
from zipfile import ZipFile, ZipInfo

VERSION = "0.3.0"
ROOT = Path(__file__).resolve().parent
FILES = """
.gitattributes .gitignore .github/workflows/test.yml
.github/ISSUE_TEMPLATE/bug.md .github/ISSUE_TEMPLATE/feature.md
.github/PULL_REQUEST_TEMPLATE.md AGENTS.md CHANGELOG.md CONTRIBUTING.md
LICENSE OSS_APPLICATION.md README.md ROADMAP.md SECURITY.md THIRD_PARTY.md
windows/Launcher.cs windows/build.ps1 windows/payload.py windows/studio.ico
godot/grid.gd godot/main.gd godot/main.tscn godot/map-credits.txt godot/output.gd
godot/project.godot godot/export_presets.cfg windows/build3d.ps1
docs/studio3d.png docs/mountains.png docs/korea.png docs/map-credits.txt docs/index.html docs/mark.png docs/mark.svg docs/terrain.svg docs/walkthrough.mp4
demo.py docs/island.png docs/queue.png geo-providers.json geo_builder.py
geo_imagery.py geo_sources.py release.py requirements.txt studio.py workspace.py progress.py
terrain3d.py studio_backend.py test_release.py tiles.py translations.py world_builder.py
""".split()


def release():
    stem = "world-builder-studio-" + VERSION
    dest = ROOT/"dist"
    dest.mkdir(exist_ok=True)
    target = dest/(stem+".zip")
    with ZipFile(target, "w") as archive:
        for file in sorted(FILES):
            path = ROOT/file
            if path.resolve() != path:
                raise ValueError(file)
            data = path.read_bytes()
            if path.suffix not in (".png", ".ico", ".mp4"):
                data = data.replace(b"\r\n", b"\n")
            archive.writestr(ZipInfo(stem+"/"+file), data)
    checksum = hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_suffix(".zip.sha256").write_text(
        f"{checksum}  {target.name}\n", encoding="ascii", newline="\n")
    print(checksum)


if __name__ == "__main__":
    release()
