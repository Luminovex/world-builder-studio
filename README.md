<img src="docs/mark.svg" width="76" alt="World Builder Studio logo">

# World Builder Studio

**Luminovex · 0.2.0 · Windows x64 · Python 3.12**

Build offline maps from geographic layers, inspect the results and ship ZIP packages with a SHA-256 manifest. The desktop app and command-line tools run independently. The desktop app supports English and Russian. The demo works without a network connection after setup.

![South Korea in the map workspace](docs/korea.png)

[Map credits for the screenshots and walkthrough](docs/map-credits.txt)

## Windows quick start

[Download WorldBuilderStudio.exe](https://github.com/Luminovex/world-builder-studio/releases/download/v0.2.0/WorldBuilderStudio.exe) · [Project and video](https://luminovex.github.io/world-builder-studio/) · [Release files and checksums](https://github.com/Luminovex/world-builder-studio/releases/tag/v0.2.0)

1. Use Windows 10 22H2 or Windows 11 x64 with .NET Framework 4.8 and Windows tar.exe. This is an unsigned online launcher. Verify the download with PowerShell `Get-FileHash .\WorldBuilderStudio.exe` against SHA256SUMS.txt.
2. Run the EXE. On first use it downloads a private Python 3.12 runtime from GitHub and hash-checked wheels from PyPI. Allow about 1 GB of free space plus map storage. It does not require a system Python installation or change PATH. Keep the EXE for subsequent offline launches.
3. Click **Build demo**. Open **Workspace** to compare views, **Verify SHA-256** to check the archive and **Open folder** to inspect CREDITS.txt. This file flags incomplete credits for manual review.
4. To retry a stopped job, select it under **History** and click **Retry in new folder**. Check the original settings before confirming. This restores the job options, including network mode, and keeps the previous run. Older history entries without recorded options cannot be retried.

The launcher installs under `%LOCALAPPDATA%\WorldBuilderStudio\app-0.2.0`. Its default output is the sibling `maps` folder. To uninstall, close Studio, back up any maps, then remove the EXE and only the versioned application directory. Failed setups may leave separate `setup-*` folders. Check their contents before removal.

## Map workspace

Choose a country and click **Build map**. For the first country build, turn **Offline** off to allow downloads. A populated cache lets you repeat the build offline. Watch the current step, received bytes, row counts and live render in the workspace. A moving bar indicates an unknown total. Percentages below the map describe source coverage, not progress.

Use the wheel to zoom, drag to pan, or turn on **Draw** to mark a point or trace a route. Adjust brightness, contrast and saturation. **Render PNG** saves the whole displayed layer at its preview resolution, independent of zoom. Edits are per view for this session only. They do not change geographic data or ZIP packages. Check data rights and include credits when sharing images. **Details** contains the queue, source information and log.

## Interface language

English is the default. Use the selector at the top right to switch to **Русский** and back while idle. Studio remembers the choice. Country names use Windows language data with a system fallback. Raw logs and provider messages keep their original language.

Для русского интерфейса выберите **Русский** в правом верхнем углу после завершения активного задания. Выбор сохранится при следующем запуске.

## Run from source

Use a writable folder and the 64-bit CPython 3.12 Windows installer with Tcl/Tk and the Python launcher. Open PowerShell in the extracted source folder. Installation needs access to PyPI or a matching local wheel directory.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes --only-binary=:all: -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe demo.py
.\.venv\Scripts\python.exe world_builder.py verify output/island/packages
.\.venv\Scripts\python.exe studio.py
```

The demo renders a fictional island with a lake, roads, land cover and relief. It replaces its own sample files under `output/island/packages`. Expect a SHA-256 string and a verified `wb_island_standard` package. In **Workspace**, select **Island** and switch between **Low** (vector), **Medium** and **High** (tiles). Click **Verify SHA-256** to verify. If you changed the output directory, select the repository's output folder in **Resources**.

## Generate a country

![Studio generation queue](docs/queue.png)

In **Workspace**, search by ISO code, select countries with Ctrl or Shift and click **Add to queue**. The GUI starts offline on first use. Clear **Offline** to populate the cache, leave imagery off and choose **Build map**. Review **History** for job logs. The country list comes from Windows and does not guarantee source coverage.

The CLI uses the network unless you specify `--offline`. These commands request Malta once, then reuse the same cache with a fresh destination.

```powershell
.\.venv\Scripts\python.exe geo_builder.py MT --output output --photos none --source-mib 64
.\.venv\Scripts\python.exe world_builder.py verify output/mt/packages
.\.venv\Scripts\python.exe geo_builder.py MT --output output/replay --offline --photos none
.\.venv\Scripts\python.exe world_builder.py build output/repacked output/mt/recipe.json
```

Existing country destinations are refused. Keep the original packages with the recipe for repacking. Review `report.json` for missing layers, fallbacks and transfers. Cache misses can fail offline builds or omit optional layers. Under the default GUI settings, cache, settings and logs live under `%LOCALAPPDATA%\WorldBuilderStudio`. Use a dedicated cache. Clearing it removes its HTTP subtree.

## How it works

- `studio.py` and `studio_backend.py` manage the queue, worker process, system metrics, history and previews.
- `geo_builder.py` and `geo_sources.py` select layers, budget transfers and cache responses. `tiles.py` generates vector paths and raster levels.
- `geo_imagery.py` supports experimental Sentinel mosaics with `--photos adaptive`. Regional aerial providers are disabled by default. The demo has no Ultra or Cinematic layer.
- `world_builder.py` packages local inputs, shares identical payloads between packs and verifies references and hashes. Keep all required packs together.

## Reproduce the checks

Run `.\.venv\Scripts\python.exe -m unittest -v` and then `.\.venv\Scripts\python.exe release.py`. The latter writes a source ZIP and checksum to `dist/` from an explicit file list. Text uses LF and ZIP timestamps are fixed. The dependency hashes target Windows x64 CPython 3.12. Live providers, coverage and runtime memory needs vary. The output size target does not cap RAM. A frozen source archive does not freeze remote maps.

## Build the Windows launcher

Run `.\windows\build.ps1 -Python .\.venv\Scripts\python.exe` from PowerShell. The script uses the .NET Framework 4.x C# compiler and embeds an explicit list of files. The output is `dist/WorldBuilderStudio.exe`. Pass `--self-test` for an unattended installation and test run. First use requires internet access even in test mode. Release ZIPs are normalized. Compiling the launcher again can produce a different executable hash.

## Rights and support

[MIT](LICENSE) covers original code and examples. Read [data and dependency terms](THIRD_PARTY.md) before sharing maps. Use trusted inputs only. See [security](SECURITY.md), [contributing](CONTRIBUTING.md), [changes](CHANGELOG.md) and [roadmap](ROADMAP.md).
