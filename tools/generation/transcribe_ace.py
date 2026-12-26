"""Extract clean 4-bar monophonic hooks from Solo-ACE audio via pYIN + Basic Pitch consensus, then build a full looped 3-channel AY piece."""
import argparse
import json
import os
from pathlib import Path
import numpy as np
import librosa
import mido
from scipy.ndimage import median_filter
from composer_arrange import (
    clean_section_melody,
    clean_short_phrase,
    compose_full_piece,
    evaluate_melody_phrase,
    evaluate_short_hook,
    phrases_are_distinct,
)
from transcribe_basic_pitch import melodic_path

ROOT = Path(__file__).resolve().parents[2]
LAB = Path(os.environ.get('AI4AY_DATA', os.environ.get('MUSIC_LAB_DIR', str(ROOT / 'data'))))
ROUND = LAB / 'revision-02'
SOURCE = ROUND / 'ace-audio'
DEST = ROUND / 'generated'


def write_midi(path, notes, bpm):
    mid = mido.MidiFile(ticks_per_beat=480)
    track = mido.MidiTrack()
    mid.tracks.append(track)
    track.append(mido.MetaMessage('set_tempo', tempo=mido.bpm2tempo(bpm)))
    events = []
    for n in notes:
        events.extend([(round(n['start'] * 480), True, n), (round((n['start'] + n['duration']) * 480), False, n)])
    previous = 0
    for tick, on, n in sorted(events, key=lambda e: (e[0], e[1])):
        track.append(mido.Message(
            'note_on' if on else 'note_off',
            channel=n.get('channel', 0),
            note=int(n['pitch']),
            velocity=int(n.get('velocity', 80)) if on else 0,
            time=max(0, tick - previous),
        ))
        previous = tick
    mid.save(path)


def fit_tempo(notes, requested):
    starts = np.array([n['start'] for n in notes], dtype=float)
    starts -= starts[0]
    choices = []
    for bpm in np.arange(requested * 0.9, requested * 1.1 + 0.01, 0.25):
        beats = starts * bpm / 60.0
        errors = np.abs(beats * 4 - np.rint(beats * 4)) / 4.0
        cost = float(np.median(errors)) + 0.04 * abs(bpm / requested - 1)
        choices.append((cost, float(bpm), float(np.median(errors))))
    return min(choices)[1:]


def fit_key(notes, style):
    """Infer actual key/mode sung by ACE when it diverges from the prompt's requested key."""
    total = sum(n['duration'] for n in notes) or 1.0

    def outside(root, scale):
        return sum(n['duration'] for n in notes if (n['pitch'] - root) % 12 not in scale) / total

    before = outside(style['root'], style['scale'])
    report = dict(requestedKey=style['key'], requestedOutOfScale=round(before, 4), changed=False)
    if before <= 0.08:
        return style, report
    candidates = []
    for mode, scale in [('Major', [0, 2, 4, 5, 7, 9, 11]), ('Minor', [0, 2, 3, 5, 7, 8, 10]), ('Minor', [0, 2, 3, 5, 7, 8, 11])]:
        for pc in range(12):
            bad = outside(pc, scale)
            tonic = sum(n['duration'] for n in notes if n['pitch'] % 12 == pc) / total
            candidates.append((bad * 5 - tonic * 0.06 + (0 if pc == style['root'] % 12 else 0.002), bad, pc, mode, scale))
    _, bad, pc, mode, scale = min(candidates)
    if before - bad > 0.04:
        base_sc = [0, 2, 4, 5, 7, 9, 11] if mode == 'Major' else [0, 2, 3, 5, 7, 8, 10]
        label = ['C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B'][pc] + ' ' + mode
        style = dict(style, root=60 + pc, scale=base_sc, key=label)
        report.update(changed=True, inferredKey=label, inferredOutOfScale=round(bad, 4))
    return style, report


def extract_dual_consensus_streams(wav_path, bp_notes=None, fallback_lead=None, pitch_range=(58, 82)):
    """
    Build two complementary monophonic note streams from ACE audio:
    1) pyin_mono: probabilistic YIN fundamental contour (voiced_flag + RMS gate + 5-frame median filter + onset re-articulation)
    2) bp_consensus: Basic Pitch events with harmonic overtones (>= pyin_f0 + 7st) vetoed + smooth Viterbi contour + micro-gap merge
    """
    y, sr = librosa.load(wav_path, sr=22050, mono=True)
    hop = 256
    dt = hop / sr
    low_m = max(48, pitch_range[0] - 5)
    high_m = min(88, pitch_range[1] + 7)
    rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=hop)[0]
    rms_floor = max(1e-4, float(np.percentile(rms, 15)) * 1.15)

    f0, voiced_flag, voiced_prob = librosa.pyin(
        y,
        fmin=float(librosa.midi_to_hz(low_m)),
        fmax=float(librosa.midi_to_hz(high_m)),
        sr=sr,
        frame_length=2048,
        hop_length=hop,
    )
    n_frames = min(len(f0), len(rms))
    f0, voiced_flag, voiced_prob, rms = f0[:n_frames], voiced_flag[:n_frames], voiced_prob[:n_frames], rms[:n_frames]

    valid = voiced_flag & np.isfinite(f0) & (rms >= rms_floor)
    midi_raw = np.full(n_frames, np.nan)
    midi_raw[valid] = np.rint(librosa.hz_to_midi(f0[valid]))

    # Bridge micro-dropouts <= 5 frames (~58ms) when pitch on both sides agrees within 1 semitone
    bridged = midi_raw.copy()
    i = 0
    while i < n_frames:
        if np.isnan(bridged[i]):
            j = i + 1
            while j < n_frames and np.isnan(bridged[j]):
                j += 1
            if i > 0 and j < n_frames and (j - i) <= 5 and abs(bridged[i - 1] - bridged[j]) <= 1:
                bridged[i:j] = bridged[i - 1]
            i = j
        else:
            i += 1

    smoothed = bridged.copy()
    nans = np.isnan(bridged)
    if np.sum(~nans) >= 5:
        filled = bridged.copy()
        filled[nans] = np.interp(np.flatnonzero(nans), np.flatnonzero(~nans), filled[~nans])
        filt = np.rint(median_filter(filled, size=5))
        smoothed[~nans] = filt[~nans]

    # Stream B: Basic Pitch with harmonic overtone spikes (>= pyin + 7st) stripped
    bp_clean = []
    overtones_removed = 0
    for bn in (bp_notes or []):
        f_a = max(0, int(round(bn['start'] / dt)))
        f_b = min(n_frames, max(f_a + 1, int(round((bn['start'] + bn['duration']) / dt))))
        ref = smoothed[f_a:f_b]
        ref_v = ref[~np.isnan(ref)]
        if len(ref_v) >= 2 and bn['pitch'] >= float(np.median(ref_v)) + 7:
            overtones_removed += 1
            continue
        bp_clean.append(dict(bn))

    if bp_clean:
        bp_lead_raw = melodic_path(bp_clean, low=max(55, pitch_range[0] - 4), high=min(86, pitch_range[1] + 5))
    else:
        bp_lead_raw = list(fallback_lead or [])

    bp_merged = []
    for n in bp_lead_raw:
        if bp_merged and bp_merged[-1]['pitch'] == n['pitch'] and (n['start'] - (bp_merged[-1]['start'] + bp_merged[-1]['duration'])) < 0.060:
            bp_merged[-1]['duration'] = (n['start'] + n['duration']) - bp_merged[-1]['start']
        else:
            bp_merged.append(dict(n, channel=0, velocity=84))

    # Stream A: Monophonic pYIN segmented by pitch steps + onset re-articulations
    onset_env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)[:n_frames]
    audio_onsets = set(int(x) for x in librosa.onset.onset_detect(onset_envelope=onset_env, sr=sr, hop_length=hop, delta=0.16, wait=9))
    bp_onsets = set(int(round(bn['start'] / dt)) for bn in bp_merged if bn.get('confidence', 0.5) >= 0.38)
    all_onsets = sorted(audio_onsets | bp_onsets)

    pyin_notes = []
    i = 0
    while i < n_frames:
        if np.isnan(smoothed[i]):
            i += 1
            continue
        cur_p = smoothed[i]
        j = i + 1
        while j < n_frames and not np.isnan(smoothed[j]):
            if smoothed[j] != cur_p:
                look = smoothed[j:min(n_frames, j + 3)]
                if len(look) >= 2 and np.all(look == smoothed[j]):
                    break
            elif (j - i) >= 10 and any(abs(o - j) <= 1 for o in all_onsets):
                env_med = float(np.median(onset_env[max(0, j - 10):min(n_frames, j + 10)])) + 1e-6
                if onset_env[j] >= env_med * 1.65:
                    break
            j += 1
        dur_sec = (j - i) * dt
        if dur_sec >= 0.075:
            sl = smoothed[min(j - 1, i + 1):max(i + 2, j - 1)]
            sv = sl[~np.isnan(sl)]
            pitch = int(round(float(np.median(sv if len(sv) else smoothed[i:j]))))
            start_sec = i * dt
            if pyin_notes and pyin_notes[-1]['pitch'] == pitch and (start_sec - (pyin_notes[-1]['start'] + pyin_notes[-1]['duration'])) < 0.060:
                if not any(abs(o - i) <= 2 for o in audio_onsets):
                    pyin_notes[-1]['duration'] = (start_sec + dur_sec) - pyin_notes[-1]['start']
                    i = j
                    continue
            pyin_notes.append(dict(start=round(start_sec, 4), duration=round(dur_sec, 4), pitch=pitch, channel=0, velocity=84))
        i = j

    stats = dict(
        durationSec=round(len(y) / sr, 3),
        pyinVoicedShare=round(float(np.mean(~np.isnan(smoothed))), 3),
        pyinNotes=len(pyin_notes),
        bpConsensusNotes=len(bp_merged),
        overtonesRemoved=overtones_removed,
    )
    return [('pyin_mono', pyin_notes), ('bp_consensus', bp_merged)], stats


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


def evaluate_ace_take(raw, round_str, compose_index):
    """Extract 4-bar short hooks from one ACE audio take and compose the full mechanical macrostructure."""
    take_ident = f'r{int(round_str)}-{raw["id"]}'
    lead_path = SOURCE / (raw['id'] + '-lead.json')
    tracked = json.loads(lead_path.read_text(encoding='utf8')) if lead_path.exists() else dict(notes=[], seconds=30.0)
    bp_path = SOURCE / (raw['id'] + '-basic-pitch.json')
    bp_notes = json.loads(bp_path.read_text(encoding='utf8'))['notes'] if bp_path.exists() else []
    wav_path = SOURCE / raw['audioFile']
    pitch_range = tuple(raw['prompt'].get('pitchRange', [60, 79]))

    streams, consensus_stats = extract_dual_consensus_streams(
        wav_path, bp_notes=bp_notes, fallback_lead=tracked.get('notes', []), pitch_range=pitch_range
    )

    windows = []
    for stream_name, snotes in streams:
        if len(snotes) < 10:
            continue
        bpm_fitted, grid_error = fit_tempo(snotes, raw['prompt']['bpm'])
        base_style = dict(raw['prompt'], bpm=bpm_fitted)
        bar = base_style['meter'][0] * 4.0 / base_style['meter'][1]
        sec_beats = 4 * bar
        origin = snotes[0]['start']
        dur_sec = consensus_stats['durationSec'] or tracked.get('seconds', 30.0)
        max_offset_beats = max(0.5, (dur_sec - origin) * bpm_fitted / 60.0 - sec_beats + bar)

        for offset in np.arange(0.0, max_offset_beats, bar * 0.5):
            start_sec = origin + float(offset) * 60.0 / bpm_fitted
            win_raw = [
                dict(n, start=(n['start'] - start_sec) * bpm_fitted / 60.0, duration=n['duration'] * bpm_fitted / 60.0)
                for n in snotes
                if start_sec - 0.05 <= n['start'] < start_sec + sec_beats * 60.0 / bpm_fitted
            ]
            if len(win_raw) < 8:
                continue
            inferred_style, key_rep = fit_key(win_raw, base_style)
            core = clean_short_phrase(win_raw, inferred_style, bars=4)
            ev = evaluate_short_hook(core, inferred_style)
            windows.append(dict(
                stream=stream_name,
                bpmFitted=bpm_fitted,
                gridError=grid_error,
                offset=float(offset),
                startSec=float(start_sec),
                rawNotes=win_raw,
                core=core,
                eval=ev,
                style=inferred_style,
                keyReport=key_rep,
                rankKey=(ev['valid'] and grid_error <= 0.125, round(ev['score'] - grid_error * 4.0, 4)),
            ))

    if not windows:
        return dict(
            takeId=take_ident,
            raw=raw,
            passQC=False,
            rankTuple=(False, -999.0),
            audit=dict(id=take_ident, passQC=False, reason='no_valid_4bar_windows', consensus=consensus_stats),
        )

    windows.sort(key=lambda w: w['rankKey'], reverse=True)
    best_a = windows[0]
    actual_style = best_a['style']
    bpm_fitted = best_a['bpmFitted']
    grid_error = best_a['gridError']
    bar = actual_style['meter'][0] * 4.0 / actual_style['meter'][1]
    min_sep_sec = 3.5 * bar * 60.0 / bpm_fitted

    # Pick contrasting non-overlapping 4-bar windows for B and optional C
    core_b = None
    best_b_start = None
    core_c = None
    ordered_rest = sorted(
        windows[1:],
        key=lambda w: (w['stream'] == best_a['stream'], w['rankKey'][0], w['rankKey'][1]),
        reverse=True,
    )
    for w in ordered_rest:
        if abs(w['startSec'] - best_a['startSec']) < min_sep_sec:
            continue
        cand = clean_short_phrase(w['rawNotes'], actual_style, bars=4)
        ev_c = evaluate_short_hook(cand, actual_style)
        if not ev_c['valid']:
            continue
        if core_b is None and phrases_are_distinct(best_a['core'], cand, bar):
            core_b = cand
            best_b_start = w['startSec']
        elif core_b is not None and core_c is None and phrases_are_distinct(best_a['core'], cand, bar) and phrases_are_distinct(core_b, cand, bar):
            if best_b_start is None or abs(w['startSec'] - best_b_start) >= min_sep_sec * 0.75:
                core_c = cand
                break

    piece = compose_full_piece(best_a['core'], core_b, actual_style, index=compose_index, theme_c_raw=core_c)
    qc = piece['qc']
    if grid_error > 0.125:
        qc['reasons'].append('unstable_transcription_grid')
        qc['pass'] = False

    audit_report = dict(
        id=take_ident,
        sourceTake=raw['id'],
        winningStream=best_a['stream'],
        consensus=consensus_stats,
        tracking={k: v for k, v in tracked.items() if k != 'notes'},
        fittedBpm=round(bpm_fitted, 2),
        trackerBpm=piece['style']['exactBpm'],
        medianOnsetGridErrorBeats=round(grid_error, 4),
        sourceWindowStart=round(best_a['startSec'], 3),
        secondaryWindowStart=round(best_b_start, 3) if best_b_start is not None else None,
        qc=qc,
        keyInference=best_a['keyReport'],
    )
    rank_tuple = (bool(qc['pass']), round(qc.get('phraseScore', -99.0) - grid_error * 4.0 - qc.get('leadBassMinor9thShare', 0.0) * 2.0, 4))
    return dict(
        takeId=take_ident,
        raw=raw,
        tracked=tracked,
        bestA=best_a,
        piece=piece,
        qc=qc,
        bpmFitted=bpm_fitted,
        passQC=bool(qc['pass']),
        rankTuple=rank_tuple,
        audit=audit_report,
    )


def write_published_record(candidate, out_ident, round_str):
    raw = candidate['raw']
    piece = candidate['piece']
    qc = candidate['qc']
    best_a = candidate['bestA']
    audit_report = dict(candidate['audit'], publishedId=out_ident)

    style_out = piece['style']
    style_out.update(
        id=f'r{int(round_str)}-{raw["prompt"]["id"]}',
        title=raw['prompt']['title'] + ('' if '· ACE' in raw['prompt']['title'] else ' · ACE'),
        source='ace-step',
        brief=raw['prompt'].get('brief', ''),
        tags=['ACE Solo → AY', style_out['key'], f'{piece["totalBars"]} тактов', piece.get('macrostructure', 'петля')],
    )
    result = dict(
        id=out_ident,
        style=style_out,
        round=round_str,
        variant='A',
        variantLabel='ACE → AY',
        seed=raw['seed'],
        temperature=0,
        model=raw['model'],
        modelRevision=raw['modelRevision'],
        codeRevision=raw['codeRevision'],
        sampler=f'ACE DiT turbo 8 steps (solo monophonic); {best_a["stream"]} 4-bar hook filter; 50Hz mechanical reference macrostructure',
        promptTicks=0,
        ppq=480,
        generatedEvents=len(best_a['rawNotes']),
        durationBeats=piece['totalBeats'],
        loopBeat=piece['loopBeat'],
        frameRate=piece.get('frameRate', 50.0),
        cues=piece.get('cues'),
        blockProfiles=piece.get('blockProfiles'),
        seamlessLoop=True,
        trackerEngine='ai4ay-tracker-v4',
        formSummary=piece['formSummary'],
        preferredRenderer='ayumi',
        originalDuration=candidate['audit']['consensus']['durationSec'],
        promptCaption=raw['prompt']['caption'],
        adaptationStatus='checked-draft' if qc['pass'] else 'flagged-draft',
        arrangementKind='full',
        musicalBrief=raw['prompt'].get('brief', ''),
        notes=[serialize_note(n, 480) for n in piece['notes']],
        drums=[dict(t=round(d['start'] * 480), kind=d['kind'], channel=d['channel']) for d in piece['drums']],
        reviewQC=qc,
        cadenceEdits=0,
        transcription=audit_report,
        originalAudio=out_ident + '-original.wav',
    )
    (DEST / (out_ident + '.json')).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf8')
    (DEST / result['originalAudio']).write_bytes((SOURCE / raw['audioFile']).read_bytes())
    write_midi(DEST / (out_ident + '-raw.mid'), best_a['rawNotes'], candidate['bpmFitted'])


def main():
    from progress import report as report_progress
    global ROUND, SOURCE, DEST
    parser = argparse.ArgumentParser()
    parser.add_argument('--round', default='02', type=str)
    parser.add_argument('--best-per-prompt', action='store_true', help='Select the single highest-scoring take per prompt ID')
    args = parser.parse_args()
    ROUND = LAB / ('revision-' + args.round)
    SOURCE = ROUND / 'ace-audio'
    DEST = ROUND / 'generated'
    DEST.mkdir(exist_ok=True)
    results = []

    files = [f for f in sorted(SOURCE.glob('ace-*.json')) if 'prompt' in json.loads(f.read_text(encoding='utf8'))]
    report_progress(0, len(files))

    grouped = {}
    prompt_order = []
    for index, file in enumerate(files):
        report_progress(index, len(files), item=file.stem)
        raw = json.loads(file.read_text(encoding='utf8'))
        pid = raw['prompt']['id']
        if pid not in grouped:
            grouped[pid] = []
            prompt_order.append(pid)
        p_idx = prompt_order.index(pid)
        print('Transcribing 4-bar short hook & composing AY macrostructure for', raw['id'], flush=True)
        cand = evaluate_ace_take(raw, args.round, compose_index=p_idx if args.best_per_prompt else index)
        results.append(cand['audit'])
        if 'piece' in cand:
            print(
                cand['takeId'],
                'stream=', cand['bestA']['stream'],
                'bars=', cand['piece']['totalBars'],
                'hookScore=', cand['qc'].get('phraseScore'),
                'QC=', cand['passQC'],
                cand['qc']['reasons'],
                flush=True,
            )
        else:
            print(cand['takeId'], 'FAILED:', cand['audit'].get('reason'), flush=True)
        grouped[pid].append(cand)

    if args.best_per_prompt:
        for pid in prompt_order:
            cands = sorted(grouped[pid], key=lambda c: c['rankTuple'], reverse=True)
            winner = cands[0]
            out_ident = f'r{int(args.round)}-{pid}-1'
            if not winner['passQC'] and os.environ.get('MUSIC_PUBLISH_FAILED') != '1' and int(args.round) < 4:
                continue
            if not winner['passQC'] and os.environ.get('MUSIC_PUBLISH_FAILED') != '1':
                print('WARNING: no QC-passing take for', pid, flush=True)
                continue
            print('Selected best take for', pid, '->', winner['takeId'], 'rank=', winner['rankTuple'], 'as', out_ident, flush=True)
            write_published_record(winner, out_ident, args.round)
    else:
        for pid in prompt_order:
            for cand in grouped[pid]:
                if 'piece' not in cand:
                    continue
                if not cand['passQC'] and os.environ.get('MUSIC_PUBLISH_FAILED') != '1' and int(args.round) < 4:
                    continue
                if not cand['passQC'] and os.environ.get('MUSIC_PUBLISH_FAILED') == '0':
                    continue
                write_published_record(cand, cand['takeId'], args.round)

    (ROUND / 'transcription-audit.json').write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf8')
    report_progress(len(files), len(files))


if __name__ == '__main__':
    main()
