# AI4AY Static Showcase & Finalists Gallery

Live on GitHub Pages: **https://altsoph.github.io/AI4AY/**

English-first (`EN / RU`) project overview and interactive listening room featuring **20 curated 3-channel AY-3-8910 compositions** (`15 × 5★` and `5 × 4★`, zero duplicate seeds).

- Covers **6 distinct AY-3-8910 instrument & octave ensembles** (celesta `+1 oct`, baritone cello `−1 oct` + high bells, baroque `8'+4'` harpsichord with 20 ms plectrum chiff, bowed fade-in swell & tremolo, phase-locked `R13` analog sawtooth synth bass, and singing flute & lute) across **9 classic ZX Spectrum macrostructures**, 16 keys, and `94–150 BPM`.
- Open **[index.html](index.html)** directly in any browser (works offline via `file://` or on GitHub Pages, with project architecture notes, live 3-channel piano roll, clickable macrostructure sections, and seamless loop).
- `media/*.mp3` — cycle-accurate AY-3-8910 renders via Ayumi (1.7734 MHz ZX Spectrum clock).
- `media/*.ym` — 50 Hz `YM6` hardware register streams for ZX Spectrum / Atari ST / YM players.
- `media/*.mid` — 3-channel arranged MIDI scores.
- Metadata & SHA-256 checksums: [tracks.json](tracks.json).

Rebuild from the working library:

```powershell
python tools/build_gallery.py
```
