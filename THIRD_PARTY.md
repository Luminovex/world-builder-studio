# Third-party materials

The source ZIP contains no dependency wheels, map datasets, satellite pixels, flag collection or downloaded cache. The two screenshots show the desktop application with Windows country names and an original synthetic example. Dependencies are installed separately. See requirements.txt for exact versions and Windows wheel hashes.

## Windows launcher

The unsigned EXE includes the Studio payload and project artwork. It downloads the [Astral standalone build of CPython 3.12.16](https://github.com/astral-sh/python-build-standalone/releases/tag/20261211) on first use and verifies the archive digest in windows/Launcher.cs before extraction. The runtime, Tcl/Tk and third-party wheels are installed separately. Preserve upstream notices if redistributing any installed files.

## Python distributions

License identifiers below come from the selected wheel metadata. Review the notices inside the exact wheels before making a binary bundle.

| Packages | Declared terms |
| --- | --- |
| affine, click, psutil, rasterio, shapely | BSD-3-Clause |
| attrs, pyogrio, pyparsing, pyproj | MIT |
| certifi | MPL-2.0 |
| packaging | Apache-2.0 OR BSD-2-Clause |
| Pillow | MIT-CMU |
| NumPy | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |

Python and Tcl/Tk are supplied by the user. Native libraries including GDAL, GEOS and PROJ can have additional notices. This review covers source distribution only.

## Runtime data

Source metadata in the manifest is a starting point. Before sharing a generated map, record the exact source versions, check each license, retain notices, link applicable terms and document modifications. The application does not automatically produce all required notices.

| Layer | Review before distributing output |
| --- | --- |
| [Natural Earth](https://www.naturalearthdata.com/about/terms-of-use/) | Public domain. Acknowledge the project where practical. |
| [GeoNames](https://www.geonames.org/export/) | CC BY. Credit GeoNames for country metadata and populated places and check the dump terms. |
| [geoBoundaries](https://www.geoboundaries.org/) | Check the particular boundary record and credit geoBoundaries and its sources. The default filter accepts a limited set of license labels. Other records can carry database obligations. |
| [ESA WorldCover](https://esa-worldcover.org/en/data-access) | CC BY 4.0. Use the official 2021 attribution and mark changes. |
| [Copernicus DEM GLO-90](https://dataspace.copernicus.eu/sites/default/files/media/files/2025-06/copernicus_contributing_mission_data_access_v2_cop_dem_licenses.pdf) | Product-specific terms. Copy the complete applicable adapted-data notice from the GLO-90 section into the final credits. |
| [Sentinel-2 mosaics](https://source.coop/tge-labs/sentinel-2-quarterly-cloudless-mosaics) | Optional. Follow the linked Copernicus legal notice, year and modification requirements. |
| Regional orthophotos | No active providers shipped. Verify service access, caching and derivative redistribution separately for each proposed provider. |

[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) applies only where specified by the source. Do not assume MIT applies to generated geographic content.

## South Korea presentation

The [video and screenshots](docs/map-credits.txt) show a rendered map. They include modified data under the [Copernicus DEM terms](https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM) and [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Keep the notices with these media. No source datasets are bundled.

## Godot editor and geographic sample

The Windows editor embeds Godot 4.5.1. Open Credits inside the executable for the engine license and component notices. See [Godot licensing](https://godotengine.org/license/) and [the upstream copyright inventory](https://github.com/godotengine/godot/blob/4.5.1-stable/COPYRIGHT.txt).

The executable embeds a transformed terrain grid for South Korea. The source archive and Git tree omit the generated grid. The elevation, land cover, country outline and road mask were reprojected, resampled and stylized. The same [credits](docs/map-credits.txt) apply to this grid and the Korean screenshots and video. Copy them with derivatives. Vegetation, building instances and brush edits are illustrative.
