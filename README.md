# World Builder Studio

**Luminovex · 0.1.0-rc.1 · Windows x64 · Python 3.12**

Build offline maps from geographic layers, inspect the results and ship ZIP packages with a SHA-256 manifest. The desktop app and command-line tools run independently. The interface is in Russian. The demo works without a network connection after setup.

![High detail preview of the fictional island](docs/island.png)

## Install and try it

Use a writable folder and the 64-bit CPython 3.12 Windows installer with Tcl/Tk and the Python launcher. Open PowerShell in the extracted source folder. Installation needs access to PyPI or a matching local wheel directory.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes --only-binary=:all: -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe demo.py
.\.venv\Scripts\python.exe world_builder.py verify output/island/packages
.\.venv\Scripts\python.exe studio.py
```

The demo renders a fictional island with a lake, roads, land cover and relief. It replaces its own sample files under `output/island/packages`. Expect a SHA-256 string and a verified `wb_island_standard` package. In **Карты** (Maps), select **Island** and switch between **Минимальная** (vector), **Средняя** and **Высокая** (tiles). Click **Проверить SHA‑256** to verify. If you changed the output directory, select the repository's output folder in **Ресурсы** (Resources).

## Generate a country

![Studio generation queue](docs/queue.png)

In **Генерация**, search by ISO code, select countries with Ctrl or Shift and click **Добавить в очередь**. The GUI starts offline on first use. Clear **Офлайн** to populate the cache, leave imagery off and choose **Запустить очередь**. Review **История** for job logs. The country list comes from Windows and does not guarantee source coverage.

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

## Rights and support

[MIT](LICENSE) covers original code and examples. Read [data and dependency terms](THIRD_PARTY.md) before sharing maps. Use trusted inputs only. See [security](SECURITY.md), [contributing](CONTRIBUTING.md), [changes](CHANGELOG.md) and [roadmap](ROADMAP.md).
