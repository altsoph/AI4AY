# Components and provenance

MusicLab keeps model generation local. Pinned upstream sources are installed by `bootstrap.py`; licenses remain in each vendor checkout. No third-party model is represented as an original MusicLab model.

| Component | Source / pinned version | Terms / role |
|---|---|---|
| SkyTNT MIDI model code | https://github.com/SkyTNT/midi-model · `f504d5cb58f769ab0f2909c679238f6621034573` | Apache-2.0; MIDI generation |
| SkyTNT weights | `skytnt/midi-model-tv2o-medium` · `0f8f265d4330f4e46527ac2313200254c5757f5f` | See upstream model card; receipt in `data/model/provenance.json` |
| ACE-Step 1.5 code | https://github.com/ACE-Music/ACE-Step-1.5 · `ca1e85fe9430179831e6bc6be790c332190a3866` | MIT, © 2026 ACEStep; audio generation |
| ACE weights | `ACE-Music/Ace-Step1.5` · `19671f406d603126926c1b7e2adc169acbcade22` | DiT turbo, VAE and Qwen text encoder; file receipts in `data/ace/model-provenance.json` |
| Basic Pitch | https://github.com/spotify/basic-pitch · 0.4.0, ONNX model SHA-256 `2c3c1d144bfa61ad236e92e169c13535c880469a12a047d4e73451f2c059a0ec` | Apache-2.0; audio-to-note transcription |
| Ayumi JS | https://github.com/alexanderk23/ayumi-js · `3a1fb9120cc2c5ef8f538af59b46701e4c2305bb` | MIT; original Ayumi © Peter Sovietov, https://github.com/true-grue/ayumi |
| ST-Sound-derived YM/LH5 | `synthesis/ym.js`, `synthesis/lh5.js` | GPL-2.0-or-later; © 1995–1999 Arnaud Carre; LH5 algorithm Haruhiko Okumura (1991), Kerwin F. Medina (1996) |

The complete source of the adapted YM/LH5 modules is included, with the original GPL text in `licenses/stsound-GPL.txt`. These modules were copied from the existing pure-JavaScript player into this standalone tool; no running game engine is required. Ayumi and model licenses are also copied into `licenses/` for the prepared distribution.

FFmpeg/ffprobe and Node are copied from the local installation during bootstrap. Their build-specific licenses and corresponding upstream source obligations remain applicable; copying the executable is not a relicensing. The prepared FFmpeg build configuration is recorded in `licenses/ffmpeg-build.txt`. Python package versions are in `tools/music_lab/requirements-*-lock.txt`; installed package metadata retains package licenses.

Imported MIDI seeds, descriptions and generated media retain their provenance. This tool does not confer new rights to redistribute third-party seeds. Models' license notices do not guarantee that any particular generated output is exclusive or unrestricted. Original and processed audio remain separate artifacts.
