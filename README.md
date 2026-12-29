# AI4AY

Generate music locally with ACE-Step or SkyTNT, adapt it to three AY/YM channels, compare versions and keep the tracks you like.

[Live showcase & gallery](https://altsoph.github.io/AI4AY/) · [Русская инструкция](README.ru.md) · [Finalists gallery](gallery/README.md) · [Rated-4 examples](examples/README.md) · [Components and licenses](THIRD_PARTY.md)

## Run

On a prepared installation, open **`run.cmd`**, or run:

```powershell
python main.py --open
```

The interface opens at **http://127.0.0.1:8878/**. English is the default; EN/RU is available in the header. Generation runs on the local machine. No agent or hosted music API is needed.

On a new Windows machine, install Python 3.11, [uv](https://docs.astral.sh/uv/), Git, Node.js and FFmpeg/ffprobe, then:

```powershell
git clone https://github.com/altsoph/AI4AY.git
cd AI4AY
python bootstrap.py
python main.py --open
```

Generation requires an NVIDIA GPU and compatible CUDA driver. Tested with Windows, Python 3.11, CUDA 12.1 PyTorch and a TITAN RTX with 24 GB VRAM. CPU generation is not implemented. Bootstrap downloads pinned model versions and creates separate Python environments for ACE and SkyTNT. It needs internet access and several GB of disk space. Playback and exports do not load models into the GPU.

`python main.py --port 8880 --open` uses another port. Closing a browser tab does not cancel generation; use the job's Stop button. Interrupted jobs can be resumed.

## Create and listen

- Start with **No template**. Enter your own title and description, choose a model, tempo, key and meter. Themes are not restricted to a built-in list.
- **ACE-Step** generates audio from the musical description. Basic Pitch transcribes notes; the tool builds a three-channel arrangement.
- **SkyTNT** continues MIDI, not prose. Upload your own primer (up to 64 KB), use the notes saved in a template, or choose from **11 opening seed archetypes** (`Auto · diverse openings` by default). Short four-bar melodic hooks are expanded mechanically into classic looped AY macrostructures and voiced across **six AY-3-8910 instrument & octave ensembles plus a multi-ensemble chapter journey** (`Auto · diverse ensembles & octaves` by default, `Multi-ensemble chapter journey` rotating timbres across sections, or manual choice of celesta `+1 oct`, baritone cello `−1 oct` + bells, baroque `8'+4'` harpsichord, bowed fade-in swell, `R13` analog sawtooth synth bass with syncopated octave slap & free-window `R13` lead accents, or singing flute & lute).
- **Hardware interrupt sync & stereo stage**: select the exact interrupt rate (`50.00 Hz` standard YM6, `50.08 Hz` ZX Spectrum 128K PAL ULA, or `48.83 Hz` Pentagon 128), render panning (`Stereo ACB`, `Stereo ABC`, or `Mono`), and compare `Stereo / Narrow / Mono` staging live in the player. Optional `cueSheet` inputs emit frame-accurate chapter and beat cue tables (`*-cues.json`).
- **Heritage DNA (`heritage`)** combines transformed two-bar motivic seeds inspired by classic 1980s ZX Spectrum soundtracks (`presets/dizzy_heritage.json`) with SkyTNT answers, **10 mechanical game macrostructures** (stepping sequences, palindrome arches, escalating choruses, progressive `1→2→3` channel passacaglias, baritone-bell swaps, and non-repeating overture + game loop), and the six AY-3-8910 ensembles.
- **Blind review mode** (`?blind=1` or the header toggle) shuffles tracks deterministically under three-character blind codes and hides titles, models, prompts and raw audio until unblinded.
- Save the form as a template, update it or delete it. Templates, including uploaded MIDI primers, live in `data/templates.json`. **Add example templates** imports optional starting points; they are editable and are not required for generation.
- Jobs store a snapshot of their inputs. Editing or removing a template does not change an existing job or generated track.
- Progress stays visible below the generator, including the current stage, processed variants and fully prepared tracks. Model loading is indeterminate; SkyTNT also reports its current retry and generated event count. Reloading the page restores the current progress.
- Compare the original ACE recording, AY arrangement, isolated melody and YM2149 version. Review with a rating, keep/revise/reject decision, timestamped comments and an editable description.
- Filter and sort by rating, decision, comments and review state. Track links preserve the selection. Browser preferences and unfinished edits survive a reload.

Automatic checks flag single-note and alternating two-note stutters, gaps, leaps, key violations, channel sparsity, echo clashes across chord boundaries, and three-pair minor-2nd/9th clashes (`ChA–ChC`, `ChA–ChB`, `ChB–ChC`). They are not a musical taste score. Generation may retry; intermediate attempts and checks remain available. Symbolic macrostructure tracks compile with a dominant turnaround pickup and a `YM6` `loopFrame` pointer (including one-shot overtures that loop back to bar 9); older imported or raw audio clips simply repeat from the start.

## Export and examples

Export the current audio version as MP3, download a ready-to-edit **Vortex Tracker II module (`.vt2`, PT3.7 compatible)**, export a **ZX Spectrum Z80 hardware bundle (`.ayz` lossless compact register stream + `sjasmplus`/`pasmo` `IM 1`/`IM 2` Z80 player `.asm` + scene `cues.json`)**, or save one/multiple complete tracks as ZIP. Full ZIP exports include available WAV/MP3, MIDI, YM6, `.vt2`, `.ayz`, Z80 player `.asm`, scene cues, prompts, model/code revisions, seed and sampler settings, descriptions, reviews, automatic checks, intermediate files and processing sources. SHA-256 covers every archive member. Model weights are referenced, not duplicated. Early imported tracks may lack later-added job logs.

The in-repo **[Finalists gallery](gallery/README.md)** (`gallery/index.html`) contains **40 curated AY-3-8910 finalists** (`29 × 5★` and `11 × 4★` picks — `30` pure SkyTNT and `10` ZX Heritage compositions — spanning seven AY ensemble modes, all 24 major and minor keys, 4 meters `4/4`, `3/4`, `6/8`, `2/4`, `94–150 BPM`, and ten classic ZX Spectrum macrostructures, with zero duplicate seeds) alongside ACB stereo MP3 renders, 50 Hz `YM6` register streams, `.vt2` Vortex Tracker II modules, lossless compact Z80 `.ayz` streams + Z80 `.asm` player, three-channel MIDI files, and an offline/GitHub Pages 3-channel piano-roll player. Rebuild it anytime with `python tools/build_gallery.py` (or `python tools/build_gallery.py --from-gallery --reencode` without `data/`).

The earlier [example collection](examples/README.md) contains **18 tracks rated exactly 4** from the original December 1 review. Its offline EN/RU listening page and full archive are available in [Releases](https://github.com/altsoph/AI4AY/releases/tag/examples-2026-12-01). To download and verify them into this checkout:

```powershell
python tools/download_examples.py
```

Open the printed `index.html` path in a browser. The examples are a frozen export, separate from the editable working library.

## Data and compatibility

Back up **`data/`** for the complete working library, reviews, descriptions, templates, jobs and model receipts. Back up `examples/` for downloaded bundles. These folders' large contents, local runtimes and model weights are excluded from Git. A fresh clone starts with an empty library.

AI4AY was previously called MusicLab. Existing track IDs, library identities and review revisions are unchanged. Legacy browser settings and pending edits are copied into the AI4AY namespace; old copies are retained. Historical job recipes retain their original provenance. A rename does not regenerate music or clear reviews.

Use only one server per data directory. Concurrent review and template changes are checked by revision; a stale tab cannot silently overwrite a newer value. Unfinished text remains available after conflicts.

## Development

Python's standard library runs the HTTP server and job queue. The interface is plain JavaScript. Node runs the audio synthesis scripts; FFmpeg creates MP3 files. Model dependencies are pinned separately in `tools/generation/requirements-*-lock.txt`.

```powershell
python tools/build_interface.py
python tools/build_gallery.py
python -m unittest discover -s tests -p "test*.py" -v
python tests/templates_browser.py
python tests/progress_browser.py
python tests/smoke_browser.py
python tests/filter_browser.py
python tests/language_browser.py
```

Browser checks use Playwright and installed Chrome. Template checks use an isolated library without model workers; media checks need a prepared local library. Filter/language checks use the running server and intercept review writes. Do not run these browser checks concurrently on the same test ports.

`app/player.js` and `app/i18n.js` are bundled into `app/ai4ay.js`; rebuild after edits. `app/workbench.js` contains generation, templates and export controls. Design decisions and references are in [docs/interface-review.md](docs/interface-review.md).

Original application code is covered by the repository's MIT license. Imported components retain their own licenses, including the GPL-2.0-or-later YM/LH5 modules; see [THIRD_PARTY.md](THIRD_PARTY.md).
