"""Acceptance hoop tests for composer arrangement, quality checks, stereo Ayumi, PAL sync, and VT2/Z80 hardware exports."""
from pathlib import Path
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools/generation'))

from ai4ay.exporting import Exporter
from ai4ay.jobs import Jobs
from ai4ay.storage import AppError, Library, atomic_json
from ai4ay.zx_export import (
    build_cues_fallback,
    decode_ayz,
    generate_z80_player_asm,
    parse_ym_bytes,
    validate_vt2,
    ym_to_ayz,
    ym_to_vt2,
)
from composer_arrange import (
    choose_opening_staging,
    compose_full_piece,
    composition_quality,
    evaluate_short_hook,
    hook_fingerprint_similarity,
    hook_similarity_fingerprint,
    hw_env_cents_error,
    is_primer_parrot,
    sanitize_echo_clashes,
    snap_tracker_bpm,
)


def sample_core_a():
    # Catchy 4-bar F# minor hook with clear rhythmic motif and stepwise + triad contour
    pitches_b01 = [66, 69, 73, 71, 69, 68, 69, 73, 71, 69, 66]
    durs_b01 = [0.5, 0.5, 1.0, 0.5, 0.5, 0.5, 0.5, 1.0, 0.5, 0.5, 2.0]
    pitches_b23 = [74, 73, 71, 69, 68, 69, 71, 68, 69, 73]
    durs_b23 = [0.75, 0.25, 0.5, 0.5, 1.0, 0.5, 0.5, 1.0, 1.0, 2.0]
    notes = []
    t = 0.0
    for p, d in zip(pitches_b01 + pitches_b23, durs_b01 + durs_b23):
        notes.append(dict(channel=0, pitch=p, start=round(t, 4), duration=d, velocity=86))
        t += d
    return notes


def base_style(**overrides):
    st = dict(
        id='test-fsharp',
        theme='test-fsharp',
        title='Orbital Gate',
        brief='Test piece',
        source='skytnt',
        bpm=125,
        key='F# Minor',
        root=66,
        scale=[0, 2, 3, 5, 7, 8, 10],
        meter=[4, 4],
        pitchRange=[60, 80],
        featureMode='synergy',
    )
    st.update(overrides)
    return st


class ComposerAndHardwareTests(unittest.TestCase):
    def test_demoscene_saw_synth_preserves_octave_slap_and_multiplexes_r13(self):
        style = base_style(instrumentProfile='demoscene_saw_synth', form='dizzy6_stepping_sequence')
        piece = compose_full_piece(sample_core_a(), None, style, index=0)
        self.assertTrue(piece['qc']['pass'], piece['qc']['reasons'])

        bass_notes = [n for n in piece['notes'] if n['channel'] == 2]
        hw_saw = [n for n in bass_notes if n.get('inst') == 'bass_hw_saw']
        slap_oct = [n for n in bass_notes if n.get('inst') == 'bass_bouncy' and n['pitch'] >= 45]
        self.assertGreater(len(hw_saw), 40)
        self.assertTrue(all(33 <= n['pitch'] <= 45 for n in hw_saw))
        self.assertGreaterEqual(len(slap_oct), 16, 'Upper-octave slap bass jumps must not collapse into low octave')

        lead_sync = [n for n in piece['notes'] if n['channel'] == 0 and n.get('inst') == 'lead_sync_saw']
        self.assertGreaterEqual(len(lead_sync), 2, 'Climax lead should schedule R13 sync-saw accents')

        node = shutil.which('node')
        if not node:
            self.skipTest('node binary not found')

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src_dir = tmp_path / 'generated'
            pub_dir = tmp_path / 'public'
            src_dir.mkdir()
            pub_dir.mkdir()
            ppq = 480
            rec = dict(
                id='r109-sky-test-saw-1',
                round='109',
                variant='A',
                seed=42,
                temperature=0.9,
                model='skytnt/midi-model-tv2o-medium',
                modelRevision='test',
                codeRevision='test',
                promptTicks=0,
                ppq=ppq,
                generatedEvents=64,
                durationBeats=piece['totalBeats'],
                loopBeat=piece['loopBeat'],
                frameRate=piece['frameRate'],
                cues=piece['cues'],
                blockProfiles=piece['blockProfiles'],
                seamlessLoop=True,
                trackerEngine='ai4ay-tracker-v4',
                formSummary=piece['formSummary'],
                instrumentProfile=piece['instrumentProfile'],
                reviewQC=piece['qc'],
                style=piece['style'],
                notes=[
                    {
                        **{k: v for k, v in n.items() if k not in ('start', 'duration')},
                        't': round(n['start'] * ppq),
                        'duration': max(1, round(n['duration'] * ppq)),
                    }
                    for n in piece['notes']
                ],
                drums=[dict(t=round(d['start'] * ppq), kind=d['kind'], channel=d['channel']) for d in piece['drums']],
            )
            (src_dir / 'r109-sky-test-saw-1.json').write_text(json.dumps(rec), encoding='utf8')
            (src_dir / 'r109-sky-test-saw-1-raw.mid').write_bytes(b'MThd\x00\x00\x00\x06\x00\x01\x00\x01\x01\xe0MTrk\x00\x00\x00\x04\x00\xff/\x00')
            (src_dir / 'r109-sky-test-saw-1-primer.mid').write_bytes(b'MThd\x00\x00\x00\x06\x00\x01\x00\x01\x01\xe0MTrk\x00\x00\x00\x04\x00\xff/\x00')

            env = dict(os.environ, MUSIC_BUILD_SOURCE=str(src_dir), MUSIC_BUILD_DEST=str(pub_dir))
            subprocess.run([node, str(ROOT / 'tools/generation/build_audio.mjs')], cwd=ROOT, env=env, check=True, capture_output=True)
            subprocess.run([node, str(ROOT / 'tools/generation/render_ayumi.mjs')], cwd=ROOT, env=env, check=True, capture_output=True)

            song = parse_ym_bytes((pub_dir / 'r109-sky-test-saw-1.ym').read_bytes())
            ch_a_env = 0
            ch_c_env = 0
            for f in range(song['frames']):
                r8 = song['registers'][f * 14 + 8]
                r10 = song['registers'][f * 14 + 10]
                a_on = (r8 & 16) != 0
                c_on = (r10 & 16) != 0
                self.assertFalse(a_on and c_on, f'Frame {f} assigned R13 to ChA and ChC simultaneously')
                if a_on:
                    ch_a_env += 1
                if c_on:
                    ch_c_env += 1
            self.assertGreater(ch_c_env, 100)
            self.assertGreater(ch_a_env, 10, 'Lead R13 sync-saw never activated during free R13 windows')

            # Verify 2-channel stereo WAV output and true L/R separation
            wav_bytes = (pub_dir / 'r109-sky-test-saw-1-ayumi.wav').read_bytes()
            num_ch, sample_rate, byte_rate, block_align, bits = struct.unpack('<HIIHH', wav_bytes[22:36])
            self.assertEqual(num_ch, 2)
            self.assertEqual(sample_rate, 44100)
            self.assertEqual(byte_rate, 44100 * 4)
            self.assertEqual(block_align, 4)
            self.assertEqual(bits, 16)
            n_check = min(44100 * 6, (len(wav_bytes) - 44) // 4)
            lr_diff = sum(
                abs(struct.unpack_from('<hh', wav_bytes, 44 + i * 4)[0] - struct.unpack_from('<hh', wav_bytes, 44 + i * 4)[1])
                for i in range(0, n_check, 16)
            ) / max(1, n_check // 16)
            self.assertGreater(lr_diff, 150.0, 'Stereo ACB render collapsed to identical L/R mono')

            # Verify solo lead WAV exists and is non-silent even on R13 lead frames
            lead_wav = (pub_dir / 'r109-sky-test-saw-1-lead.wav').read_bytes()
            self.assertEqual(struct.unpack('<H', lead_wav[22:24])[0], 1)

    def test_solo_lead_r13_isolation_preserves_channel_a_envelope(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('node binary not found')
        script = (
            "import {isolateLeadSong} from './tools/generation/render_ayumi.mjs';"
            "const regs=new Uint8Array(3*14);"
            "regs[7]=0b00111000;regs[8]=16;regs[11]=100;regs[12]=0;regs[13]=14;"
            "regs[14+7]=0b00111000;regs[14+8]=12;regs[14+10]=16;regs[14+13]=12;"
            "regs[28+7]=0b00111000;regs[28+8]=16;regs[28+13]=255;"
            "const solo=isolateLeadSong({frames:3,clock:1773400,rate:50,registers:regs});"
            "console.log(JSON.stringify([solo.registers[13],solo.registers[14+13],solo.registers[28+13],solo.registers[14+10]]));"
        )
        out = subprocess.check_output([node, '--input-type=module', '-e', script], cwd=ROOT, text=True).strip()
        r13_f0, r13_f1, r13_f2, r10_f1 = json.loads(out)
        self.assertEqual(r13_f0, 14, 'Channel A R13 trigger must be preserved in solo lead')
        self.assertEqual(r13_f1, 255, 'Channel C R13 trigger must be masked when Channel A is on software ADSR')
        self.assertEqual(r13_f2, 12, 'Carried-over R13 shape must restore when Channel A re-enters hardware envelope')
        self.assertEqual(r10_f1, 0, 'Channel C volume must be zeroed in solo lead')

    def test_orchestral_journey_and_pal_cue_sheet_sync(self):
        zx128_fps = 50.080126
        pentagon_fps = 48.828125
        self.assertAlmostEqual(snap_tracker_bpm(125, [4, 4], frame_rate=zx128_fps), round(60.0 * zx128_fps / 24, 4))
        self.assertAlmostEqual(snap_tracker_bpm(122, [4, 4], frame_rate=pentagon_fps), round(60.0 * pentagon_fps / 24, 4))

        style = base_style(instrumentProfile='orchestral_journey', frameRate=zx128_fps, form='seymour_overture_loop')
        piece = compose_full_piece(sample_core_a(), None, style, index=0)
        self.assertTrue(piece['qc']['pass'], piece['qc']['reasons'])
        self.assertGreaterEqual(len(set(piece['blockProfiles'])), 4, 'orchestral_journey must rotate across >=4 AY ensembles')
        self.assertLessEqual(piece['qc']['loopSeamSemitones'], 5)

        cues = piece['cues']
        self.assertAlmostEqual(cues['frameRate'], zx128_fps, places=5)
        self.assertEqual(cues['framesPerBeat'], 24)
        self.assertEqual(cues['framesPerBar'], 96)
        self.assertEqual(cues['totalFrames'], piece['totalBars'] * 96)
        self.assertEqual(cues['loopFrame'], 8 * 96)
        self.assertEqual(len(cues['chapters']), 7)

        # Custom scene cueSheet pairing +1 oct celesta and -1 oct baritone cello chapters must still align loop seam
        cue_style = base_style(
            frameRate=50.0,
            cueSheet=[
                dict(src='A', bars=8, profile='music_box_celesta', label='Intro Celesta'),
                dict(src='B', bars=8, profile='baritone_cello_duet', label='Cello Act'),
                dict(src='A', bars=8, profile='demoscene_saw_synth', climax=True, label='Climax Saw'),
                dict(src='A', bars=8, profile='baritone_cello_duet', closing=True, label='Outro'),
            ],
        )
        cue_piece = compose_full_piece(sample_core_a(), None, cue_style, index=0)
        self.assertEqual(cue_piece['totalBars'], 32)
        self.assertLessEqual(cue_piece['qc']['loopSeamSemitones'], 5)

    def test_hook_alternating_stutter_and_3pair_dissonance_guards(self):
        st = base_style()
        trill_pitches = [66, 68, 66, 68, 66, 68, 73, 71, 69, 71, 69, 71, 69, 73, 71, 66]
        trill = [dict(channel=0, pitch=p, start=i * 1.0, duration=1.0, velocity=85) for i, p in enumerate(trill_pitches)]
        ev_bad = evaluate_short_hook(trill, st)
        self.assertFalse(ev_bad['valid'])
        self.assertEqual(ev_bad['reason'], 'alternating_trill_stutter')

        ev_good = evaluate_short_hook(sample_core_a(), st)
        self.assertTrue(ev_good['valid'], ev_good)

        # Echo clash sanitizer removes or retunes minor-2nd echo rub against ChB
        raw_notes = [
            dict(channel=0, pitch=72, start=0.0, duration=0.5, velocity=88, inst='lead_flute'),
            dict(channel=0, pitch=72, start=0.5, duration=0.5, velocity=45, inst='lead_echo'),
            dict(channel=1, pitch=71, start=0.5, duration=0.5, velocity=76, inst='counter_lute'),
            dict(channel=2, pitch=48, start=0.0, duration=1.0, velocity=80, inst='bass_bouncy'),
        ]
        chords = [dict(name='V', root_pc=7, triad=[0, 4, 7], start=0.0, duration=4.0)]
        cleaned = sanitize_echo_clashes(raw_notes, chords=chords)
        for e in [n for n in cleaned if n.get('inst') == 'lead_echo']:
            self.assertNotIn((e['pitch'] - 71) % 12, (1, 11))

        # composition_quality catches ChA-vs-ChB minor-2nd rub even when ChA-vs-ChC bass is consonant
        core = sample_core_a()
        piece = compose_full_piece(core, None, st)
        poisoned = [dict(n) for n in piece['notes'] if n['channel'] != 1]
        for lead_n in [n for n in poisoned if n['channel'] == 0]:
            poisoned.append(dict(channel=1, pitch=lead_n['pitch'] - 1, start=lead_n['start'], duration=lead_n['duration'], velocity=82, inst='counter_lute'))
        bad_qc = composition_quality(poisoned, piece['style'], piece['totalBeats'], core, 0.0)
        self.assertFalse(bad_qc['pass'])
        self.assertIn('inter_channel_clash', bad_qc['reasons'])
        self.assertGreater(bad_qc['pairwiseMinor9thShare'], 0.10)

    def test_vt2_and_ayz1_lossless_roundtrip_and_exporter_endpoints(self):
        sample_ym = next((ROOT / 'gallery/media').glob('*.ym'))
        ym_bytes = sample_ym.read_bytes()
        song = parse_ym_bytes(ym_bytes)

        vt2_text = ym_to_vt2(song, title='Test Export', author='AI4AY', bpm=125.0, meter=(4, 4))
        vt2_stats = validate_vt2(vt2_text)
        self.assertTrue(vt2_stats['valid'])
        self.assertEqual(vt2_stats['totalRows'], song['frames'])
        self.assertLessEqual(vt2_stats['uniquePatterns'], 85)

        cues = build_cues_fallback(song, bpm=125.0, meter='4/4', form_summary="AA' → BB' → CC'")
        ayz_bytes = ym_to_ayz(song, cues=cues)
        self.assertLess(len(ayz_bytes), len(ym_bytes) // 2)
        decoded = decode_ayz(ayz_bytes, verify_loop_frames=24)
        self.assertEqual(decoded['registers'], song['registers'])
        self.assertGreater(len(decoded['syncEvents']), 20)

        asm_src = generate_z80_player_asm('test.ayz', title='Test Export', frame_rate=50.08)
        self.assertIn('ayz_init:', asm_src)
        self.assertIn('ayz_tick:', asm_src)
        self.assertIn('INCBIN "test.ayz"', asm_src)

        # Verify Exporter.vt2, Exporter.z80, and Jobs validation for new parameters
        with tempfile.TemporaryDirectory() as tmp:
            lib = Library(tmp)
            shutil.copy2(sample_ym, lib.public / 'demo.ym')
            m = lib.manifest()
            m['tracks'] = [dict(id='demo', title='Demo Track', model='skytnt', bpm=125, meter='4/4', files=dict(ym='demo.ym'))]
            atomic_json(lib.manifest_path, m)
            exp = Exporter(ROOT, lib)
            vt2_file = exp.vt2('demo')
            self.assertTrue(vt2_file.exists())
            self.assertTrue(validate_vt2(vt2_file.read_text(encoding='utf8'))['valid'])

            z80_zip = exp.z80('demo')
            with zipfile.ZipFile(z80_zip) as zf:
                names = set(zf.namelist())
                self.assertIn('demo.ayz', names)
                self.assertIn('demo_z80_player.asm', names)
                self.assertIn('demo.vt2', names)
                self.assertIn('demo_cues.json', names)
                self.assertEqual(decode_ayz(zf.read('demo.ayz'))['registers'], song['registers'])

            jobs = Jobs(ROOT, lib, start_worker=False)
            try:
                job = jobs.submit(dict(
                    model='sky',
                    title='PAL Scene',
                    instrumentProfile='orchestral_journey',
                    frameRate=50.080126,
                    stereoMode='acb',
                    cueSheet=[dict(src='A', bars=8, profile='harpsichord_consort', label='Act I')],
                ))
                cfg = json.loads((lib.data / job['config']).read_text(encoding='utf8'))
                self.assertEqual(cfg['stereoMode'], 'acb')
                self.assertEqual(cfg['prompts'][0]['instrumentProfile'], 'orchestral_journey')
                self.assertAlmostEqual(cfg['prompts'][0]['frameRate'], 50.080126, places=5)
                with self.assertRaises(AppError):
                    jobs.submit(dict(model='sky', title='Bad FPS', frameRate=12.0))
                with self.assertRaises(AppError):
                    jobs.submit(dict(model='sky', title='Bad Stereo', stereoMode='quad'))
            finally:
                jobs.close()

    def test_2_4_meter_and_synergy_rich_harmony(self):
        core_2_4 = [
            dict(channel=0, pitch=68, start=0.0, duration=0.5, velocity=86),
            dict(channel=0, pitch=71, start=0.5, duration=0.5, velocity=84),
            dict(channel=0, pitch=73, start=1.0, duration=1.0, velocity=88),
            dict(channel=0, pitch=75, start=2.0, duration=0.5, velocity=85),
            dict(channel=0, pitch=73, start=2.5, duration=0.5, velocity=83),
            dict(channel=0, pitch=71, start=3.0, duration=0.5, velocity=84),
            dict(channel=0, pitch=70, start=3.5, duration=0.5, velocity=82),
            dict(channel=0, pitch=68, start=4.0, duration=0.5, velocity=86),
            dict(channel=0, pitch=71, start=4.5, duration=0.5, velocity=84),
            dict(channel=0, pitch=75, start=5.0, duration=1.0, velocity=89),
            dict(channel=0, pitch=73, start=6.0, duration=0.5, velocity=85),
            dict(channel=0, pitch=71, start=6.5, duration=0.5, velocity=84),
            dict(channel=0, pitch=68, start=7.0, duration=1.0, velocity=88),
        ]
        st = base_style(
            key='Ab Minor',
            root=68,
            scale=[0, 2, 3, 5, 7, 8, 10],
            meter=[2, 4],
            bpm=136,
            instrumentProfile='demoscene_saw_synth',
            featureMode='synergy',
            richHarmony=True,
            form='bubble_layer_passacaglia',
        )
        piece = compose_full_piece(core_2_4, None, st, index=1)
        self.assertTrue(piece['qc']['pass'], piece['qc']['reasons'])
        self.assertTrue(any(d['kind'] == 'chip_snare' for d in piece['drums']), '2/4 synergy groove must emit chip_snare offbeats')
        insts = {n.get('inst') for n in piece['notes']}
        self.assertIn('bass_hw_saw', insts)
        self.assertIn('bass_bouncy', insts)

    def test_primer_parrot_and_cross_track_clone_rejection(self):
        st = base_style(key='Eb Minor', root=63, scale=[0, 2, 3, 5, 7, 8, 10])
        primer_sync = [
            dict(channel=0, start=0.0, duration=0.5, pitch=63),
            dict(channel=0, start=0.5, duration=1.0, pitch=70),
            dict(channel=0, start=1.5, duration=0.5, pitch=68),
            dict(channel=0, start=2.0, duration=1.0, pitch=66),
            dict(channel=0, start=3.0, duration=0.5, pitch=63),
            dict(channel=0, start=3.5, duration=0.5, pitch=73),
            dict(channel=0, start=4.0, duration=0.75, pitch=63),
            dict(channel=0, start=4.75, duration=0.25, pitch=66),
            dict(channel=0, start=5.0, duration=1.0, pitch=70),
            dict(channel=0, start=6.0, duration=0.5, pitch=71),
            dict(channel=0, start=6.5, duration=1.5, pitch=70),
        ]
        parrot_core = primer_sync + [dict(n, start=n['start'] + 8.0) for n in primer_sync]
        self.assertTrue(is_primer_parrot(parrot_core, primer_sync, st))
        self.assertFalse(is_primer_parrot(sample_core_a(), primer_sync, base_style()))

        # Transposed clone in B Minor (+8 semitones) must register high similarity (>= 0.85)
        transposed_clone = [dict(n, pitch=n['pitch'] + 8) for n in parrot_core]
        fp_eb = hook_similarity_fingerprint(parrot_core, 63)
        fp_bm = hook_similarity_fingerprint(transposed_clone, 71)
        self.assertGreaterEqual(hook_fingerprint_similarity(fp_eb, fp_bm), 0.85)

        # Aimless 9-step scalar run up and down across 4 bars without triadic intervals must be rejected as excessive_scale_noodling
        scale_noodle = [
            dict(channel=0, pitch=p, start=i * 1.0, duration=1.0, velocity=84)
            for i, p in enumerate([64, 66, 68, 69, 71, 73, 75, 76, 75, 73, 71, 69, 68, 66, 64, 71])
        ]
        ev_noodle = evaluate_short_hook(scale_noodle, base_style(key='E Major', root=64, scale=[0, 2, 4, 5, 7, 9, 11]))
        self.assertFalse(ev_noodle['valid'])
        self.assertEqual(ev_noodle['reason'], 'excessive_scale_noodling')

        # R13 hardware-envelope tuning check rejects 70-cent detuned C#5 (73) and accepts sweet-spot B4 (71, ~3.2 cents)
        self.assertGreater(hw_env_cents_error(73, env_div=256), 50.0)
        self.assertLessEqual(hw_env_cents_error(71, env_div=256), 5.0)

        # Opening staging rotates across full_tutti / bass_lead_duo / pickup_2bar / chamber_half_drop instead of always waiting 4 bars
        modes = {choose_opening_staging(base_style(bpm=115, round='110', seedHint=7), index=i) for i in range(10)}
        self.assertIn('full_tutti', modes)
        self.assertIn('bass_lead_duo', modes)
        self.assertGreaterEqual(len(modes), 3)
        tutti_piece = compose_full_piece(sample_core_a(), None, base_style(openingStaging='full_tutti'), index=0)
        self.assertTrue(any(n['channel'] == 2 and n['start'] < 0.01 for n in tutti_piece['notes']), 'full_tutti must start ChC bass on bar 1 beat 1')

        # Gallery select_finalists must exclude 4-minus ("4-" / "4 с минусом") comments even when rating == 4 and decision == 'keep'
        from tools.build_gallery import select_finalists
        fake_manifest = dict(tracks=[
            dict(id='r110-sky-clean-four-1', round='110'),
            dict(id='r110-sky-minus-four-1', round='110'),
            dict(id='r110-sky-ru-minus-1', round='110'),
        ])
        fake_fb = dict(tracks={
            'r110-sky-clean-four-1': dict(rating=4, decision='keep', comment=''),
            'r110-sky-minus-four-1': dict(rating=4, decision='keep', comment='4- '),
            'r110-sky-ru-minus-1': dict(rating=4, decision='', comment='4 с минусом, скучно'),
        })
        picked_ids = [item[3] for item in select_finalists(fake_manifest, fake_fb, max_round=120, data_dir=None)]
        self.assertEqual(picked_ids, ['r110-sky-clean-four-1'])

    def test_i18n_coverage_and_gallery_stereo_zx_artifacts(self):
        catalog = json.loads((ROOT / 'app/i18n.json').read_text(encoding='utf8'))
        for fn in ('ai4ay.html', 'workbench-controls.html', 'track-export.html', 'method.html'):
            txt = (ROOT / 'app' / fn).read_text(encoding='utf8')
            for key in re.findall(r'data-i18n(?:-[a-z-]+)?="([^"]+)"', txt):
                self.assertIn(key, catalog, f'Missing i18n key in {fn}: {key}')
                self.assertIsNone(re.search(r'[\u0400-\u04ff]', catalog[key]), f'Cyrillic leak in {key}: {catalog[key]}')

        tjson = json.loads((ROOT / 'gallery/tracks.json').read_text(encoding='utf8'))
        self.assertGreaterEqual(tjson['count'], 19)
        self.assertEqual(tjson['count'], len(tjson['tracks']))
        tracks = tjson['tracks']
        self.assertEqual(len({tr['seed'] for tr in tracks}), len(tracks), 'All gallery tracks must have unique seeds')

        for tr in tracks:
            self.assertEqual(tr.get('stereo'), 'ACB')
            self.assertLess(tr['ayzBytes'], tr['ymBytes'] // 2)
            for role in ('mp3', 'ym', 'vt2', 'ayz', 'z80Asm', 'midi'):
                self.assertIn(role, tr['files'])
                self.assertTrue((ROOT / 'gallery' / tr['files'][role]).is_file(), tr['files'][role])

        ffprobe = shutil.which('ffprobe')
        if ffprobe:
            for sample_tr in (tracks[0], tracks[-1]):
                mp3_p = ROOT / 'gallery' / sample_tr['files']['mp3']
                probe = json.loads(subprocess.check_output([ffprobe, '-v', 'quiet', '-show_streams', '-of', 'json', str(mp3_p)]))
                st = probe['streams'][0]
                self.assertEqual(st['channels'], 2)
                self.assertEqual(st['sample_rate'], '44100')


if __name__ == '__main__':
    unittest.main()
