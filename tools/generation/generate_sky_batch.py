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
    is_minor_style,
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
        track.append(['note', round(n['start'] * ppq), max(20, round(dur * 0.92 * ppq)), 0, int(n['pitch']), 85])
    return [ppq, track], beats


def make_primer(style):
    if style.get('primerNotes'):
        # For Dizzy DNA, use the first 2 bars as the crisp motivic hook; SkyTNT writes bars 3..4 answer!
        return primer_from_note_list(style['primerNotes'], style, bars=2)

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
    phrases = style.get('phrases') or [[0, 2, 4, 3, 2], [2, 4, 3, 1, 0]]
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


def sample_continuation(model, generate_fn, tokens, prompt_beats, max_events, seed, progress_cb=None):
    sequences = list(tokens)
    with torch.inference_mode():
        for seq in generate_fn(
            np.asarray(tokens, dtype=np.int64),
            batch_size=1,
            max_len=len(tokens) + max_events,
            temp=0.90,
            top_p=0.93,
            top_k=22,
            disable_patch_change=True,
            disable_control_change=True,
            disable_channels=list(range(1, 16)),
            generator=torch.Generator('cuda').manual_seed(seed),
        ):
            sequences.append(seq[0].tolist())
            if progress_cb and (len(sequences) - len(tokens)) % 12 == 0:
                progress_cb(len(sequences) - len(tokens))
    full = model.tokenizer.detokenize(sequences)
    ppq = full[0]
    notes = [
        dict(start=e[1] / ppq - prompt_beats, duration=e[2] / ppq, channel=e[3], pitch=e[4], velocity=e[5])
        for t in full[1:] for e in t if e[0] == 'note' and e[1] / ppq >= prompt_beats - 1e-4
    ]
    return notes, full, len(sequences) - len(tokens)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--max-attempts', type=int, default=14)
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
    selected = [(i, p) for i, p in enumerate(cfg['prompts']) if not args.case or p['theme'] == args.case]
    report(0, len(selected))

    for completed, (index, p) in enumerate(selected):
        is_heritage = (p.get('source') == 'dizzy-heritage') or bool(p.get('lineage'))
        prefix = 'heritage' if is_heritage else 'sky'
        ident = f'r{int(r)}-{prefix}-{p["theme"]}-1'
        if (dest / (ident + '.json')).exists():
            report(completed + 1, len(selected))
            print('Keeping', ident, flush=True)
            continue

        style = copy.deepcopy(p)
        style.update(
            id=f'r{int(r)}-{prefix}-{p["theme"]}',
            source='dizzy-heritage' if is_heritage else 'skytnt',
            pitchSpan=20,
            expressiveSampler=True,
        )
        bar = style['meter'][0] * 4.0 / style['meter'][1]
        primer_file = p.get('primerFile') or cfg.get('primerFile')
        score, prompt_beats = imported_primer(out / primer_file, style) if primer_file else make_primer(style)
        tokens = model.tokenizer.tokenize(score)[:-1]
        generate_fn = sampler(model, style)

        candidates_a = []
        candidates_b = []
        pool_target = min(max(10, args.max_attempts - 2), args.max_attempts)
        started_all = time.time()
        total_events = 0

        for attempt in range(args.max_attempts):
            report(completed, len(selected), item=p['title'], activity='Продолжение MIDI', attempt=attempt + 1, events=0)
            seed = cfg['seedBase'] + (30000 if is_heritage else 10000) + index * 100 + attempt
            trial_path = trials / f'{ident}-{seed}.json'

            if trial_path.exists():
                t_rec = json.loads(trial_path.read_text(encoding='utf8'))
                cont_notes = t_rec['rawContinuation']
                ev_cnt = t_rec.get('generatedEvents', 56)
            else:
                print('Generating short 4-bar hook', ident, 'attempt', attempt + 1, flush=True)
                # Only 48..64 events needed for a concise, focused 4-bar core + 4-bar B candidate!
                max_ev = 52 if is_heritage else 68
                cont_notes, full_score, ev_cnt = sample_continuation(
                    model, generate_fn, tokens, prompt_beats, max_ev, seed,
                    progress_cb=lambda ev: report(completed, len(selected), item=p['title'], activity='Продолжение MIDI', attempt=attempt + 1, events=ev),
                )
                trial_path.with_suffix('.mid').write_bytes(MIDI.score2midi(full_score))
                trial_path.write_text(json.dumps(dict(seed=seed, rawContinuation=cont_notes, generatedEvents=ev_cnt), indent=2), encoding='utf8')

            total_events += ev_cnt
            if is_heritage and style.get('primerNotes'):
                # 2-bar transformed Dizzy DNA hook + 2-bar SkyTNT answer = crisp 4-bar core!
                hook_2b = [dict(n, channel=0) for n in style['primerNotes'] if n['start'] < 2 * bar]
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
            audit.append(dict(id=f'{ident}-{seed}', phraseEval=ev_a))
            print(ident, 'attempt', attempt + 1, 'valid=', ev_a['valid'], 'score=', ev_a.get('score'), ev_a.get('reason', ''), flush=True)
            if ev_a['valid']:
                candidates_a.append((ev_a['score'], seed, core_a, ev_a, trial_path))
                if len(candidates_a) >= 6 and attempt + 1 >= pool_target:
                    break

        if not candidates_a and os.environ.get('MUSIC_PUBLISH_FAILED') != '1':
            missing.append(ident)
            report(completed + 1, len(selected))
            continue

        if candidates_a:
            candidates_a.sort(key=lambda x: x[0], reverse=True)
            best_score, chosen_seed, core_a, best_eval, chosen_trial_path = candidates_a[0]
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
            for b_try in range(4):
                b_seed = chosen_seed + 500 + b_try
                b_cont, _, b_ev = sample_continuation(model, generate_fn, tok_b, 0.0, 48, b_seed)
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
