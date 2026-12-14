<img src="docs/mark.svg" width="76" alt="World Builder Studio logo">

# World Builder Studio

**Luminovex · 0.3.0 · Windows x64 · Godot 4.5.1**

[Download the 3D editor](https://github.com/Luminovex/world-builder-studio/releases/download/v0.3.0/WorldBuilderStudio.exe) · [Watch the tour](https://luminovex.github.io/world-builder-studio/#demo) · [Release and SHA-256 checksums](https://github.com/Luminovex/world-builder-studio/releases/tag/v0.3.0)

![South Korea in the Godot workspace](docs/studio3d.png)

The standalone editor opens a stylized 3D map of South Korea offline. No setup, API key or Python installation is needed. The unsigned Windows executable targets modern graphics hardware with Vulkan support. Verify the SHA-256 hash before starting. Use **EN / RU** to change languages.

### Build and edit

- Orbit with right drag, zoom with the wheel and pan with left drag in Navigate mode. Use WASD to move, Q/E for height and Shift for speed. Switch to 2D for a north-up orthographic view.
- Choose **Procedural**, enter a seed and press **Generate world**. A river, lake, woodland, dry areas, hills, roads and built-up areas are generated from noise and placement rules. This is a stylized model. The roads do not provide routing.
- Select a brush and drag to raise or lower terrain, mark roads, add forest or buildings, carve water or paint meadow. Undo retains eight strokes. Generating another world or exiting discards edits. Export first.
- Select 1×, 2× or 4× detail before generating. The base editing grid has 1025 samples per side. The closest terrain tiles can use 2049 or 4097 samples per side across the world when source data permits. Distant tiles simplify automatically. High detail can cause pauses on tile changes. Procedural fine detail comes from seeded noise.
- The Korea example has a 4097-square resampled elevation grid. Relief is vertically exaggerated and smoothed. Land cover is resampled from a coarser working grid. Trees and buildings are generated. The scene is unsuitable for navigation, surveying or engineering. **Show filled cells** highlights missing inputs in magenta on the editing grid.

### Export

Files are saved in Documents/WorldBuilderStudio/Exports. **Render PNG** captures the center square of the view without the interface. **Export layer** writes one of the following formats.

| Format | Content |
| --- | --- |
| PNG atlas | North-up color map from the editing grid |
| R16 | Little-endian unsigned height samples. Multiply by 300/65535 and subtract 5 to recover scene height units |
| GLB | Terrain mesh with vertex colors, 513 samples per side plus edge skirts |
| OBJ | Terrain geometry, 513 samples per side |
| GeoJSON | Road and urban grid points in WGS84 for geographic worlds only |

PNG and R16 support 1024, 2048 and 4096 in one file. 8192 and 16384 use 2×2 or 4×4 tiles of 4096, numbered by column and row from the upper left. Output resolution does not increase source accuracy. Meshes exclude instanced scenery and water. Use GLB in Blender or Godot, or convert and import the terrain into Unity or Unreal using your engine's import settings. No engine-specific plugins are included.

### Build the 3D editor from source

Use Godot 4.5.1 Standard. Open godot/project.godot and run it to start with the offline procedural island. Generated geographic datasets are excluded from Git. For the Korean scene, first install the Python dependencies described below, then run the commands from the repository root. External providers may change. Check the coverage report and rights before redistributing data.

    python geo_builder.py KR --photos none --terrain-size 4097 --output output/terrain
    Copy-Item output/terrain/kr/terrain.wbs godot/korea.wbs

Download the matching Windows x64 Godot editor and export templates from [Godot builds](https://github.com/godotengine/godot-builds/releases/tag/4.5.1-stable). Extract the release template from the TPZ archive and run PowerShell with the actual paths.

    ./windows/build3d.ps1 -Godot C:/tools/Godot_v4.5.1-stable_win64_console.exe -Template C:/tools/templates/windows_release_x86_64.exe -Korea godot/korea.wbs

Omit -Korea for a procedural build. Run the console editor with --headless --path godot -- --smoke to test generation and export. See [map credits](docs/map-credits.txt) and [third-party notices](THIRD_PARTY.md). MIT covers original code. The engine, geographic data and rendered media retain their own terms.

## Optional Geo Builder for other countries

[Download GeoBuilder.exe](https://github.com/Luminovex/world-builder-studio/releases/download/v0.3.0/GeoBuilder.exe). This separate Python-based 2D tool builds geographic packages. After a country build, open its terrain.wbs in the 3D editor. The default country grid is 1025. The CLI also supports --terrain-size 2049 and 4097. Higher settings may require more downloads and RAM. Check report.json for gaps.


1. Use Windows 10 22H2 or Windows 11 x64 with .NET Framework 4.8 and Windows tar.exe. This is an unsigned online launcher. Verify the download with PowerShell `Get-FileHash .\GeoBuilder.exe` against SHA256SUMS.txt.
2. Run the EXE. On first use it downloads a private Python 3.12 runtime from GitHub and hash-checked wheels from PyPI. Allow about 1 GB of free space plus map storage. It does not require a system Python installation or change PATH. Keep the EXE for subsequent offline launches.
3. Click **Build demo**. Open **Workspace** to compare views, **Verify SHA-256** to check the archive and **Open folder** to inspect CREDITS.txt. This file flags incomplete credits for manual review.
4. To retry a stopped job, select it under **History** and click **Retry in new folder**. Check the original settings before confirming. This restores the job options, including network mode, and keeps the previous run. Older history entries without recorded options cannot be retried.

The launcher installs under `%LOCALAPPDATA%\WorldBuilderStudio\app-0.3.0`. Its default output is the sibling `maps` folder. To uninstall, close Studio, back up any maps, then remove the EXE and only the versioned application directory. Failed setups may leave separate `setup-*` folders. Check their contents before removal.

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

Run `.\windows\build.ps1 -Python .\.venv\Scripts\python.exe` from PowerShell. The script uses the .NET Framework 4.x C# compiler and embeds an explicit list of files. The output is `dist/GeoBuilder.exe`. Pass `--self-test` for an unattended installation and test run. First use requires internet access even in test mode. Release ZIPs are normalized. Compiling the launcher again can produce a different executable hash.

## Rights and support

[MIT](LICENSE) covers original code and examples. Read [data and dependency terms](THIRD_PARTY.md) before sharing maps. Use trusted inputs only. See [security](SECURITY.md), [contributing](CONTRIBUTING.md), [changes](CHANGELOG.md) and [roadmap](ROADMAP.md).
