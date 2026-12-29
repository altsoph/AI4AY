"""Fast short-core SkyTNT & Dizzy-DNA hook selector feeding mechanical reference macrostructures."""
import argparse
import copy
import hashlib
import json
import math
import os
import time
from pathlib import Path
from progress import report
import numpy as np
import torch
from generate import LAB, RUNTIME, MIDIModel, MIDIModelConfig, MIDI
from regenerate_filtered import sampler
from composer_arrange import (
    clean_short_phrase,
    compose_full_piece,
    evaluate_short_hook,
    hook_fingerprint_similarity,
    hook_similarity_fingerprint,
    is_minor_style,
    is_primer_parrot,
    phrases_are_distinct,
    snap_to_scale,
)


def primer_from_note_list(notes, style, bars=2):
    bar = style['meter'][0] * 4.0 / style['meter'][1]
    beats = bars * bar
    ppq = 480
    track = [
        ['set_tempo', 0, int(60e6 / style['bpm'])],
        ['time_signature', 0, style['meter'][0], int(math.log2(style['meter'][1])), 24, 8],
        ['patch_change', 0, 0, 74],
    ]
    for n in sorted(notes, key=lambda x: x['start']):
        if n['start'] >= beats:
            continue
        dur = min(n['duration'], beats - n['start'])
        track.append(['note', round(n['start'] * ppq), max(20, round(dur * ppq)), 0, int(n['pitch']), 85])
    return [ppq, track], beats


SEED_ARCHETYPES_4_4 = [
    'fanfare_leap',
    'lyrical_cantilena',
    'baroque_motor_16th',
    'descending_sequence',
    'syncopated_riff',
    'pendulum_pedal_hook',
    'dorian_folk_turn',
    'anacrusis_hornpipe',
]


def choose_seed_archetype(style, index=0):
    meter = style.get('meter', [4, 4])
    raw = (style.get('seedArchetype') or 'auto_diverse').strip()
    if meter == [6, 8]:
        return raw if raw in ('compound_jig_6_8', 'pastoral_siciliana_6_8') else ('pastoral_siciliana_6_8' if index % 2 == 1 else 'compound_jig_6_8')
    if meter == [3, 4]:
        return raw if raw in ('courtly_waltz_3_4', 'lyrical_cantilena', 'descending_sequence') else ('courtly_waltz_3_4', 'lyrical_cantilena', 'descending_sequence')[index % 3]
    if meter == [2, 4]:
        return raw if raw in ('baroque_motor_16th', 'descending_sequence', 'syncopated_riff') else ('baroque_motor_16th' if index % 2 == 0 else 'descending_sequence')
    if raw in SEED_ARCHETYPES_4_4:
        return raw
    rnd_num = int(str(style.get('round') or 0)) if str(style.get('round') or '').isdigit() else 0
    seed_hint = int(style.get('seedHint') or 0)
    return SEED_ARCHETYPES_4_4[(rnd_num + seed_hint + index) % len(SEED_ARCHETYPES_4_4)]


def degree_to_pitch(style, deg):
    scale = style['scale']
    octv, idx = divmod(int(deg), len(scale))
    p = style['root'] + scale[idx] + 12 * octv
    while p < 57:
        p += 12
    while p > 82:
        p -= 12
    return p


def mutate_heritage_notes(primer_notes, style, mode='none'):
    bar = style['meter'][0] * 4.0 / style['meter'][1]
    if not primer_notes or mode in ('', 'none', None):
        return [dict(n) for n in primer_notes]
    if mode == 'bars_3_4_swap':
        b23 = [dict(n, start=n['start'] - 2 * bar) for n in primer_notes if 2 * bar <= n['start'] < 4 * bar]
        b01 = [dict(n, start=n['start'] + 2 * bar) for n in primer_notes if 0 <= n['start'] < 2 * bar]
        if len(b23) >= 4:
            return sorted(b23 + b01, key=lambda x: x['start'])
    if mode == 'contour_inversion':
        minor = is_minor_style(style)
        pivot = primer_notes[0]['pitch']
        center = style['root'] + (7 if not minor else 7)
        out = []
        for n in primer_notes:
            p = snap_to_scale(center - (n['pitch'] - pivot), style['root'], style['scale'], allow_leading=minor, allow_dorian=minor)
            while p < 60:
                p += 12
            while p > 80:
                p -= 12
            out.append(dict(n, pitch=p))
        return out
    if mode == 'third_lift':
        minor = is_minor_style(style)
        out = []
        for n in primer_notes:
            p = snap_to_scale(n['pitch'] + 3, style['root'], style['scale'], allow_leading=minor, allow_dorian=minor)
            while p > 80:
                p -= 12
            out.append(dict(n, pitch=p))
        return out
    return [dict(n) for n in primer_notes]


def build_archetype_primer_notes(style, archetype):
    bar = style['meter'][0] * 4.0 / style['meter'][1]
    if style['meter'] == [6, 8]:
        if archetype == 'pastoral_siciliana_6_8':
            cells = [
                [(4, 1.5), (2, 1.0), (0, 0.5)],
                [(1, 1.0), (2, 0.5), (4, 1.5)],
            ]
        else:
            cells = [
                [(0, 0.5), (2, 0.5), (4, 0.5), (7, 1.0), (5, 0.5)],
                [(4, 1.0), (2, 0.5), (3, 0.5), (1, 0.5), (2, 0.5)],
            ]
    elif style['meter'] == [3, 4]:
        if archetype == 'descending_sequence':
            cells = [
                [(7, 1.0), (6, 0.5), (5, 0.5), (4, 1.0)],
                [(5, 1.0), (4, 0.5), (2, 0.5), (1, 1.0)],
            ]
        elif archetype == 'lyrical_cantilena':
            cells = [
                [(0, 1.5), (2, 0.5), (4, 1.0)],
                [(3, 2.0), (2, 0.5), (1, 0.5)],
            ]
        else:
            cells = [
                [(4, 1.5), (5, 0.5), (7, 1.0)],
                [(6, 1.0), (4, 0.5), (2, 0.5), (4, 1.0)],
            ]
    elif style['meter'] == [2, 4]:
        if archetype == 'baroque_motor_16th':
            cells = [
                [(0, 0.5), (2, 0.25), (4, 0.25), (7, 0.5), (6, 0.5)],
                [(5, 0.25), (4, 0.25), (2, 0.5), (1, 0.5), (2, 0.5)],
            ]
        elif archetype == 'descending_sequence':
            cells = [
                [(7, 0.5), (6, 0.5), (4, 0.5), (2, 0.5)],
                [(3, 0.5), (2, 0.5), (1, 1.0)],
            ]
        else:
            cells = [
                [(0, 0.5), (2, 0.5), (4, 1.0)],
                [(5, 0.5), (4, 0.5), (2, 0.5), (1, 0.5)],
            ]
    elif archetype == 'fanfare_leap':
        cells = [
            [(0, 1.0), (4, 1.0), (7, 1.5), (6, 0.5)],
            [(5, 0.5), (4, 0.5), (2, 1.0), (4, 2.0)],
        ]
    elif archetype == 'lyrical_cantilena':
        cells = [
            [(2, 1.5), (4, 0.5), (5, 2.0)],
            [(4, 1.0), (2, 1.0), (1, 2.0)],
        ]
    elif archetype == 'baroque_motor_16th':
        cells = [
            [(0, 0.5), (2, 0.25), (4, 0.25), (7, 0.5), (6, 0.5), (7, 0.25), (5, 0.25), (4, 0.5), (2, 1.0)],
            [(3, 0.5), (5, 0.25), (7, 0.25), (6, 0.5), (4, 0.5), (2, 1.0), (1, 1.0)],
        ]
    elif archetype == 'descending_sequence':
        cells = [
            [(7, 1.0), (6, 0.5), (5, 0.5), (4, 1.0), (5, 0.5), (3, 0.5)],
            [(4, 1.0), (3, 0.5), (2, 0.5), (1, 1.0), (2, 1.0)],
        ]
    elif archetype == 'syncopated_riff':
        cells = [
            [(0, 0.5), (4, 1.0), (3, 0.5), (2, 1.0), (0, 0.5), (-1, 0.5)],
            [(0, 0.75), (2, 0.25), (4, 1.0), (5, 0.5), (4, 1.5)],
        ]
    elif archetype == 'pendulum_pedal_hook':
        cells = [
            [(0, 0.5), (4, 0.5), (2, 0.5), (4, 0.5), (3, 0.5), (4, 0.5), (2, 1.0)],
            [(1, 0.5), (4, 0.5), (3, 0.5), (4, 0.5), (5, 1.0), (4, 1.0)],
        ]
    elif archetype == 'dorian_folk_turn':
        cells = [
            [(4, 0.5), (5, 0.5), (4, 0.5), (2, 0.5), (0, 1.0), (2, 1.0)],
            [(3, 0.5), (4, 0.5), (6, 1.0), (4, 1.5), (2, 0.5)],
        ]
    else:  # anacrusis_hornpipe
        cells = [
            [(-3, 0.5), (0, 0.75), (1, 0.25), (2, 1.0), (4, 0.5), (2, 1.0)],
            [(3, 0.5), (2, 0.5), (1, 0.75), (2, 0.25), (4, 1.0), (1, 1.0)],
        ]

    notes = []
    for b_idx, bar_cells in enumerate(cells):
        t = b_idx * bar
        for deg, dur in bar_cells:
            if t >= (b_idx + 1) * bar - 1e-6:
                break
            d = min(dur, (b_idx + 1) * bar - t)
            notes.append(dict(start=round(t, 4), duration=round(d, 4), pitch=degree_to_pitch(style, deg)))
            t += d
    return notes


def make_primer(style, index=0):
    if style.get('primerNotes'):
        mutated = mutate_heritage_notes(style['primerNotes'], style, mode=style.get('seedMutation', 'none'))
        return primer_from_note_list(mutated, style, bars=2)

    if style.get('phrases') and style.get('seedArchetype') == 'from_template':
        bar = style['meter'][0] * 4.0 / style['meter'][1]
        ppq = 480
        rhythms_by_meter = {
            4: [[0.5, 0.5, 1.0, 0.5, 0.5, 1.0], [0.5, 0.5, 0.5, 1.0, 0.5, 1.0]],
            3: [[1.0, 0.5, 0.5, 1.0], [0.5, 0.5, 1.0, 1.0]],
            6: [[1.0, 0.5, 0.5, 0.5, 0.5], [1.0, 0.5, 1.5]],
            2: [[0.5, 0.5, 1.0], [0.5, 0.5, 0.5, 0.5]],
        }[style['meter'][0]]
        track = [
            ['set_tempo', 0, int(60e6 / style['bpm'])],
            ['time_signature', 0, style['meter'][0], int(math.log2(style['meter'][1])), 24, 8],
            ['patch_change', 0, 0, 74],
        ]
        phrases = style['phrases']
        for b in range(2):
            phrase = phrases[b % len(phrases)]
            rhythm = rhythms_by_meter[b % len(rhythms_by_meter)]
            t = b * bar
            for k, duration in enumerate(rhythm):
                degree = phrase[k % len(phrase)]
                pitch = style['root'] + style['scale'][degree % 7] + 12 * (degree // 7)
                track.append(['note', round(t * ppq), round(duration * ppq), 0, pitch, 85])
                t += duration
        return [ppq, track], 2 * bar

    archetype = choose_seed_archetype(style, index=index)
    notes = build_archetype_primer_notes(style, archetype)
    return primer_from_note_list(notes, style, bars=2)


def hook_opening_signature(core_notes, style):
    """Compact rhythmic + intervallic fingerprint of the opening 2 bars to maximize cross-batch variety."""
    if not core_notes:
        return (0, (), ())
    lead = sorted(core_notes, key=lambda x: x['start'])[:5]
    start_deg = (lead[0]['pitch'] - style['root']) % 12
    high_oct = 1 if lead[0]['pitch'] >= style['root'] + 10 else 0
    rhy = tuple(round(n['duration'] * 4) for n in lead[:4])
    ivs = tuple(max(-7, min(7, b['pitch'] - a['pitch'])) for a, b in zip(lead[:3], lead[1:4]))
    return (start_deg + 12 * high_oct, rhy, ivs)


def make_b_section_primer(style):
    bar = style['meter'][0] * 4.0 / style['meter'][1]
    minor = is_minor_style(style)
    root = style['root']
    scale = style['scale']
    anchor = root + (3 if minor else 7)
    cells = [(0.0, 1.0, 0), (1.0, 0.5, 2), (1.5, 0.5, 4), (2.0, 1.0, 2)]
    notes = []
    for st, dur, deg in cells:
        if st >= bar:
            continue
        p = snap_to_scale(anchor + deg, root, scale, allow_leading=minor, allow_dorian=minor)
        notes.append(dict(start=st, duration=min(dur, bar - st), pitch=p))
    return primer_from_note_list(notes, style, bars=1)


def imported_primer(path, style):
    original = MIDI.midi2score(path.read_bytes())
    ppq = original[0]
    if not 1 <= ppq < 32768:
        raise ValueError('MIDI must use a musical PPQ timebase')
    lanes = {}
    for ti, track in enumerate(original[1:]):
        for event in track:
            if event[0] == 'note' and event[3] != 9:
                lanes.setdefault((ti, event[3]), []).append(event)
    if not lanes:
        raise ValueError('MIDI contains no pitched notes')
    substantial = [notes for notes in lanes.values() if len(notes) >= 4] or list(lanes.values())
    notes = max(substantial, key=lambda ns: float(np.median([n[4] for n in ns])))
    first = min(n[1] for n in notes)
    beats = 4 * style['meter'][0] * 4 / style['meter'][1]
    end = round(beats * ppq)
    track = [
        ['set_tempo', 0, int(60e6 / style['bpm'])],
        ['time_signature', 0, style['meter'][0], int(math.log2(style['meter'][1])), 24, 8],
        ['patch_change', 0, 0, 74],
    ]
    for note in sorted(notes, key=lambda n: n[1]):
        start = note[1] - first
        if start >= end:
            break
        track.append(['note', start, min(note[2], end - start), 0, note[4], 85])
    if len(track) < 5:
        raise ValueError('Need at least two notes in the first four bars')
    return [ppq, track], beats


def serialize_note(n, ppq=480):
    out = dict(
        t=round(n['start'] * ppq),
        duration=max(1, round(n['duration'] * ppq)),
        channel=int(n['channel']),
        pitch=int(n['pitch']),
        velocity=int(n.get('velocity', 82)),
    )
    for extra in ('inst', 'arp', 'ornament', 'envShape', 'slideFrom', 'slideFrames'):
        if extra in n:
            out[extra] = n[extra]
    return out


def sample_continuation(model, generate_fn, tokens, prompt_beats, max_events, seed, progress_cb=None, temp=0.92, top_k=24):
    return sample_continuation_batch(
        model, generate_fn, tokens, prompt_beats, max_events, [seed],
        progress_cb=progress_cb, temp=temp, top_k=top_k,
    )[0]


def sample_continuation_batch(model, generate_fn, tokens, prompt_beats, max_events, seeds, progress_cb=None, temp=0.92, top_k=24):
    batch_size = len(seeds)
    sequences = [list(tokens) for _ in range(batch_size)]
    gen_steps = 0
    with torch.inference_mode():
        for seq in generate_fn(
            np.asarray(tokens, dtype=np.int64),
            batch_size=batch_size,
            max_len=len(tokens) + max_events,
            temp=temp,
            top_p=0.94,
            top_k=top_k,
            disable_patch_change=True,
            disable_control_change=True,
            disable_channels=list(range(1, 16)),
            generator=torch.Generator('cuda').manual_seed(int(seeds[0])),
        ):
            gen_steps += 1
            for b in range(batch_size):
                sequences[b].append(seq[b].tolist())
            if progress_cb and gen_steps % 12 == 0:
                progress_cb(gen_steps)
    results = []
    for b in range(batch_size):
        full = model.tokenizer.detokenize(sequences[b])
        ppq = full[0]
        notes = [
            dict(start=e[1] / ppq - prompt_beats, duration=e[2] / ppq, channel=e[3], pitch=e[4], velocity=e[5])
            for t in full[1:] for e in t if e[0] == 'note' and e[1] / ppq >= prompt_beats - 1e-4
        ]
        results.append((notes, full, gen_steps))
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--max-attempts', type=int, default=14)
    parser.add_argument('--batch-size', type=int, default=11)
    parser.add_argument('--case')
    args = parser.parse_args()

    cfg = json.loads(args.config.read_text(encoding='utf8'))
    r = cfg['round']
    out = LAB / ('revision-' + r)
    trials = out / 'trials'
    dest = out / 'generated'
    trials.mkdir(parents=True, exist_ok=True)
    dest.mkdir(exist_ok=True)
    snapshot = out / 'review-source.json'
    if not snapshot.exists() and (LAB / 'feedback.json').exists():
        snapshot.write_bytes((LAB / 'feedback.json').read_bytes())

    torch.set_num_threads(4)
    report(activity='Загрузка модели')
    model = MIDIModel.from_pretrained(
        str(RUNTIME / 'model'),
        config=MIDIModelConfig.from_json_file(RUNTIME / 'model/config.json'),
        torch_dtype=torch.float16,
        local_files_only=True,
    ).to('cuda').eval()

    missing = []
    audit = []
    used_hook_sigs = []
    reference_fps = []
    key_roots = {
        'C': 0, 'C#': 1, 'Db': 1, 'D': 2, 'D#': 3, 'Eb': 3, 'E': 4, 'F': 5,
        'F#': 6, 'Gb': 6, 'G': 7, 'G#': 8, 'Ab': 8, 'A': 9, 'A#': 10, 'Bb': 10, 'B': 11,
    }
    gal_html = RUNTIME.parent / 'gallery/index.html'
    if gal_html.exists():
        import re as _re
        m_gal = _re.search(r'<script id="gallery-data" type="application/json">(.*?)</script>', gal_html.read_text(encoding='utf8'), flags=_re.S)
        if m_gal:
            try:
                for gt in json.loads(m_gal.group(1).replace('<\\/', '</')).get('tracks', []):
                    g_bpm = float(gt.get('bpm') or 120.0)
                    g_root = 60 + key_roots.get(str(gt.get('key', 'C Major')).split()[0], 0)
                    g_ch0 = [
                        dict(channel=0, start=n[0] * g_bpm / 60.0, duration=n[1] * g_bpm / 60.0, pitch=int(n[2]))
                        for n in gt.get('notes', []) if len(n) >= 4 and n[3] == 0
                    ]
                    if len(g_ch0) >= 8:
                        reference_fps.append((gt.get('id', 'gallery'), hook_similarity_fingerprint(g_ch0[:24], g_root)))
            except Exception:
                pass

    for prev_gen in sorted(RUNTIME.glob('revision-*/generated/*.json')):
        if prev_gen.parent == dest:
            continue
        try:
            pg = json.loads(prev_gen.read_text(encoding='utf8'))
            p_root = int(pg.get('style', {}).get('root', 60))
            p_ch0 = [
                dict(channel=0, start=n['t'] / 480.0, duration=n['duration'] / 480.0, pitch=int(n['pitch']))
                for n in pg.get('notes', [])
                if n.get('channel') == 0 and 'echo' not in n.get('inst', '') and n.get('t', 0) < 4 * 480 * 4
            ]
            if len(p_ch0) >= 8:
                reference_fps.append((pg.get('id', prev_gen.stem), hook_similarity_fingerprint(p_ch0[:24], p_root)))
        except Exception:
            pass

    selected = [(i, p) for i, p in enumerate(cfg['prompts']) if not args.case or p['theme'] == args.case]
    report(0, len(selected))

    for completed, (index, p) in enumerate(selected):
        is_heritage = (p.get('source') == 'dizzy-heritage') or bool(p.get('lineage'))
        prefix = 'heritage' if is_heritage else 'sky'
        ident = f'r{int(r)}-{prefix}-{p["theme"]}-1'
        if (dest / (ident + '.json')).exists():
            try:
                kept_obj = json.loads((dest / (ident + '.json')).read_text(encoding='utf8'))
                kept_lead = [
                    dict(channel=0, start=n['t'] / 480.0, duration=n['duration'] / 480.0, pitch=n['pitch'])
                    for n in kept_obj.get('notes', [])
                    if n.get('channel') == 0 and 'echo' not in n.get('inst', '') and n.get('t', 0) < 4 * 480 * 4
                ]
                if kept_lead:
                    used_hook_sigs.append(hook_opening_signature(kept_lead, p))
                    reference_fps.append((ident, hook_similarity_fingerprint(kept_lead[:24], p['root'])))
            except Exception:
                pass
            report(completed + 1, len(selected))
            print('Keeping', ident, flush=True)
            continue

        style = copy.deepcopy(p)
        style.update(
            id=f'r{int(r)}-{prefix}-{p["theme"]}',
            round=r,
            seedHint=int(cfg.get('seedBase', 0)) % 97,
            source='dizzy-heritage' if is_heritage else 'skytnt',
            pitchSpan=20,
            expressiveSampler=True,
        )
        chosen_arch = choose_seed_archetype(style, index=index)
        style['seedArchetype'] = chosen_arch
        bar = style['meter'][0] * 4.0 / style['meter'][1]
        primer_file = p.get('primerFile') or cfg.get('primerFile')
        score, prompt_beats = imported_primer(out / primer_file, style) if primer_file else make_primer(style, index=index)
        primer_ppq = float(score[0])
        primer_check_notes = [
            dict(channel=0, start=ev[1] / primer_ppq, duration=ev[2] / primer_ppq, pitch=int(ev[4]))
            for trk in score[1:] for ev in trk if ev[0] == 'note'
        ]
        tokens = model.tokenizer.tokenize(score)[:-1]
        generate_fn = sampler(model, style)

        candidates_a = []
        candidates_b = []
        pool_target = min(33, max(10, args.max_attempts - 2))
        started_all = time.time()
        total_events = 0
        chunk_size = max(1, int(args.batch_size))
        max_ev = 56 if is_heritage else (80 if chosen_arch == 'baroque_motor_16th' else 68)

        for chunk_start in range(0, args.max_attempts, chunk_size):
            chunk_attempts = list(range(chunk_start, min(args.max_attempts, chunk_start + chunk_size)))
            loaded_records = {}
            missing_attempts = []
            for attempt in chunk_attempts:
                seed = cfg['seedBase'] + (30000 if is_heritage else 10000) + index * 100 + attempt
                trial_path = trials / f'{ident}-{seed}.json'
                if trial_path.exists():
                    try:
                        t_rec = json.loads(trial_path.read_text(encoding='utf8'))
                        loaded_records[attempt] = (seed, trial_path, t_rec['rawContinuation'], t_rec.get('generatedEvents', 56))
                        continue
                    except Exception:
                        trial_path.unlink(missing_ok=True)
                missing_attempts.append((attempt, seed, trial_path))

            if missing_attempts:
                first_att = missing_attempts[0][0]
                cur_temp = round(0.89 + 0.025 * ((chunk_start // chunk_size) % 3), 3)
                cur_topk = 24 + ((chunk_start // chunk_size) % 3) * 2
                report(completed, len(selected), item=p['title'], activity='Продолжение MIDI', attempt=first_att + 1, events=0)
                print(
                    f'Generating short 4-bar hook batch {ident} attempts {first_att + 1}..{missing_attempts[-1][0] + 1} (batch={len(missing_attempts)})',
                    flush=True,
                )
                batch_results = sample_continuation_batch(
                    model,
                    generate_fn,
                    tokens,
                    prompt_beats,
                    max_ev,
                    [sd for _, sd, _ in missing_attempts],
                    progress_cb=lambda ev, fa=first_att: report(
                        completed, len(selected), item=p['title'], activity='Продолжение MIDI', attempt=fa + 1, events=ev
                    ),
                    temp=cur_temp,
                    top_k=cur_topk,
                )
                for (attempt, seed, trial_path), (cont_notes, full_score, ev_cnt) in zip(missing_attempts, batch_results):
                    trial_path.with_suffix('.mid').write_bytes(MIDI.score2midi(full_score))
                    trial_path.write_text(
                        json.dumps(dict(seed=seed, rawContinuation=cont_notes, generatedEvents=ev_cnt), indent=2),
                        encoding='utf8',
                    )
                    loaded_records[attempt] = (seed, trial_path, cont_notes, ev_cnt)

            stop_early = False
            for attempt in chunk_attempts:
                seed, trial_path, cont_notes, ev_cnt = loaded_records[attempt]
                total_events += ev_cnt
                if is_heritage and style.get('primerNotes'):
                    mutated_p = mutate_heritage_notes(style['primerNotes'], style, mode=style.get('seedMutation', 'none'))
                    hook_2b = [dict(n, channel=0) for n in mutated_p if n['start'] < 2 * bar]
                    ans_2b = [dict(n, start=n['start'] + 2 * bar, channel=0) for n in cont_notes if 0 <= n['start'] < 2 * bar]
                    core_a = clean_short_phrase(hook_2b + ans_2b, style, bars=4)
                    rem_b = [dict(n, start=n['start'] - 2 * bar, channel=0) for n in cont_notes if 2 * bar <= n['start'] < 6 * bar]
                    if len(rem_b) >= 8:
                        cb = clean_short_phrase(rem_b, style, bars=4)
                        ev_b = evaluate_short_hook(cb, style)
                        if ev_b['valid']:
                            candidates_b.append((ev_b['score'], seed, cb))
                else:
                    core_a = clean_short_phrase(cont_notes, style, bars=4)
                    rem_b = [dict(n, start=n['start'] - 4 * bar, channel=0) for n in cont_notes if 4 * bar <= n['start'] < 8 * bar]
                    if len(rem_b) >= 8:
                        cb = clean_short_phrase(rem_b, style, bars=4)
                        ev_b = evaluate_short_hook(cb, style)
                        if ev_b['valid']:
                            candidates_b.append((ev_b['score'], seed, cb))

                ev_a = evaluate_short_hook(core_a, style)
                if ev_a['valid'] and not is_heritage and is_primer_parrot(core_a, primer_check_notes, style):
                    ev_a = dict(valid=False, score=-36.0, reason='primer_parrot')
                if ev_a['valid'] and reference_fps:
                    cand_fp = hook_similarity_fingerprint(core_a, style['root'])
                    max_sim = max(
                        (hook_fingerprint_similarity(cand_fp, ref_fp) for ref_id, ref_fp in reference_fps if ref_id != ident),
                        default=0.0,
                    )
                    if max_sim >= 0.50:
                        ev_a = dict(valid=False, score=-35.5, reason=f'too_similar_to_existing({max_sim:.2f})')
                audit.append(dict(id=f'{ident}-{seed}', phraseEval=ev_a))
                print(ident, 'attempt', attempt + 1, 'valid=', ev_a['valid'], 'score=', ev_a.get('score'), ev_a.get('reason', ''), flush=True)
                if ev_a['valid']:
                    candidates_a.append((ev_a['score'], seed, core_a, ev_a, trial_path))
                    if len(candidates_a) >= 8 and attempt + 1 >= pool_target:
                        stop_early = True
                        break
            if stop_early:
                break

        if not candidates_a and os.environ.get('MUSIC_PUBLISH_FAILED') != '1':
            missing.append(ident)
            report(completed + 1, len(selected))
            continue

        if candidates_a:
            def diversity_adjusted_score(entry):
                sc, sd, ca, eva, _ = entry
                sig = hook_opening_signature(ca, style)
                cand_fp = hook_similarity_fingerprint(ca, style['root'])
                pen = 0.0
                for prev_sig in used_hook_sigs:
                    if sig[1] == prev_sig[1]:
                        pen += 2.2  # Same opening rhythm cell
                    if sig[0] == prev_sig[0] and sig[2][:2] == prev_sig[2][:2]:
                        pen += 2.8  # Same start degree + opening interval gesture
                if reference_fps:
                    max_sim = max(
                        (hook_fingerprint_similarity(cand_fp, ref_fp) for ref_id, ref_fp in reference_fps if ref_id != ident),
                        default=0.0,
                    )
                    if max_sim > 0.36:
                        pen += (max_sim - 0.36) * 20.0
                return sc - pen

            candidates_a.sort(key=diversity_adjusted_score, reverse=True)
            best_score, chosen_seed, core_a, best_eval, chosen_trial_path = candidates_a[0]
            used_hook_sigs.append(hook_opening_signature(core_a, style))
            reference_fps.append((ident, hook_similarity_fingerprint(core_a, style['root'])))
        else:
            chosen_seed = cfg['seedBase'] + index * 100
            core_a = clean_short_phrase([dict(n, channel=0) for n in (style.get('primerNotes') or [])], style, bars=4)
            chosen_trial_path = trials / f'{ident}-{chosen_seed}.json'

        # Pick short contrasting 4-bar chorus core B
        pool_b = candidates_b + [(sc, sd, ca) for sc, sd, ca, _, _ in candidates_a[1:]]
        pool_b.sort(key=lambda x: x[0], reverse=True)
        core_b = None
        for sc, sd, cand in pool_b:
            if phrases_are_distinct(core_a, cand, bar):
                core_b = cand
                break

        if core_b is None:
            score_b, _ = make_b_section_primer(style)
            tok_b = model.tokenizer.tokenize(score_b)[:-1]
            b_seeds = [chosen_seed + 500 + b_try for b_try in range(4)]
            for b_cont, _, b_ev in sample_continuation_batch(model, generate_fn, tok_b, 0.0, 48, b_seeds):
                total_events += b_ev
                cb = clean_short_phrase(b_cont, style, bars=4)
                ev_b = evaluate_short_hook(cb, style)
                if ev_b['valid'] and phrases_are_distinct(core_a, cb, bar):
                    core_b = cb
                    break

        core_c = None
        for sc, sd, cand in pool_b:
            if phrases_are_distinct(core_a, cand, bar) and (core_b is None or phrases_are_distinct(core_b, cand, bar)):
                core_c = cand
                break

        piece = compose_full_piece(core_a, core_b, style, index=index, theme_c_raw=core_c)
        style_out = piece['style']
        qc = piece['qc']
        gen_seconds = time.time() - started_all

        label_tag = 'Наследие Dizzy' if is_heritage else 'SkyTNT v4'
        style_out.update(
            title=p['title'] + (' · Dizzy DNA' if is_heritage else ' · SkyTNT'),
            tags=[label_tag, p['key'], f'{piece["totalBars"]} тактов', piece.get('macrostructure', 'rondo')],
            brief=p['brief'],
        )
        if primer_file:
            style_out.update(
                seedFile=p.get('primerName') or cfg.get('primerName', 'uploaded.mid'),
                seedSha256=hashlib.sha256((out / primer_file).read_bytes()).hexdigest(),
            )

        result = dict(
            id=ident,
            style=style_out,
            round=r,
            variant='A',
            variantLabel='Dizzy DNA' if is_heritage else 'SkyTNT',
            seed=chosen_seed,
            temperature=0.90,
            model='skytnt/midi-model-tv2o-medium',
            modelRevision='0f8f265d4330f4e46527ac2313200254c5757f5f',
            codeRevision='f504d5cb58f769ab0f2909c679238f6621034573',
            sampler='fp16; short 4-bar hook selection + mechanical reference macrostructure (transposition, modal shift, Whittaker 3rds duet, timbre rotation)',
            promptTicks=0,
            ppq=480,
            generatedEvents=total_events,
            generationSeconds=gen_seconds,
            durationBeats=piece['totalBeats'],
            loopBeat=piece['loopBeat'],
            frameRate=piece.get('frameRate', 50.0),
            cues=piece.get('cues'),
            blockProfiles=piece.get('blockProfiles'),
            seamlessLoop=True,
            trackerEngine='ai4ay-tracker-v4',
            formSummary=piece['formSummary'],
            notes=[serialize_note(n, 480) for n in piece['notes']],
            drums=[dict(t=round(d['start'] * 480), kind=d['kind'], channel=d['channel']) for d in piece['drums']],
            reviewQC=qc,
            cadenceEdits=0,
            adaptationStatus='checked-draft' if qc['pass'] else 'flagged-draft',
            trialFile=chosen_trial_path.name,
            musicalBrief=p['brief'],
        )
        if p.get('lineage'):
            result['lineage'] = p['lineage']
        if p.get('featureMode'):
            result['featureMode'] = p['featureMode']
        result['instrumentProfile'] = piece.get('instrumentProfile', style_out.get('instrumentProfile', 'classic_reed_flute'))
        result['seedArchetype'] = style_out.get('seedArchetype', chosen_arch)

        (dest / (ident + '.json')).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf8')
        if chosen_trial_path.with_suffix('.mid').exists():
            (dest / (ident + '-raw.mid')).write_bytes(chosen_trial_path.with_suffix('.mid').read_bytes())
        else:
            (dest / (ident + '-raw.mid')).write_bytes(MIDI.score2midi(score))
        (dest / (ident + '-primer.mid')).write_bytes(MIDI.score2midi(score))
        if primer_file:
            (dest / (ident + '-seed.mid')).write_bytes((out / primer_file).read_bytes())
        print('Selected', ident, 'bars=', piece['totalBars'], 'macro=', piece.get('macrostructure'), 'form=', piece['formSummary'], 'QC=', qc['pass'], flush=True)
        report(completed + 1, len(selected))

    (out / 'sky-generation-audit.json').write_text(json.dumps(dict(trials=audit, missing=missing), indent=2), encoding='utf8')
    if missing:
        raise SystemExit('No QC pass: ' + ', '.join(missing))


if __name__ == '__main__':
    main()
