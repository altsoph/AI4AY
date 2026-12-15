# AI4AY Static Showcase & Finalists Gallery

Live on GitHub Pages: **https://altsoph.github.io/AI4AY/**

Self-contained bilingual (`RU / EN`) project overview and interactive listening room of **25 blind-selected 3-channel AY-3-8910 finalists**.

- Open **[index.html](index.html)** directly in any browser (works offline via `file://` or on GitHub Pages, with project architecture notes, blind A/B experimental table, live 3-channel piano roll, clickable macrostructure sections, and seamless loop).
- `media/*.mp3` — authentic AY-3-8910 renders via Ayumi (1.7734 MHz ZX Spectrum clock).
- `media/*.ym` — 50 Hz `YM6!` hardware register streams for ZX Spectrum / Atari ST / YM players.
- `media/*.mid` — 3-channel arranged MIDI scores.
- Metadata & SHA-256 checksums: [tracks.json](tracks.json).

Rebuild from the working library:

```powershell
python tools/build_gallery.py
```
