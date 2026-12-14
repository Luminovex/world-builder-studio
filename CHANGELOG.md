# Changelog

## 0.2.0

- Build and view a country in one workspace with live render previews, stage counters and source coverage.
- Pan, zoom, draw and adjust the image, then render a separate PNG. Edits last for the current session.
- Explain how to recover from missing offline inputs.

## 0.1.0 (2026-12-14)

First stable release for the standard map workflow on Windows x64. Satellite generation remains experimental.

- Start from a Windows launcher and build an offline sample directly in Studio.
- Export a readable CREDITS.txt with verified packages and surface incomplete attribution.
- Inspect interrupted builds in History and retry without overwriting earlier work.
- Check cached range lengths and metadata before offline reads. Redact sensitive URL components in cache errors.

- Switch between English and Russian on the desktop without restarting Studio. The language choice persists between sessions.
- Localize country names with Windows ICU when available.

## 0.1.0-rc.1 (2026-12-14)

First standalone candidate. Includes the Windows queue, source cache, vector and raster processing, local preview, verified ZIP export and a synthetic offline example. Studio launches the Python generator directly. Country names come from Windows. The default regional imagery registry is empty.
