# Example collections

**[Rated 4 — 1 December 2026](ai4ay-rated-4-2026-12-01/index.html)**: 18 tracks (7 ACE, 11 SkyTNT), selected by an exact user rating of 4 from the original review.

Open the linked `index.html` directly in a browser to listen offline. The page starts in English and offers Russian. Titles, descriptions and review comments retain their original wording.

The adjacent **`ai4ay-rated-4-2026-12-01.zip`** is a complete portable copy: all available audio versions and MP3, MIDI, YM, prompts, generation parameters, provenance, internal evaluations, reviews and processing sources. Its contents are also unpacked in `ai4ay-rated-4-2026-12-01/`. Model weights are not duplicated; older tracks may lack later-added job logs.

Get the bundle from [GitHub Releases](https://github.com/altsoph/AI4AY/releases/tag/examples-2026-12-01), or run `python tools/download_examples.py` from the project root. The downloader checks the archive SHA-256 against [release.json](release.json), verifies all extracted files and preserves an existing modified copy.

These are frozen examples, independent of changes in the working library. Binary exports are stored locally, outside Git; include this folder when copying or backing up the workshop.

To make a new snapshot without overwriting an earlier selection:

```powershell
python tools/export_examples.py --name rated-4-YYYY-MM-DD
```

The exporter freezes the current reviews and descriptions, selects rating **exactly 4**, and verifies every archive file against SHA-256 before extracting. `selection.json` records the selected track IDs and reviews; `SHA256SUMS.json` covers every other file in the bundle.
