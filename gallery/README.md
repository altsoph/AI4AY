# AI4AY Static Showcase & Finalists Gallery

Live on GitHub Pages: **https://altsoph.github.io/AI4AY/**

English-first (`EN / RU`) project overview and interactive listening room featuring **32 curated 3-channel AY-3-8910 compositions** (`15 × 5★` and `17 × 4★`, zero duplicate seeds).

- Covers **7 AY-3-8910 ensemble modes** (`6` dedicated instrument & octave ensembles — celesta `+1 oct`, baritone cello `−1 oct` + high bells, baroque `8'+4'` harpsichord with 20 ms plectrum chiff, bowed fade-in swell & tremolo, phase-locked `R13` analog sawtooth synth bass with octave slap & free-window `R13` lead accents, and singing flute & lute — plus **multi-ensemble chapter rotation**) across **10 classic ZX Spectrum macrostructures**, **19 keys**, 4 meters (`4/4`, `3/4`, `6/8`, `2/4`), and `94–150 BPM`.
- Open **[index.html](index.html)** directly in any browser (works offline via `file://` or on GitHub Pages, with project architecture notes, live 3-channel piano roll, stereo stage switch, clickable macrostructure sections, and loop).
- `media/*.mp3` — cycle-accurate ACB stereo AY-3-8910 renders via Ayumi (1.7734 MHz ZX Spectrum clock).
- `media/*.ym` — 50 Hz `YM6` hardware register streams for ZX Spectrum / Atari ST / YM players.
- `media/*.vt2` — Vortex Tracker II modules (PT3.7 compatible) with hardware `R13` shapes and loop points.
- `media/*.ayz` + `media/ai4ay_z80_player.asm` — bit-exact lossless compact Z80 `AYZ1` register streams (`~75%` smaller than `YM6`) and `sjasmplus` / `pasmo` `IM 1` / `IM 2` Z80 player with beat/bar/chapter sync flags.
- `media/*.mid` — 3-channel arranged MIDI scores.
- Metadata & SHA-256 checksums: [tracks.json](tracks.json).

Rebuild from the working library (or refresh directly from `gallery/media/*.ym` with `--from-gallery --reencode`):

```powershell
python tools/build_gallery.py
```
