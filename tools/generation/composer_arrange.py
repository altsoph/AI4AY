"""Short-core + mechanical macrostructure AY composer modelled on classic Dizzy (3, 4, 6, 8, Seymour) reference forms."""
import collections
import copy
import math

MAJOR_SCALE = [0, 2, 4, 5, 7, 9, 11]
NATURAL_MINOR = [0, 2, 3, 5, 7, 8, 10]
CONSONANT_INTERVALS = {0, 3, 4, 5, 7, 8, 9}
STRONG_CONSONANCES = {0, 3, 4, 7, 8, 9}


def snap_tracker_bpm(bpm, meter, frame_rate=50.0):
    """Snap BPM to exact hardware interrupt frame multiples (50.00 Hz YM6, 50.0801 Hz ZX 128K PAL, 48.8281 Hz Pentagon)."""
    rate = float(frame_rate or 50.0)
    if meter == [6, 8]:
        clamped = max(102.0 * (rate / 50.0), min(153.0 * (rate / 50.0), float(bpm)))
        candidates = [60.0 * rate / (2 * f8) for f8 in [10, 11, 12, 13, 14]]
    else:
        clamped = max(88.0 * (rate / 50.0), min(153.0 * (rate / 50.0), float(bpm)))
        candidates = [60.0 * rate / fpb for fpb in [20, 22, 24, 25, 26, 28, 30, 32]]
    return round(min(candidates, key=lambda c: abs(c - clamped)), 4)


def is_minor_style(style):
    return (3 in style['scale']) or ('minor' in style.get('key', '').lower())


def scale_for_mode(minor):
    return list(NATURAL_MINOR if minor else MAJOR_SCALE)


def snap_to_scale(pitch, root, scale, allow_leading=False, allow_dorian=False):
    allowed = set(scale)
    if allow_leading:
        allowed.add(11)
    if allow_dorian:
        allowed.add(9)
    if (pitch - root) % 12 in allowed:
        return pitch
    return min(range(pitch - 2, pitch + 3), key=lambda q: (0 if (q - root) % 12 in allowed else 10, abs(q - pitch)))


def diatonic_below(pitch, root, scale, steps_down=2):
    """Find the note `steps_down` scale degrees below `pitch` (e.g. 2 -> sweet diatonic third below, Whittaker style)."""
    ladder = sorted(root + o * 12 + deg for o in range(-3, 4) for deg in scale)
    idx = min(range(len(ladder)), key=lambda i: abs(ladder[i] - pitch))
    target_idx = max(0, idx - steps_down)
    return ladder[target_idx]


def clean_short_phrase(notes, style, bars=4):
    """Clean a short 4-bar melodic seed onto a singing, non-chattering grid."""
    bar = style['meter'][0] * 4.0 / style['meter'][1]
    length = bars * bar
    grid = 0.25
    minor = is_minor_style(style)
    root = style['root']
    scale = style['scale']
    low, high = style.get('pitchRange', [60, 79])
    high = min(high, 80)

    raw = sorted([dict(n) for n in notes if n.get('channel', 0) == 0 and -0.08 <= n['start'] < length], key=lambda n: n['start'])
    if not raw:
        return []

    cleaned = []
    for n in raw:
        s = max(0.0, round(n['start'] / grid) * grid)
        d = max(grid, round(n['duration'] / grid) * grid)
        if s >= length:
            continue
        p = int(n['pitch'])
        while p < low - 2:
            p += 12
        while p > high:
            p -= 12
        if cleaned and abs(cleaned[-1]['start'] - s) < 1e-6:
            continue
        if cleaned:
            gap = s - (cleaned[-1]['start'] + cleaned[-1]['duration'])
            if 0 < gap <= 0.25 and cleaned[-1]['duration'] <= 0.75:
                cleaned[-1]['duration'] = s - cleaned[-1]['start']
            else:
                cleaned[-1]['duration'] = min(cleaned[-1]['duration'], s - cleaned[-1]['start'])
            if cleaned[-1]['duration'] < grid - 1e-6:
                cleaned.pop()
        cleaned.append(dict(channel=0, pitch=p, start=s, duration=min(d, length - s), velocity=n.get('velocity', 86)))

    for i, n in enumerate(cleaned):
        nxt = cleaned[i + 1]['pitch'] if i + 1 < len(cleaned) else root
        resolves = ((nxt - root) % 12 == 0)
        n['pitch'] = snap_to_scale(n['pitch'], root, scale, allow_leading=minor and resolves, allow_dorian=minor and not resolves)

    return cleaned


def build_rhymed_period(core_4bars_raw, style, role='A'):
    """
    Build an unmistakable, catchy 8-bar period [A (4 bars) + A' (4 bars)] = [hook(2b) + open_end(2b)] + [hook(2b) + closed_end(2b)]
    from a short 4-bar core! This guarantees immediate internal motif repetition at bar 4 (~7s), eliminating random wandering.
    """
    bar = style['meter'][0] * 4.0 / style['meter'][1]
    minor = is_minor_style(style)
    root = style['root']
    scale = style['scale']
    low, high = style.get('pitchRange', [60, 79])
    high = min(high, 81)
    archetype = style.get('seedArchetype', '')

    core = clean_short_phrase(core_4bars_raw, style, bars=4)
    if not core:
        return []

    # Allow intentional upbeat/offbeat riff openings (<= 0.5 beat rest on bar 0) for syncopated_riff / anacrusis_hornpipe
    max_open_rest = 0.5 if archetype in ('syncopated_riff', 'anacrusis_hornpipe') else 0.25
    if core[0]['start'] > max_open_rest:
        core[0]['start'] = 0.0
    triad_pcs = [0, 3 if minor else 4, 7] if role == 'A' else [3 if minor else 4, 7, 2, 0]
    if archetype == 'dorian_folk_turn' and role == 'A':
        triad_pcs = [0, 3 if minor else 4, 7, 2]
    if (core[0]['pitch'] - root) % 12 not in triad_pcs:
        core[0]['pitch'] = min(
            [root + o * 12 + pc for o in range(-1, 3) for pc in triad_pcs],
            key=lambda q: abs(q - core[0]['pitch']) + (0 if low <= q <= high else 6),
        )

    hook_2b = [copy.deepcopy(n) for n in core if n['start'] < 2 * bar]
    ans_2b = [copy.deepcopy(n) for n in core if 2 * bar <= n['start'] < 4 * bar]
    # Clip hook tail cleanly at 2*bar
    for n in hook_2b:
        n['duration'] = min(n['duration'], 2 * bar - n['start'])
    if len(ans_2b) < 2:
        # Mirror hook shifted by +2 scale steps if model stopped early
        ans_2b = [dict(n, start=n['start'] + 2 * bar, pitch=snap_to_scale(min(high, n['pitch'] + 2), root, scale)) for n in hook_2b]

    # 1. Shape open half-cadence at end of bar 3 (lands on 5th or 2nd scale degree, breathing for >= 1.0 beat)
    open_end = copy.deepcopy(ans_2b)
    hold_cut = 4 * bar - (1.5 if style['meter'] == [6, 8] else min(1.5, bar * 0.5))
    tail_open = [n for n in open_end if n['start'] >= hold_cut]
    if len(tail_open) >= 2:
        first_tail = tail_open[0]
        open_end = [n for n in open_end if n['start'] < hold_cut] + [first_tail]
    if open_end:
        last_o = open_end[-1]
        dom_targets = [7, 2, 11 if minor else 11]
        if (last_o['pitch'] - root) % 12 not in (7, 2):
            last_o['pitch'] = min(
                [root + o * 12 + pc for o in range(-1, 3) for pc in (7, 2)],
                key=lambda q: abs(q - last_o['pitch']) + (0 if low <= q <= high else 6),
            )
        last_o['duration'] = max(last_o['duration'], 4 * bar - last_o['start'])

    # 2. Mechanically repeat the exact 2-bar hook at bars 4..5!
    hook_repeat = [dict(copy.deepcopy(n), start=n['start'] + 4 * bar) for n in hook_2b]

    # 3. Shape closed tonic cadence at bars 6..7 (same rhythmic family as open_end, resolving decisively to tonic!)
    closed_end = [dict(copy.deepcopy(n), start=n['start'] + 4 * bar) for n in ans_2b]
    hold_cut_2 = 8 * bar - (1.5 if style['meter'] == [6, 8] else min(2.0, bar * 0.65))
    tail_closed = [n for n in closed_end if n['start'] >= hold_cut_2]
    if len(tail_closed) >= 2:
        first_c = tail_closed[0]
        closed_end = [n for n in closed_end if n['start'] < hold_cut_2] + [first_c]
    if closed_end:
        # Approach penultimate note via scale degree 2 or leading tone #7, then resolve final note to tonic (root)!
        last_c = closed_end[-1]
        tonic_p = min(
            [root + o * 12 + (0 if role == 'A' else (3 if minor else 7)) for o in range(-1, 3)],
            key=lambda q: abs(q - last_c['pitch']) + (0 if low - 1 <= q <= high else 6),
        )
        last_c['pitch'] = tonic_p
        last_c['duration'] = max(1.0, 8 * bar - last_c['start'])
        if len(closed_end) >= 2:
            pen = closed_end[-2]
            lead_cands = [tonic_p + 2, tonic_p - (1 if minor else 1)]
            pen['pitch'] = snap_to_scale(min(lead_cands, key=lambda q: abs(q - pen['pitch'])), root, scale, allow_leading=True)
            pen['duration'] = min(pen['duration'], last_c['start'] - pen['start'])

    period = sorted(hook_2b + open_end + hook_repeat + closed_end, key=lambda x: x['start'])
    # Ensure strict non-overlap
    final = []
    for n in period:
        if n['duration'] < 0.24:
            continue
        if final and n['start'] < final[-1]['start'] + final[-1]['duration']:
            final[-1]['duration'] = n['start'] - final[-1]['start']
            if final[-1]['duration'] < 0.24:
                final.pop()
        final.append(n)
    return final


def evaluate_short_hook(core_4bars, style):
    """Score a 4-bar core melody for memorability, clear rhythmic profile, and singing contour."""
    bar = style['meter'][0] * 4.0 / style['meter'][1]
    length = 4 * bar
    archetype = style.get('seedArchetype', '')
    lyrical_mode = (bar <= 3.0) or (archetype in ('lyrical_cantilena', 'courtly_waltz_3_4'))
    motor_mode = (archetype == 'baroque_motor_16th')
    leap_mode = archetype in ('fanfare_leap', 'pendulum_pedal_hook', 'descending_sequence')

    min_total = 6 if lyrical_mode else 8
    max_total = int(length * (2.85 if motor_mode else 2.45))
    if not core_4bars or len(core_4bars) < min_total:
        return dict(valid=False, score=-100.0, reason='too_few_notes')
    if len(core_4bars) > max_total:
        return dict(valid=False, score=-60.0, reason='overly_busy_hook')

    lead = sorted(core_4bars, key=lambda n: n['start'])
    hook_notes = [n for n in lead if n['start'] < 2 * bar]
    ans_notes = [n for n in lead if 2 * bar <= n['start'] < 4 * bar]
    min_hook = 3 if lyrical_mode else 4
    if len(hook_notes) < min_hook or len(ans_notes) < 3:
        return dict(valid=False, score=-55.0, reason='incomplete_hook_or_answer')

    end = 0.0
    max_gap = 0.0
    for n in lead:
        max_gap = max(max_gap, n['start'] - end)
        end = max(end, n['start'] + n['duration'])
    max_gap = max(max_gap, length - end)
    if max_gap > max(1.75, bar * 0.65):
        return dict(valid=False, score=-50.0, reason='melody_gap')

    pitches = [n['pitch'] for n in lead]
    span = max(pitches) - min(pitches)
    if not (5 <= span <= 16):
        return dict(valid=False, score=-40.0, reason='bad_pitch_span')

    if len({p % 12 for p in pitches}) < 5:
        return dict(valid=False, score=-33.0, reason='narrow_pitch_vocabulary')

    lead_2b = [n for n in lead if n['start'] < 2 * bar - 1e-4]
    if len(lead_2b) >= 6:
        p2 = [n['pitch'] for n in lead_2b]
        if len({p % 12 for p in p2}) <= 3 and (max(p2) - min(p2)) <= 4:
            return dict(valid=False, score=-33.0, reason='narrow_opening_ostinato')

    # Reject monotonous single-pitch hammering
    same_runs = sum(1 for a, b, c in zip(pitches, pitches[1:], pitches[2:]) if a == b == c)
    if same_runs > 1:
        return dict(valid=False, score=-35.0, reason='repeated_note_stutter')

    # Reject monotonous 2-note alternating trill/saw stutter (A-B-A-B-A or repeated narrow A-B-A-B cells)
    alt5_runs = 0
    for i in range(len(pitches) - 4):
        if (
            pitches[i] != pitches[i + 1]
            and pitches[i] == pitches[i + 2] == pitches[i + 4]
            and pitches[i + 1] == pitches[i + 3]
        ):
            dset = {round(lead[k]['duration'] * 4) for k in range(i, i + 5)}
            if len(dset) <= 2:
                alt5_runs += 1
    alt4_narrow = sum(
        1 for i in range(len(pitches) - 3)
        if 0 < abs(pitches[i] - pitches[i + 1]) <= 2
        and pitches[i] == pitches[i + 2]
        and pitches[i + 1] == pitches[i + 3]
    )
    if alt5_runs >= 1 or alt4_narrow >= 2:
        return dict(valid=False, score=-34.0, reason='alternating_trill_stutter')

    # Reject mechanical narrow scalar stutters inside the same 2-bar half (e.g. [G-A-B, G-A-B] or repeated 5-note scalar arches),
    # while preserving open triad arpeggios (span >= 5) and classic bars 0-1 vs bars 2-3 motivic rhymes.
    for h_idx in (0, 1):
        hp = [n['pitch'] for n in lead if h_idx * 2 * bar - 1e-4 <= n['start'] < (h_idx + 1) * 2 * bar - 1e-4]
        for k in (3, 4):
            for i in range(len(hp) - 2 * k + 1):
                cell = hp[i:i + k]
                if cell == hp[i + k:i + 2 * k] and (max(cell) - min(cell)) <= 4:
                    return dict(valid=False, score=-34.2, reason='repeated_cell_stutter')
        if len(hp) >= 10:
            arch5 = collections.Counter(
                tuple(hp[i:i + 5])
                for i in range(len(hp) - 4)
                if max(hp[i:i + 5]) - min(hp[i:i + 5]) <= 5
            )
            if arch5 and max(arch5.values()) >= 2:
                return dict(valid=False, score=-34.1, reason='repeated_scalar_arch')

    jumps = [abs(b - a) for a, b in zip(pitches, pitches[1:])]
    n_jumps = max(1, len(jumps))
    pure_2nd_share = sum(1 <= j <= 2 for j in jumps) / n_jumps
    triadic_leap_share = sum(3 <= j <= 7 for j in jumps) / n_jumps
    step_share = sum(1 <= j <= 4 for j in jumps) / n_jumps
    large_share = sum(j > 7 for j in jumps) / n_jumps
    max_large_share = 0.28 if leap_mode else 0.20
    if large_share > max_large_share or any(j > 12 for j in jumps):
        return dict(valid=False, score=-35.0, reason='excessive_leaps')

    # Reject aimless scalar exercises (8+ consecutive 1-2 st steps without a 3rd/4th/5th, or lack of triadic intervals)
    cur_2nd_run = 0
    max_2nd_run = 0
    for j in jumps:
        if 1 <= j <= 2:
            cur_2nd_run += 1
            max_2nd_run = max(max_2nd_run, cur_2nd_run)
        else:
            cur_2nd_run = 0
    if max_2nd_run >= 8 or pure_2nd_share > 0.80 or triadic_leap_share < 0.12:
        return dict(valid=False, score=-34.5, reason='excessive_scale_noodling')

    total_n = len(lead)
    root_pc = int(style['root']) % 12
    minor = is_minor_style(style)
    pcs = [(p - root_pc) % 12 for p in pitches]
    pc_counts = collections.Counter(pcs)
    pc_entropy = -sum((c / total_n) * math.log2(c / total_n) for c in pc_counts.values())
    top2_pc_share = sum(v for _, v in pc_counts.most_common(2)) / total_n
    if pc_entropy < 1.96 or top2_pc_share > 0.68:
        return dict(valid=False, score=-33.5, reason='low_pitch_entropy')

    # Reject ceiling-note hammering (a strong melody has a focused apex, not 28%+ notes hitting max_p)
    max_p = max(pitches)
    apex_hits = sum(1 for p in pitches if p == max_p)
    if total_n >= 10 and (apex_hits / total_n) > 0.27:
        return dict(valid=False, score=-33.0, reason='ceiling_hammering')

    # Require tonic-triad harmonic grounding so hooks outline a clear key rather than non-harmonic wandering
    triad_pcs = {0, 3, 7} if minor else {0, 4, 7}
    triad_share = sum(1 for pc in pcs if pc in triad_pcs) / total_n
    strong_notes = [
        n for n in lead
        if abs(n['start'] % bar) < 0.15 or abs((n['start'] % bar) - bar * 0.5) < 0.15
    ]
    strong_triad_share = (
        sum(1 for n in strong_notes if ((n['pitch'] - root_pc) % 12) in triad_pcs) / max(1, len(strong_notes))
    )
    if triad_share < 0.42 or (len(strong_notes) >= 4 and strong_triad_share < 0.35):
        return dict(valid=False, score=-32.5, reason='weak_harmonic_grounding')

    short16th_share = sum(n['duration'] <= 0.26 for n in lead) / total_n
    max_16th = 0.42 if (motor_mode and style['meter'] != [2, 4]) else 0.30
    if short16th_share > max_16th:
        return dict(valid=False, score=-32.0, reason='excessive_16th_chatter')

    dur_counts = collections.Counter(round(n['duration'] * 4) for n in lead)
    entropy = -sum((c / total_n) * math.log2(c / total_n) for c in dur_counts.values())
    dom_dur = max(dur_counts.values()) / total_n
    max_dom = 0.88 if (style['meter'] == [6, 8] or motor_mode) else 0.82
    if dom_dur > max_dom:
        return dict(valid=False, score=-32.0, reason='flat_monotonous_rhythm')

    # Bonus when bar 0 and bar 1 (or bar 2) share a catchy rhythmic motif cell WITH genuine pitch development
    b_rhy = [[round(n['duration'] * 4) for n in lead if b * bar <= n['start'] < (b + 1) * bar] for b in range(4)]
    b_pcs = [[(n['pitch'] - root_pc) % 12 for n in lead if b * bar <= n['start'] < (b + 1) * bar] for b in range(4)]
    if len(set(tuple(r) for r in b_rhy)) == 1 and len(set(pitches)) <= 4:
        return dict(valid=False, score=-30.0, reason='trivial_loop')
    if b_pcs[0] and b_pcs[0] == b_pcs[1] == b_pcs[2]:
        return dict(valid=False, score=-30.0, reason='trivial_loop')

    rhy_rhyme = bool(b_rhy[0] and (b_rhy[0] == b_rhy[2] or b_rhy[0][:2] == b_rhy[1][:2]))
    pitch_develops = (b_pcs[0] != b_pcs[2]) or (b_pcs[1] != b_pcs[3])
    cell_bonus = 1.2 if (rhy_rhyme and pitch_develops) else 0.0
    contour_bonus = 1.6 if (0.40 <= pure_2nd_share <= 0.72 and 0.18 <= triadic_leap_share <= 0.48) else 0.0
    apex_bonus = 1.1 if (1 <= apex_hits <= 2) else (-0.8 if apex_hits >= 4 else 0.2)
    grounding_bonus = 1.0 if strong_triad_share >= 0.55 else 0.0
    cadence_breath = 0.8 if (lead[-1]['duration'] >= 0.74 and pcs[-1] in triad_pcs) else 0.0

    score = (
        9.2
        + min(1.8, entropy * 1.1)
        + min(2.0, max(0.0, pc_entropy - 1.8) * 2.1)
        + (1.4 if 7 <= span <= 13 else 0.4)
        + contour_bonus
        + apex_bonus
        + grounding_bonus
        + cadence_breath
        + cell_bonus
        - 0.45 * max(0, max_2nd_run - 4)
        - large_share * 5.0
        - max_gap * 0.7
    )
    return dict(
        valid=True,
        score=round(score, 3),
        span=span,
        entropy=round(entropy, 3),
        pitchEntropy=round(pc_entropy, 3),
        short16thShare=round(short16th_share, 3),
        sustainedShare=round(sum(n['duration'] >= 0.74 for n in lead) / total_n, 3),
        stepShare=round(step_share, 3),
        triadicLeapShare=round(triadic_leap_share, 3),
        maxScalarRun=max_2nd_run,
        largeLeapShare=round(large_share, 3),
        maxGap=round(max_gap, 2),
    )


# Backward-compatible alias used by transcribe_ace.py
def clean_section_melody(notes, style, bars=8, role='A'):
    bar = style['meter'][0] * 4.0 / style['meter'][1]
    core = [n for n in notes if n.get('start', 0) < 4 * bar]
    return build_rhymed_period(core, style, role=role)


def evaluate_melody_phrase(notes, style, bars=8):
    bar = style['meter'][0] * 4.0 / style['meter'][1]
    core = [n for n in notes if n.get('start', 0) < 4 * bar]
    return evaluate_short_hook(core, style)


def _cosine_counter(c1, c2):
    if not c1 or not c2:
        return 0.0
    dot = sum(c1[k] * c2[k] for k in set(c1) & set(c2))
    n1 = sum(v * v for v in c1.values()) ** 0.5
    n2 = sum(v * v for v in c2.values()) ** 0.5
    return dot / (n1 * n2) if n1 and n2 else 0.0


def hook_similarity_fingerprint(notes, root):
    """Transposition-invariant pitch-class, interval, and duration n-gram fingerprint for anti-parroting and clone checks."""
    ns = sorted([n for n in notes if n.get('channel', 0) == 0], key=lambda x: x['start'])[:32]
    pcs = [(int(n['pitch']) - int(root)) % 12 for n in ns]
    ivs = [int(b['pitch']) - int(a['pitch']) for a, b in zip(ns, ns[1:])]
    durs = [max(1, round(float(n['duration']) * 4)) for n in ns]
    return dict(
        pc3=collections.Counter(tuple(pcs[i:i + 3]) for i in range(max(0, len(pcs) - 2))),
        pc4=collections.Counter(tuple(pcs[i:i + 4]) for i in range(max(0, len(pcs) - 3))),
        iv3=collections.Counter(tuple(ivs[i:i + 3]) for i in range(max(0, len(ivs) - 2))),
        rhy3=collections.Counter(tuple(durs[i:i + 3]) for i in range(max(0, len(durs) - 2))),
        exact=[(round(float(n['start']) * 4), max(1, round(float(n['duration']) * 4)), (int(n['pitch']) - int(root)) % 12) for n in ns],
    )


def hook_fingerprint_similarity(fp_a, fp_b):
    s_pc3 = _cosine_counter(fp_a['pc3'], fp_b['pc3'])
    s_pc4 = _cosine_counter(fp_a['pc4'], fp_b['pc4'])
    s_iv3 = _cosine_counter(fp_a['iv3'], fp_b['iv3'])
    s_rhy = _cosine_counter(fp_a['rhy3'], fp_b['rhy3'])
    return round(0.35 * s_pc3 + 0.25 * s_iv3 + 0.25 * s_rhy + 0.15 * s_pc4, 4)


def is_primer_parrot(core_notes, primer_notes, style):
    """Return True if SkyTNT's opening 2 bars copied the deterministic 2-bar primer seed closely."""
    if not core_notes or not primer_notes:
        return False
    bar = style['meter'][0] * 4.0 / style['meter'][1]
    root = int(style['root'])
    p_2b = [n for n in primer_notes if n['start'] < 2 * bar - 1e-4]
    c_2b = [n for n in core_notes if n['start'] < 2 * bar - 1e-4]
    if len(p_2b) < 4 or len(c_2b) < 4:
        return False
    fp_p = hook_similarity_fingerprint(p_2b, root)
    fp_c = hook_similarity_fingerprint(c_2b, root)
    exact_share = len(set(fp_p['exact']) & set(fp_c['exact'])) / max(1, len(fp_p['exact']))
    pc3_sim = _cosine_counter(fp_p['pc3'], fp_c['pc3'])
    rhy_sim = _cosine_counter(fp_p['rhy3'], fp_c['rhy3'])
    if exact_share >= 0.40:
        return True
    if pc3_sim >= 0.60 and rhy_sim >= 0.85:
        return True
    if rhy_sim >= 0.95 and exact_share >= 0.32:
        return True
    return False


def phrases_are_distinct(mel_a, mel_b, bar_beats):
    if not mel_a or not mel_b:
        return False
    on_a = [next((n['pitch'] % 12 for n in mel_a if b * bar_beats <= n['start'] < (b + 1) * bar_beats), -1) for b in range(4)]
    on_b = [next((n['pitch'] % 12 for n in mel_b if b * bar_beats <= n['start'] < (b + 1) * bar_beats), -1) for b in range(4)]
    same_onsets = sum(a == b and a >= 0 for a, b in zip(on_a, on_b))
    rhy_a = [round(n['duration'] * 4) for n in mel_a if n['start'] < 2 * bar_beats]
    rhy_b = [round(n['duration'] * 4) for n in mel_b if n['start'] < 2 * bar_beats]
    return same_onsets <= 2 and (rhy_a != rhy_b or on_a[0] != on_b[0])


def build_contrasting_b_core(core_a_4bars, style):
    """Deterministic contrasting 4-bar chorus/bridge B derived from A's rhythm in relative/dominant register."""
    bar = style['meter'][0] * 4.0 / style['meter'][1]
    minor = is_minor_style(style)
    root = style['root']
    scale = style['scale']
    # Move center up a 3rd/5th and invert melodic intervals for genuine yet related contrast
    src = clean_short_phrase(core_a_4bars, style, bars=4)
    if not src:
        return []
    pivot = src[0]['pitch']
    center = root + (3 if minor else 7)
    out = []
    for n in src:
        dp = -(n['pitch'] - pivot)
        p = snap_to_scale(center + dp, root, scale, allow_leading=minor, allow_dorian=minor)
        while p < 62:
            p += 12
        while p > 79:
            p -= 12
        out.append(dict(n, pitch=p))
    return out


def chord_palette(root, minor, rich=False):
    base = root % 12
    if not minor:
        pal = [
            dict(name='I', root_pc=(base + 0) % 12, triad=[0, 4, 7], fn='T'),
            dict(name='ii', root_pc=(base + 2) % 12, triad=[0, 3, 7], fn='S'),
            dict(name='iii', root_pc=(base + 4) % 12, triad=[0, 3, 7], fn='T'),
            dict(name='IV', root_pc=(base + 5) % 12, triad=[0, 4, 7], fn='S'),
            dict(name='V', root_pc=(base + 7) % 12, triad=[0, 4, 7], fn='D'),
            dict(name='vi', root_pc=(base + 9) % 12, triad=[0, 3, 7], fn='T'),
        ]
        if rich:
            pal.extend([
                dict(name='V/V', root_pc=(base + 2) % 12, triad=[0, 4, 7], fn='D', chromatic=True, alter_from=(base + 5) % 12, alter_to=(base + 6) % 12),
                dict(name='V/vi', root_pc=(base + 4) % 12, triad=[0, 4, 7], fn='D', chromatic=True, alter_from=(base + 7) % 12, alter_to=(base + 8) % 12),
                dict(name='iv', root_pc=(base + 5) % 12, triad=[0, 3, 7], fn='S', chromatic=True, alter_from=(base + 9) % 12, alter_to=(base + 8) % 12),
                dict(name='bVII', root_pc=(base + 10) % 12, triad=[0, 4, 7], fn='S', chromatic=True, alter_from=(base + 11) % 12, alter_to=(base + 10) % 12),
            ])
        return pal
    pal = [
        dict(name='i', root_pc=(base + 0) % 12, triad=[0, 3, 7], fn='T'),
        dict(name='III', root_pc=(base + 3) % 12, triad=[0, 4, 7], fn='T'),
        dict(name='iv', root_pc=(base + 5) % 12, triad=[0, 3, 7], fn='S'),
        dict(name='IV', root_pc=(base + 5) % 12, triad=[0, 4, 7], fn='S'),
        dict(name='v', root_pc=(base + 7) % 12, triad=[0, 3, 7], fn='D'),
        dict(name='V', root_pc=(base + 7) % 12, triad=[0, 4, 7], fn='D'),
        dict(name='VI', root_pc=(base + 8) % 12, triad=[0, 4, 7], fn='S'),
        dict(name='VII', root_pc=(base + 10) % 12, triad=[0, 4, 7], fn='D'),
    ]
    if rich:
        pal.extend([
            dict(name='V/iv', root_pc=(base + 0) % 12, triad=[0, 4, 7], fn='D', chromatic=True, alter_from=(base + 3) % 12, alter_to=(base + 4) % 12),
            dict(name='V/V', root_pc=(base + 2) % 12, triad=[0, 4, 7], fn='D', chromatic=True, alter_from=(base + 5) % 12, alter_to=(base + 6) % 12),
            dict(name='bII', root_pc=(base + 1) % 12, triad=[0, 4, 7], fn='S', chromatic=True, alter_from=(base + 2) % 12, alter_to=(base + 1) % 12),
        ])
    return pal


def infer_chords_for_section(melody, style, bars=8, role='A', chroma_bars=None, rich=False):
    """Harmonize an 8-bar rhymed period so bars 0..1 and bars 4..5 share consistent harmonic identity!"""
    bar = style['meter'][0] * 4.0 / style['meter'][1]
    minor = is_minor_style(style)
    palette = chord_palette(style['root'], minor, rich=rich)
    n_ch = len(palette)

    def transition_bonus(c1, c2):
        n1, n2 = c1['name'], c2['name']
        if n1 == n2:
            return -0.45
        if rich:
            if n1 == 'V/V' and n2 == 'V':
                return 2.6
            if n1 == 'V/vi' and n2 in ('vi', 'IV'):
                return 2.6
            if n1 == 'V/iv' and n2 in ('iv', 'IV'):
                return 2.5
            if n1 == 'bII' and n2 == 'V':
                return 2.4
            if n1 == 'IV' and n2 == 'iv':
                return 2.3
            if n1 == 'iv' and n2 in ('I', 'V', 'i'):
                return 1.9
            if n1 == 'bVII' and n2 in ('IV', 'I'):
                return 2.0
            if c1.get('chromatic') and c2.get('chromatic') and n1 != 'IV':
                return -0.8
        if c1['fn'] == 'S' and c2['fn'] == 'D':
            return 1.2
        if n1 in ('V', 'v') and n2 in ('I', 'i', 'vi', 'VI'):
            return 1.4
        if n1 == 'VII' and n2 == 'III':
            return 1.25
        if n1 in ('I', 'i') and c2['fn'] in ('S', 'T'):
            return 0.75
        if n1 == 'V' and c2['fn'] == 'S':
            return -0.9
        return 0.2

    dp = [[-1e9] * n_ch for _ in range(bars)]
    back = [[0] * n_ch for _ in range(bars)]

    for b in range(bars):
        b0, b1 = b * bar, (b + 1) * bar
        inside = [n for n in melody if b0 < n['start'] + n['duration'] and n['start'] < b1]
        for ci, ch in enumerate(palette):
            pcs = {(ch['root_pc'] + iv) % 12 for iv in ch['triad']}
            emit = 0.0
            for n in inside:
                ov = min(b1, n['start'] + n['duration']) - max(b0, n['start'])
                on_beat = abs((n['start'] - b0) - round(n['start'] - b0)) < 0.05
                w = ov * (2.0 if on_beat else 1.0)
                pc = n['pitch'] % 12
                if pc in pcs:
                    emit += w * (2.3 if pc == ch['root_pc'] else 1.8)
                elif rich and ch.get('chromatic') and pc == ch.get('alter_from') and b not in (0, 1, 4, 5):
                    # In non-hook bars (2, 3, 6, 7), allow clean chromatic inflection of the altered degree!
                    emit += w * 1.35
                elif (pc - ch['root_pc']) % 12 in (1, 6):
                    emit -= w * 2.5
                else:
                    emit -= w * 0.4

            if rich and ch.get('chromatic') and b in (2, 5, 6):
                emit += 1.45
            if rich and ch.get('chromatic') and b in (0, 4, 7):
                emit -= 4.0

            # Structural anchors for classical 8-bar period [I .. V | I .. V-I]
            if b in (0, 4) and role == 'A' and ch['name'] in ('I', 'i'):
                emit += 4.5
            if b == 0 and role == 'B' and ch['name'] in ('III', 'VI', 'IV', 'vi', 'V', 'V/iv', 'V/vi'):
                emit += 3.2
            if b == 3 and ch['name'] == 'V':
                emit += 3.5  # Half cadence at bar 4!
            if b == 6 and ch['fn'] in ('S', 'D'):
                emit += 1.8
            if b == 7:
                if role == 'A' and ch['name'] in ('I', 'i'):
                    emit += 4.5
                elif role == 'B' and ch['name'] == 'V':
                    emit += 3.5  # Chorus B ends on dominant V to lead magnetically back into Refrain A!

            if b == 0:
                dp[0][ci] = emit
            else:
                best_prev = max(range(n_ch), key=lambda pi: dp[b - 1][pi] + transition_bonus(palette[pi], ch))
                dp[b][ci] = dp[b - 1][best_prev] + transition_bonus(palette[best_prev], ch) + emit
                back[b][ci] = best_prev

    idx = max(range(n_ch), key=lambda ci: dp[bars - 1][ci])
    seq = [None] * bars
    for b in range(bars - 1, -1, -1):
        seq[b] = copy.deepcopy(palette[idx])
        idx = back[b][idx]

    return [dict(**ch, start=b * bar, duration=bar) for b, ch in enumerate(seq)]


def transpose_section(melody, chords, semitones, target_minor=None, home_root=60, pitch_range=(60, 80)):
    """Mechanical key transposition or parallel major<->minor modal transformation (with V-chord leading-tone guard)."""
    low, high = pitch_range[0], min(pitch_range[1], 80)
    new_mel = []
    # target_minor=True means Major -> Minor; target_minor=False means Minor -> Major
    src_scale = MAJOR_SCALE if target_minor is True else (NATURAL_MINOR if target_minor is False else None)
    dst_scale = NATURAL_MINOR if target_minor is True else (MAJOR_SCALE if target_minor is False else None)

    new_chords = []
    for c in chords:
        nc = copy.deepcopy(c)
        if target_minor is not None:
            rel_c = (nc['root_pc'] - (home_root % 12)) % 12
            if target_minor is False:  # minor -> parallel major!
                mapping = {0: (0, [0, 4, 7], 'I'), 3: (4, [0, 3, 7], 'iii'), 5: (5, [0, 4, 7], 'IV'), 7: (7, [0, 4, 7], 'V'), 8: (9, [0, 3, 7], 'vi'), 10: (2, [0, 3, 7], 'ii')}
            else:  # major -> parallel minor!
                mapping = {0: (0, [0, 3, 7], 'i'), 2: (5, [0, 3, 7], 'iv'), 4: (3, [0, 4, 7], 'III'), 5: (5, [0, 3, 7], 'iv'), 7: (7, [0, 4, 7], 'V'), 9: (8, [0, 4, 7], 'VI')}
            r_off, tri, nm = mapping.get(rel_c, (rel_c, nc['triad'], nc['name']))
            nc.update(root_pc=(home_root + r_off) % 12, triad=tri, name=nm)
        nc['root_pc'] = (nc['root_pc'] + semitones) % 12
        new_chords.append(nc)

    new_root = home_root + semitones
    eff_minor = target_minor if target_minor is not None else any(c['name'] == 'i' for c in new_chords)

    for n in melody:
        m = copy.deepcopy(n)
        p = m['pitch']
        if src_scale is not None and dst_scale is not None:
            octv, rel = divmod(p - home_root, 12)
            if rel in src_scale:
                p = home_root + octv * 12 + dst_scale[src_scale.index(rel)]
            elif rel == 11:
                p = home_root + octv * 12 + 11
            elif rel == 9 and src_scale == NATURAL_MINOR:
                p = home_root + octv * 12 + 9
        p += semitones
        # Guard against natural-7th vs major-V third clash in minor
        if eff_minor and (p - new_root) % 12 == 10:
            active_ch = next((c for c in new_chords if c['start'] <= m['start'] < c['start'] + c['duration']), None)
            if active_ch and active_ch['root_pc'] == (new_root + 7) % 12 and active_ch['triad'] == [0, 4, 7]:
                p += 1
        while p > high + 1:
            p -= 12
        while p < low - 3:
            p += 12
        m['pitch'] = p
        new_mel.append(m)

    return new_mel, new_chords


def decorate_repeat(melody, root, scale, mode='plain', pitch_range=(60, 80)):
    """Subtle, musical ornamentations that preserve 100% of the melody's recognizable identity."""
    high = min(pitch_range[1], 80)
    out = [copy.deepcopy(n) for n in melody]
    if mode == 'plain':
        return out
    if mode == 'mordents':
        for i, n in enumerate(out):
            if n['duration'] >= 1.0 and i % 3 == 0:
                upper = snap_to_scale(n['pitch'] + 2, root, scale)
                n['ornament'] = [0, upper - n['pitch'], 0]
        return out
    if mode == 'octave_lift':
        max_p = max((n['pitch'] for n in out), default=72)
        lift = 12 if max_p + 12 <= high else 0
        for i, n in enumerate(out):
            if lift:
                n['pitch'] += lift
            elif n['duration'] >= 1.0 and i % 2 == 0:
                upper = snap_to_scale(n['pitch'] + 2, root, scale)
                n['ornament'] = [0, upper - n['pitch'], 0]
        return out
    return out


def prepare_loop_tail(period_notes, period_chords, first_pitch, style):
    """In the final bar (bar 7) of the closing home reprise, add a gentle V pickup leading smoothly into bar 0."""
    bar = style['meter'][0] * 4.0 / style['meter'][1]
    minor = is_minor_style(style)
    root = style['root']
    scale = style['scale']
    notes = copy.deepcopy(period_notes)
    chords = copy.deepcopy(period_chords)

    # Split bar 7 chord into I (first half) -> V (second half pickup into bar 0!)
    dom = next(c for c in chord_palette(root, minor) if c['name'] == 'V')
    b7_start = 7 * bar
    half = bar * 0.5
    chords = [c for c in chords if c['start'] < b7_start - 1e-6]
    tonic = next(c for c in chord_palette(root, minor) if c['name'] in ('I', 'i'))
    chords.append(dict(**tonic, start=b7_start, duration=half))
    chords.append(dict(**dom, start=b7_start + half, duration=half))

    # Trim bar 7 melody after first half so it breathes on tonic and gives a 1-note stepwise pickup into first_pitch
    trimmed = []
    for n in notes:
        if n['start'] >= b7_start + half - 1e-6:
            continue
        if n['start'] + n['duration'] > b7_start + half:
            n['duration'] = b7_start + half - n['start']
        trimmed.append(n)
    prefer_below = minor or (first_pitch >= 78)
    pickup_p = snap_to_scale(first_pitch - 1 if prefer_below else first_pitch + 2, root, scale, allow_leading=True)
    if abs(pickup_p - first_pitch) > 3 or pickup_p == first_pitch:
        pickup_p = snap_to_scale(first_pitch - 2 if first_pitch >= 78 else first_pitch + 2, root, scale, allow_leading=True)
    trimmed.append(dict(channel=0, pitch=pickup_p, start=b7_start + half, duration=half, velocity=80))
    return trimmed, chords


def active_note_at(notes, t):
    for n in notes:
        if n['start'] <= t < n['start'] + n['duration']:
            return n
    return None


def active_pitch_at(notes, t):
    n = active_note_at(notes, t)
    return n['pitch'] if n is not None else None


def sanitize_echo_clashes(notes, chords=None):
    """Clip, retune, or drop single-channel delay echo tails when they clash by minor 2nd/9th across chord boundaries or against ChB/ChC."""
    echo_insts = {'lead_echo', 'lead_echo_crystal'}
    others = [n for n in notes if not (n['channel'] == 0 and n.get('inst') in echo_insts)]
    acc = [n for n in others if n['channel'] in (1, 2)]
    cleaned_echoes = []

    def has_acc_clash(pitch, t0, t1):
        for m in acc:
            m0, m1 = m['start'], m['start'] + m['duration']
            if min(t1, m1) - max(t0, m0) > 0.05 and (pitch - m['pitch']) % 12 in (1, 11):
                return True
        return False

    for raw_e in notes:
        if not (raw_e['channel'] == 0 and raw_e.get('inst') in echo_insts):
            continue
        e = copy.deepcopy(raw_e)
        e0, e1 = e['start'], e['start'] + e['duration']
        ep = e['pitch']

        ch = next((c for c in (chords or []) if c['start'] <= e0 < c['start'] + c['duration']), None)
        chord_pcs = {(ch['root_pc'] + iv) % 12 for iv in ch['triad']} if ch else set()
        chord_semitone_rub = bool(
            chord_pcs and (ep % 12) not in chord_pcs and any((ep - pc) % 12 in (1, 11) for pc in chord_pcs)
        )

        # Find earliest clashing accompaniment note in [e0, e1)
        clashing_acc = [
            m for m in acc
            if min(e1, m['start'] + m['duration']) - max(e0, m['start']) > 0.05
            and (ep - m['pitch']) % 12 in (1, 11)
        ]

        if chord_semitone_rub or any(m['start'] <= e0 + 0.05 for m in clashing_acc):
            # Try retuning echo tap within +-2 semitones onto an active chord tone without ChB/ChC clash
            retuned = None
            if chord_pcs:
                cands = [
                    ep + d for d in (-1, 1, -2, 2)
                    if ((ep + d) % 12) in chord_pcs and not has_acc_clash(ep + d, e0, e1)
                ]
                if cands:
                    retuned = cands[0]
            if retuned is not None:
                e['pitch'] = retuned
                cleaned_echoes.append(e)
            continue

        if clashing_acc:
            clash_onset = min(m['start'] for m in clashing_acc)
            if clash_onset - e0 < 0.24:
                continue
            e['duration'] = round(clash_onset - e0, 4)

        cleaned_echoes.append(e)

    return sorted(others + cleaned_echoes, key=lambda x: (x['start'], x['channel']))


def sculpt_groove_half(notes_4b, bar, root, scale, allow_dotted_snap=True, allow_anticipation=True):
    """Add hornpipe dotted snaps (0.75 + 0.25) and syncopated bar-1 anticipation identically to a 4-bar half."""
    notes = sorted([copy.deepcopy(n) for n in notes_4b], key=lambda x: x['start'])
    # 1. Hornpipe dotted snaps (at most one per bar on beat-aligned stepwise eighth-note pairs)
    if allow_dotted_snap:
        snapped_bars = set()
        for i in range(len(notes) - 1):
            n0, n1 = notes[i], notes[i + 1]
            b_idx = int(n0['start'] // bar)
            if b_idx in snapped_bars:
                continue
            # Allow integer beats in 4/4 & 3/4, or compound dotted-quarter beats (0.0, 1.5) in 6/8
            on_pulse = (abs(n0['start'] - round(n0['start'])) < 1e-5) or (abs(bar - 3.0) < 1e-5 and abs((n0['start'] % 1.5)) < 1e-5)
            contiguous = abs((n0['start'] + n0['duration']) - n1['start']) < 1e-5
            if on_pulse and contiguous and abs(n0['duration'] - 0.5) < 1e-5 and abs(n1['duration'] - 0.5) < 1e-5:
                if 1 <= abs(n1['pitch'] - n0['pitch']) <= 4:
                    n0['duration'] = 0.75
                    n1['start'] += 0.25
                    n1['duration'] = 0.25
                    snapped_bars.add(b_idx)

    # 2. Syncopated barline anticipation going into bar 1
    if allow_anticipation:
        for target_bar in (1,):
            b_time = target_bar * bar
            idx = next((i for i, n in enumerate(notes) if abs(n['start'] - b_time) < 1e-5), None)
            if idx is not None and idx > 0:
                prev_n = notes[idx - 1]
                cur_n = notes[idx]
                if abs((prev_n['start'] + prev_n['duration']) - b_time) < 1e-5 and prev_n['duration'] >= 0.75:
                    prev_n['duration'] -= 0.5
                    cur_n['start'] -= 0.5
                    cur_n['duration'] += 0.5
    return notes


def sculpt_groove_period(period_notes, style, allow_dotted_snap=True, allow_anticipation=True):
    """Apply lively dotted hornpipe snaps, syncopations, and anacrusis pickup while preserving exact hook rhyme."""
    bar = style['meter'][0] * 4.0 / style['meter'][1]
    half = 4 * bar
    root, scale = style['root'], style['scale']
    minor = is_minor_style(style)
    h1 = [copy.deepcopy(n) for n in period_notes if n['start'] < half - 1e-5]
    h2 = [dict(copy.deepcopy(n), start=n['start'] - half) for n in period_notes if n['start'] >= half - 1e-5]
    g1 = sculpt_groove_half(h1, bar, root, scale, allow_dotted_snap=allow_dotted_snap, allow_anticipation=allow_anticipation)
    g2 = sculpt_groove_half(h2, bar, root, scale, allow_dotted_snap=allow_dotted_snap, allow_anticipation=allow_anticipation)

    # Add a nimble 2-sixteenth anacrusis pickup at the end of bar 3 leading into bar 4 hook repeat!
    if g1 and g2:
        last_1 = g1[-1]
        target_p = g2[0]['pitch']
        if abs((last_1['start'] + last_1['duration']) - half) < 1e-5 and last_1['duration'] >= 1.25:
            last_1['duration'] -= 0.5
            p_step2 = snap_to_scale(target_p - 1 if target_p >= last_1['pitch'] else target_p + 2, root, scale, allow_leading=minor)
            p_step1 = snap_to_scale(p_step2 - 2 if target_p >= last_1['pitch'] else p_step2 + 2, root, scale)
            g1.append(dict(channel=0, pitch=p_step1, start=half - 0.5, duration=0.25, velocity=78))
            g1.append(dict(channel=0, pitch=p_step2, start=half - 0.25, duration=0.25, velocity=82))

    for n in g2:
        n['start'] += half
    return sorted(g1 + g2, key=lambda x: x['start'])


def inflect_melody_to_chords(melody, chords, style):
    """Inflect non-hook bars cleanly onto secondary-dominant / modal chord tones and add subtle chromatic leading approaches."""
    bar = style['meter'][0] * 4.0 / style['meter'][1]
    out = [copy.deepcopy(n) for n in melody]
    for i, n in enumerate(out):
        b_idx = int(n['start'] // bar)
        if b_idx in (0, 1, 4, 5):
            # Keep bars 0..1 and 4..5 diatonically pure so hookRhymed remains 100% exact
            continue
        ch = next((c for c in chords if c['start'] <= n['start'] < c['start'] + c['duration']), None)
        if not ch:
            continue
        if ch.get('chromatic') and (n['pitch'] % 12) == ch.get('alter_from'):
            diff = (ch['alter_to'] - ch['alter_from'] + 6) % 12 - 6
            n['pitch'] += diff
        elif i + 1 < len(out) and abs(n['duration'] - 0.5) < 1e-5 and abs((n['start'] % 1.0) - 0.5) < 1e-5:
            # Chromatic lower-neighbor half-step approach on weak offbeat into strong-beat chord root/fifth
            nxt = out[i + 1]
            if (nxt['pitch'] - n['pitch']) == 2 and (nxt['pitch'] % 12) in {ch['root_pc'], (ch['root_pc'] + 7) % 12}:
                n['pitch'] = nxt['pitch'] - 1
    return out


def arrange_three_channels(melody, chords, style, length, texture='lute_wave', bass_style='octave_bounce', drum_style='none', lead_inst='lead_flute', cur_root=None, cur_scale=None, feature_mode='baseline'):
    """Clean, supportive 3-channel AY writing: melody ALWAYS on top in ChA; ChB actively supports without clashing."""
    bar = style['meter'][0] * 4.0 / style['meter'][1]
    minor = (3 in cur_scale) if cur_scale else is_minor_style(style)
    eff_root = cur_root if cur_root is not None else style['root']
    eff_scale = cur_scale if cur_scale is not None else style['scale']
    result = []
    drums = []

    for n in melody:
        m = copy.deepcopy(n)
        m['channel'] = 0
        m['inst'] = lead_inst
        result.append(m)

    # --- CHANNEL C (BASS) ---
    for ci, ch in enumerate(chords):
        s0, dur = ch['start'], ch['duration']
        s1 = s0 + dur
        nxt_pc = chords[ci + 1]['root_pc'] if ci + 1 < len(chords) else (eff_root % 12)
        base_low = 36 + ch['root_pc']
        if base_low > 46:
            base_low -= 12
        nxt_low = 36 + nxt_pc - (12 if 36 + nxt_pc > 46 else 0)
        fifth_iv = ch['triad'][2]
        third_iv = ch['triad'][1]

        if feature_mode in ('groove', 'synergy'):
            # Syncopated bouncy folk/chiptune groove bass with offbeat octave kicks + consonant half-step approach in synergy
            if style['meter'] in ([6, 8], [3, 4]) and dur >= 3.0 - 1e-5:
                appr_3 = ((nxt_low - 1) if nxt_low >= base_low else (nxt_low + 1)) if feature_mode == 'synergy' else (base_low + third_iv)
                cells = [
                    (0.0, 0.75, base_low, 84),
                    (0.75, 0.75, base_low + 12, 78),
                    (1.5, 0.75, base_low + fifth_iv, 76),
                    (2.25, dur - 2.25, appr_3, 78),
                ]
            elif dur >= 4.0 - 1e-5:
                if feature_mode == 'synergy':
                    # True chromatic half-step approach on beat 3.5 (guarded below against minor-9th clash with melody!)
                    appr = (nxt_low - 1) if nxt_low >= base_low else (nxt_low + 1)
                else:
                    appr = nxt_low - 1 if nxt_low > base_low else (nxt_low + 2 if nxt_low < base_low else base_low + third_iv)
                cells = [
                    (0.0, 0.75, base_low, 84),
                    (0.75, 0.75, base_low + 12, 79),
                    (1.5, 0.5, base_low + fifth_iv, 75),
                    (2.0, 1.0, base_low, 82),
                    (3.0, 0.5, base_low + fifth_iv, 74),
                    (3.5, 0.5, appr, 79),
                ]
            elif dur >= 2.0 - 1e-5:
                appr_2 = ((nxt_low - 1) if nxt_low >= base_low else (nxt_low + 1)) if feature_mode == 'synergy' else (base_low + fifth_iv)
                cells = [
                    (0.0, 0.75, base_low, 84),
                    (0.75, 0.75, base_low + 12, 78),
                    (1.5, dur - 1.5, appr_2, 77),
                ]
            else:
                cells = [(0.0, dur, base_low, 80)]
            for off, cdur, cp, cvel in cells:
                if s0 + off >= s1 - 1e-6:
                    break
                mel_p = active_pitch_at(melody, s0 + off)
                if mel_p is not None and (mel_p - cp) % 12 in (1, 11):
                    cp = base_low + fifth_iv if off >= 2.0 else base_low
                result.append(dict(channel=2, pitch=cp, start=s0 + off, duration=min(cdur, s1 - (s0 + off)), velocity=cvel, inst='bass_bouncy'))
            continue

        if feature_mode == 'harmony':
            # Baroque chromatic walking & lamento descending bass with half-step chord approaches
            step = 1.5 if style['meter'] == [6, 8] else 1.0
            n_steps = max(1, int(round(dur / step)))
            is_lamento = minor and ci in (0, 4) and ch['name'] == 'i' and n_steps >= 4
            for j in range(n_steps):
                t = s0 + j * step
                if is_lamento:
                    # Classic baroque chromatic lament descent: root -> maj7 -> b7 -> nat6
                    lament_p = base_low + 12 - j
                    p = lament_p
                elif j == n_steps - 1 and n_steps >= 3:
                    # True half-step chromatic leading approach into next chord root!
                    p = (nxt_low - 1) if nxt_low >= base_low else (nxt_low + 1)
                else:
                    walk = [0, third_iv, fifth_iv, 12]
                    p = base_low + walk[j % len(walk)]
                mel_p = active_pitch_at(melody, t)
                if mel_p is not None and (mel_p - p) % 12 in (1, 11):
                    p = base_low if j % 2 == 0 else base_low + fifth_iv
                result.append(dict(channel=2, pitch=p, start=t, duration=min(step, s1 - t), velocity=80 if j == 0 else 75, inst='bass_warm'))
            continue

        if style['meter'] == [6, 8]:
            t = s0
            k = 0
            while t < s1 - 1e-6:
                rem = s1 - t
                if rem >= 1.5 - 1e-6:
                    root_p = base_low if k % 2 == 0 else base_low + fifth_iv
                    result.append(dict(channel=2, pitch=root_p, start=t, duration=1.0, velocity=79, inst='bass_gentle_bounce'))
                    result.append(dict(channel=2, pitch=base_low + 12, start=t + 1.0, duration=0.5, velocity=73, inst='bass_gentle_bounce'))
                    t += 1.5
                    k += 1
                else:
                    result.append(dict(channel=2, pitch=base_low, start=t, duration=rem, velocity=78, inst='bass_soft_walk'))
                    break
        elif style['meter'] == [3, 4]:
            beats = int(round(dur))
            for b in range(beats):
                t = s0 + b
                p = base_low if b == 0 else (base_low + 12 if b == 1 else base_low + fifth_iv)
                result.append(dict(channel=2, pitch=p, start=t, duration=min(1.0, s1 - t), velocity=78 if b == 0 else 72, inst='bass_soft_walk'))
        elif bass_style == 'syncopated_folk':
            t = s0
            k = 0
            while t < s1 - 1e-6:
                if s1 - t >= 2.0 - 1e-6:
                    p0 = base_low if k % 2 == 0 else base_low + fifth_iv
                    result.append(dict(channel=2, pitch=p0, start=t, duration=1.0, velocity=79, inst='bass_soft_walk'))
                    result.append(dict(channel=2, pitch=p0 + 12, start=t + 1.0, duration=0.5, velocity=73, inst='bass_gentle_bounce'))
                    result.append(dict(channel=2, pitch=base_low + fifth_iv, start=t + 1.5, duration=0.5, velocity=73, inst='bass_gentle_bounce'))
                    t += 2.0
                    k += 1
                else:
                    result.append(dict(channel=2, pitch=base_low, start=t, duration=s1 - t, velocity=78, inst='bass_soft_walk'))
                    break
        else:
            step = 1.0
            n_steps = max(1, int(round(dur / step)))
            nxt_low = 36 + nxt_pc - (12 if 36 + nxt_pc > 46 else 0)
            pattern = [0, 12, fifth_iv, third_iv] if bass_style == 'walking_warm' else [0, 12, fifth_iv, 12]
            for j in range(n_steps):
                t = s0 + j * step
                if j == n_steps - 1 and n_steps >= 4:
                    p = nxt_low - 1 if nxt_low > base_low else (nxt_low + 2 if nxt_low < base_low else base_low + fifth_iv)
                else:
                    p = base_low + pattern[j % len(pattern)]
                mel_p = active_pitch_at(melody, t)
                if mel_p is not None and (mel_p - p) % 12 in (1, 11):
                    p = base_low
                b_inst = 'bass_soft_walk' if bass_style == 'walking_warm' else 'bass_gentle_bounce'
                result.append(dict(channel=2, pitch=p, start=t, duration=min(step, s1 - t), velocity=79 if j % 2 == 0 else 73, inst=b_inst))

    # --- CHANNEL B (SUPPORTIVE TEXTURES: NEVER MUDDYING THE LEAD) ---
    if texture == 'whittaker_thirds_duet':
        # Transparent folk duet: gentle 6th/3rd shadow on sustained notes (>= 0.5 beat), never muddy in low register!
        for n in melody:
            if n['duration'] < 0.49:
                continue
            steps = 5 if n['pitch'] >= 70 else 2
            p2 = diatonic_below(n['pitch'], eff_root, eff_scale, steps_down=steps)
            if p2 < 55 or (n['pitch'] - p2) % 12 in (1, 2, 10, 11):
                p2 = diatonic_below(n['pitch'] + 12, eff_root, eff_scale, steps_down=5)
                if p2 >= n['pitch'] - 1:
                    continue
            result.append(dict(channel=1, pitch=p2, start=n['start'], duration=n['duration'], velocity=68, inst='duet_third'))
    else:
        for ci, ch in enumerate(chords):
            s0, dur = ch['start'], ch['duration']
            s1 = s0 + dur
            tri = ch['triad']
            mid_root = 48 + ch['root_pc']
            if mid_root < 52:
                mid_root += 12

            if feature_mode in ('groove', 'synergy'):
                # Interlocked syncopated off-beat chord plucks answering the bouncy groove bass
                tones = sorted([p - 12 if p > 67 else p for p in (mid_root, mid_root + tri[1], mid_root + tri[2], mid_root + 12)])
                t = s0
                k = 0
                cell_durs = [0.5, 0.75, 0.25, 0.5] if style['meter'] != [6, 8] else [0.5, 0.75, 0.25]
                cell_vels = [68, 82, 72, 75]
                while t < s1 - 1e-6:
                    cd = min(cell_durs[k % len(cell_durs)], s1 - t)
                    p = tones[(k * 2 + (ci % 2)) % len(tones)]
                    mel_p = active_pitch_at(melody, t)
                    if mel_p is not None and p >= mel_p - 2:
                        p -= 12
                    if mel_p is not None and (mel_p - p) % 12 in (1, 11):
                        p = tones[0]
                    result.append(dict(channel=1, pitch=p, start=t, duration=cd, velocity=cell_vels[k % len(cell_vels)], inst='counter_lute'))
                    t += cd
                    k += 1
            elif texture == 'lute_wave':
                step = 0.5
                tones = sorted([p - 12 if p > 66 else p for p in (mid_root, mid_root + tri[1], mid_root + tri[2], mid_root + 12)])
                order = [0, 1, 2, 3, 2, 1] if style['meter'] in ([6, 8], [3, 4]) else [0, 2, 1, 3, 2, 1, 0, 2]
                t = s0
                k = 0
                while t < s1 - 1e-6:
                    d = min(step, s1 - t)
                    p = tones[order[k % len(order)] % len(tones)]
                    mel_p = active_pitch_at(melody, t)
                    if mel_p is not None and p >= mel_p - 2:
                        p -= 12
                    if mel_p is not None and (mel_p - p) % 12 in (1, 11):
                        p = tones[0]
                    result.append(dict(channel=1, pitch=p, start=t, duration=d, velocity=73, inst='counter_lute'))
                    t += d
                    k += 1

            elif texture == 'flute_pedal_sparkle':
                # Warm sustained harmony beneath plucked harpsichord/lute lead + one soft downbeat sparkle every 2 bars
                t = s0
                while t < s1 - 1e-6:
                    mel_p = active_pitch_at(melody, t)
                    is_sparkle = abs(t - s0) < 1e-6 and (ci % 2 == 0)
                    d = min(1.5 if style['meter'] == [6, 8] else 2.0, s1 - t)
                    cands = [mid_root + iv for iv in (0, tri[1], tri[2])]
                    cands = [p - 12 if (mel_p and p >= mel_p - 2) else p for p in cands]
                    p = min(cands, key=lambda q: (15 if mel_p and (mel_p - q) % 12 in (1, 11) else 0) + abs(q - 56))
                    if is_sparkle:
                        result.append(dict(channel=1, pitch=p, start=t, duration=min(1.0, d), velocity=66, inst='arp_gentle', arp=[0, tri[1], tri[2]]))
                        if d > 1.0:
                            result.append(dict(channel=1, pitch=p + tri[1], start=t + 1.0, duration=d - 1.0, velocity=72, inst='counter_flute'))
                    else:
                        result.append(dict(channel=1, pitch=p, start=t, duration=d, velocity=72, inst='counter_flute'))
                    t += d

            else:
                # 'counterpoint_dialogue': consonant support + lively lute answers when melody holds
                pool = sorted({mid_root + o * 12 + iv for o in (-1, 0, 1) for iv in (0, 2, tri[1], 5, tri[2], 9 if not minor else 8) if 48 <= mid_root + o * 12 + iv <= 68})
                chord_pool = [p for p in pool if (p - mid_root) % 12 in set(tri)] or [mid_root]
                t = s0
                last_p = chord_pool[len(chord_pool) // 2]
                k = 0
                while t < s1 - 1e-6:
                    mel_n = next((n for n in melody if n['start'] <= t < n['start'] + n['duration']), None)
                    mel_p = mel_n['pitch'] if mel_n else None
                    mel_holding = mel_n is None or (t > mel_n['start'] + 0.24 and mel_n['duration'] >= 1.0)
                    if mel_holding:
                        d = min(0.5, s1 - t)
                        cands = [p for p in pool if mel_p is None or ((mel_p - p) % 12 in CONSONANT_INTERVALS and p <= mel_p - 3)] or chord_pool
                        dir_pref = 2 if k % 4 < 2 else -2
                        p = min(cands, key=lambda q: abs(q - (last_p + dir_pref)) + (2.5 if q == last_p else 0))
                        result.append(dict(channel=1, pitch=p, start=t, duration=d, velocity=75, inst='counter_lute'))
                    else:
                        d = min(max(0.5, min(1.0, mel_n['duration'])), s1 - t)
                        sweet = [p for p in chord_pool if mel_p - 16 <= p <= mel_p - 3 and (mel_p - p) % 12 in STRONG_CONSONANCES] or chord_pool
                        p = min(sweet, key=lambda q: abs(q - last_p))
                        result.append(dict(channel=1, pitch=p, start=t, duration=d, velocity=72, inst='counter_lute'))
                    last_p = p
                    t += d
                    k += 1

    if drum_style == 'gentle_tabor':
        n_bars = int(round(length / bar))
        for b in range(n_bars):
            b0 = b * bar
            drums.append(dict(start=b0, kind='soft_tabor', channel=2))
            if style['meter'] in ([4, 4], [6, 8]) and b % 2 == 1:
                drums.append(dict(start=b0 + bar * 0.5, kind='soft_brush', channel=1))
            if feature_mode == 'groove' and style['meter'] == [4, 4]:
                drums.append(dict(start=b0 + 1.5, kind='soft_brush', channel=1))
                drums.append(dict(start=b0 + 3.0, kind='soft_tabor', channel=2))

    return result, drums


def apply_drama_block(arr, drm, melody, chords, style, sec_len, blk, blk_idx, total_blocks, next_root_pc):
    """
    Isolated Factor 1 (Drama): Chamber intro -> bass drop, foreground call-and-response in B,
    hushed pedal breakdown + rising dominant build-up in C, and walking/tom fills at section joints!
    """
    bar = style['meter'][0] * 4.0 / style['meter'][1]
    root, scale = style['root'], style['scale']
    minor = is_minor_style(style)
    notes = copy.deepcopy(arr)
    drums = copy.deepcopy(drm)

    # 1. Opening block: 3.5-bar chamber duet (no bass, no drums) -> dramatic pickup & full drop at bar 4!
    if blk_idx == 0:
        drop_t = 3.5 * bar
        kept = []
        for n in notes:
            if n['channel'] == 2 and n['start'] < 4 * bar - 1e-5:
                continue
            if n['channel'] == 1 and n['start'] < drop_t:
                n['velocity'] = 58
            kept.append(n)
        # Ascending 3-note bass pickup into bar 4 downbeat
        home_low = 36 + (root % 12) - (12 if 36 + (root % 12) > 46 else 0)
        pickup_pitches = [home_low + 7, home_low + (8 if minor else 9), home_low + (11 if minor else 11)]
        step_d = (0.5 * bar) / 3.0
        # Snap pickup to clean eighth/quarter steps
        if bar >= 3.0:
            p_times = [(4 * bar - 1.5, 0.5, pickup_pitches[0], 72), (4 * bar - 1.0, 0.5, pickup_pitches[1], 80), (4 * bar - 0.5, 0.5, pickup_pitches[2], 88)]
            for pt, pd, pp, pv in p_times:
                kept.append(dict(channel=2, pitch=pp, start=pt, duration=pd, velocity=pv, inst='bass_bouncy'))
            drums = [d for d in drums if d['start'] >= 4 * bar - 1e-5]
            drums.extend([
                dict(start=4 * bar - 1.0, kind='chip_tom', channel=1),
                dict(start=4 * bar - 0.5, kind='chip_tom', channel=1),
                dict(start=4 * bar, kind='tabor', channel=2),
            ])
        notes = kept

    # 2. B blocks: Foreground Call-and-Response (ChB answers brightly during held ChA cadence notes!)
    elif blk['src'] == 'B':
        held_spans = [(n['start'] + 0.5, n['start'] + n['duration'], n['pitch']) for n in melody if n['duration'] >= 1.25]
        if held_spans:
            notes = [
                n for n in notes
                if not (n['channel'] == 1 and any(a - 1e-5 <= n['start'] < b - 1e-5 for a, b, _ in held_spans))
            ]
            for a, b, mp in held_spans:
                t = a
                k = 0
                ans_offsets = [-5, -3, -2, -3, -5]
                while t < b - 1e-5:
                    d = min(0.5, b - t)
                    ap = snap_to_scale(mp + ans_offsets[k % len(ans_offsets)], root, scale, allow_leading=minor)
                    if ap >= mp - 1:
                        ap -= 12
                    notes.append(dict(channel=1, pitch=ap, start=t, duration=d, velocity=85, inst='lead_pluck'))
                    t += d
                    k += 1

    # 3. C block: Hushed Pedal Breakdown (bars 0..3) -> Rising Dominant Build-up & Drum Roll (bars 4..7)!
    elif blk['src'] == 'C':
        half = 4 * bar
        notes = [n for n in notes if n['channel'] == 0 or (n['channel'] == 1 and n['start'] >= half)]
        drums = []
        # First 4 bars: quiet sustained bass pedal + whisper counter_flute
        for b in range(4):
            b0 = b * bar
            ch = next((c for c in chords if abs(c['start'] - b0) < 0.1), chords[0])
            b_low = 36 + ch['root_pc'] - (12 if 36 + ch['root_pc'] > 46 else 0)
            notes.append(dict(channel=2, pitch=b_low, start=b0, duration=bar, velocity=62, inst='bass_pedal'))
            mid_p = 48 + ch['root_pc'] + ch['triad'][1]
            mel_p = active_pitch_at(melody, b0)
            if mel_p and mid_p >= mel_p - 2:
                mid_p -= 12
            notes.append(dict(channel=1, pitch=mid_p, start=b0, duration=bar, velocity=56, inst='counter_flute'))
        # Second 4 bars: rising eighth-note crescendo bass + bar-7 drum build-up!
        t = half
        total_build = sec_len - half
        dom_low = 36 + ((root + 7) % 12) - (12 if 36 + ((root + 7) % 12) > 46 else 0)
        k = 0
        while t < sec_len - 1e-5:
            d = min(0.5, sec_len - t)
            prog = (t - half) / max(1.0, total_build)
            vel = int(round(60 + 30 * prog))
            ch = next((c for c in chords if c['start'] <= t < c['start'] + c['duration']), chords[-1])
            c_low = 36 + ch['root_pc'] - (12 if 36 + ch['root_pc'] > 46 else 0)
            bp = (dom_low if t >= sec_len - bar else c_low) + (12 if k % 2 == 1 and prog > 0.5 else 0)
            mel_p = active_pitch_at(melody, t)
            if mel_p and (mel_p - bp) % 12 in (1, 11):
                bp = c_low
            notes.append(dict(channel=2, pitch=bp, start=t, duration=d, velocity=vel, inst='bass_bouncy'))
            t += d
            k += 1
        # Accelerating roll across the final bar of C
        r_t = sec_len - bar
        step_r = 0.5
        rk = 0
        while r_t < sec_len - 1e-5:
            kind = 'soft_brush' if rk < 2 else ('soft_tabor' if rk < 4 else 'chip_tom')
            drums.append(dict(start=r_t, kind=kind, channel=1 if kind != 'soft_tabor' else 2))
            r_t += step_r
            rk += 1

    # 4. Crisp section-boundary turnaround fill on non-C, non-closing blocks
    if blk['src'] != 'C' and not blk.get('closing') and blk_idx < total_blocks - 1:
        fill_start = sec_len - 1.5
        notes = [n for n in notes if not (n['channel'] == 2 and n['start'] >= fill_start - 1e-5)]
        for n in notes:
            if n['channel'] == 2 and n['start'] < fill_start < n['start'] + n['duration']:
                n['duration'] = fill_start - n['start']
        nxt_low = 36 + next_root_pc - (12 if 36 + next_root_pc > 46 else 0)
        turn = [(fill_start, 0.5, nxt_low - 3, 78), (fill_start + 0.5, 0.5, nxt_low - 2, 82), (fill_start + 1.0, 0.5, nxt_low - 1, 87)]
        for ft, fd, fp, fv in turn:
            mel_p = active_pitch_at(melody, ft)
            if mel_p and (mel_p - fp) % 12 in (1, 11):
                fp = nxt_low + 7 - 12
            notes.append(dict(channel=2, pitch=fp, start=ft, duration=fd, velocity=fv, inst='bass_bouncy'))
        drums.append(dict(start=sec_len - 1.0, kind='chip_tom', channel=1))
        drums.append(dict(start=sec_len - 0.5, kind='tabor', channel=2))

    return sorted(notes, key=lambda x: (x['start'], x['channel'])), sorted(drums, key=lambda x: x['start'])


def apply_chamber_intro_drop(arr, drm, style, profile_name='classic_reed_flute', drop_bars=4):
    """Staggered chamber opening (no bass/drums for drop_bars) -> ascending 3-note bass pickup & tom/snare drop!"""
    bar = style['meter'][0] * 4.0 / style['meter'][1]
    root = style['root']
    minor = is_minor_style(style)
    drop_beat = drop_bars * bar
    drop_t = max(0.0, (drop_bars - 0.5) * bar)
    kept = []
    for n in copy.deepcopy(arr):
        if n['channel'] == 2 and n['start'] < drop_beat - 1e-5:
            continue
        if n['channel'] == 1 and n['start'] < drop_t:
            n['velocity'] = min(n.get('velocity', 68), 60)
        kept.append(n)
    drums = [copy.deepcopy(d) for d in drm if d['start'] >= drop_beat - 1e-5]
    if bar >= 2.0 and drop_beat >= 2.0:
        home_low = 36 + (root % 12) - (12 if 36 + (root % 12) > 46 else 0)
        b_inst = 'bass_bouncy'
        if profile_name == 'music_box_celesta':
            b_inst = 'bass_pizzicato'
            if home_low < 40:
                home_low += 12
        elif profile_name == 'baritone_cello_duet':
            b_inst = 'bass_warm'
            if home_low > 38:
                home_low -= 12
        elif profile_name == 'harpsichord_consort':
            b_inst = 'bass_gentle_bounce'
        elif profile_name == 'bowed_swell_echo':
            b_inst = 'bass_warm'
        elif profile_name == 'demoscene_saw_synth':
            b_inst = 'bass_hw_saw'
            if home_low > 40:
                home_low -= 12
        if home_low >= 42:
            pickup_pitches = [home_low - 5, home_low - (4 if minor else 3), home_low - 1]
        else:
            pickup_pitches = [home_low + 7, home_low + (8 if minor else 9), home_low + 11]
        for (pt, pd), pp, pv in zip([(drop_beat - 1.5, 0.5), (drop_beat - 1.0, 0.5), (drop_beat - 0.5, 0.5)], pickup_pitches, [72, 79, 86]):
            kept.append(dict(channel=2, pitch=pp, start=pt, duration=pd, velocity=pv, inst=b_inst))
        if profile_name in ('classic_reed_flute', 'demoscene_saw_synth'):
            drums.extend([
                dict(start=drop_beat - 1.0, kind='chip_tom', channel=1),
                dict(start=drop_beat - 0.5, kind='chip_snare', channel=1),
            ])
        elif profile_name in ('baritone_cello_duet', 'bowed_swell_echo'):
            drums.append(dict(start=drop_beat - 0.5, kind='soft_brush', channel=1))
    return sorted(kept, key=lambda x: (x['start'], x['channel'])), sorted(drums, key=lambda x: x['start'])


def hw_env_cents_error(pitch, env_div=256, clock=1773400.0):
    """Pitch quantization error in cents of the 16-bit AY-3-8910 hardware envelope divider at 1.7734 MHz."""
    freq = 440.0 * (2.0 ** ((float(pitch) - 69.0) / 12.0))
    env_period = max(2, min(65535, round(clock / (env_div * freq))))
    actual = clock / (env_div * env_period)
    return 1200.0 * abs(math.log2(actual / freq))


def choose_opening_staging(style, profile_name='classic_reed_flute', index=0):
    """Rotate block-0 opening staging so Channel C bass enters on bar 1 for most tracks instead of always dropping at bar 5."""
    explicit = (style.get('openingStaging') or '').strip()
    if explicit in ('full_tutti', 'bass_lead_duo', 'pickup_2bar', 'chamber_half_drop'):
        return explicit
    bpm = float(style.get('exactBpm') or style.get('bpm') or 120.0)
    rnd_num = int(str(style.get('round') or 0)) if str(style.get('round') or '').isdigit() else 0
    seed_hint = int(style.get('seedHint') or 0)
    slot = (rnd_num + seed_hint + index * 3) % 10
    if bpm >= 124.0 or profile_name in ('demoscene_saw_synth', 'harpsichord_consort'):
        return ('full_tutti', 'bass_lead_duo', 'full_tutti', 'pickup_2bar', 'full_tutti',
                'bass_lead_duo', 'full_tutti', 'pickup_2bar', 'bass_lead_duo', 'full_tutti')[slot]
    return ('full_tutti', 'chamber_half_drop', 'bass_lead_duo', 'full_tutti', 'pickup_2bar',
            'full_tutti', 'chamber_half_drop', 'bass_lead_duo', 'pickup_2bar', 'full_tutti')[slot]


def apply_opening_staging(arr, drm, style, profile_name='classic_reed_flute', index=0):
    mode = choose_opening_staging(style, profile_name=profile_name, index=index)
    if mode == 'full_tutti':
        return arr, drm
    if mode == 'bass_lead_duo':
        bar = style['meter'][0] * 4.0 / style['meter'][1]
        entry_b = 2.0 * bar
        kept = [copy.deepcopy(n) for n in arr if not (n['channel'] == 1 and n['start'] < entry_b - 1e-5)]
        return kept, copy.deepcopy(drm)
    if mode == 'pickup_2bar':
        return apply_chamber_intro_drop(arr, drm, style, profile_name=profile_name, drop_bars=2)
    return apply_chamber_intro_drop(arr, drm, style, profile_name=profile_name, drop_bars=4)


def apply_baritone_bells_swap(arr, drm, chords, style, sec_len):
    """
    Wild West Seymour / Zombi #2 register-swap episode: melody drops -12st into punchy baritone pluck (52..66),
    while Channel B dances ABOVE it in crystal bells (72..83) with >= 9st separation over deep bass (36..46).
    """
    notes_out = []
    # 1. Baritone melody in ChA (52..66) + deep bass preserved in ChC
    baritone_lead = []
    for n in copy.deepcopy(arr):
        if n['channel'] == 2:
            n['velocity'] = min(n.get('velocity', 78), 74)
            notes_out.append(n)
        elif n['channel'] == 0:
            p = n['pitch'] - 12
            while p < 52:
                p += 12
            while p > 66:
                p -= 12
            n['pitch'] = p
            if n.get('inst') == 'lead_echo':
                n['velocity'] = 36
            else:
                n['inst'] = 'lead_pluck'
                n['velocity'] = 88
                n.pop('ornament', None)
            notes_out.append(n)
            baritone_lead.append(n)

    # 2. High crystal bell counterpoint in ChB (72..83), always well above baritone lead
    for ci, ch in enumerate(chords):
        s0, dur = ch['start'], ch['duration']
        s1 = s0 + dur
        tri = ch['triad']
        high_root = 72 + ch['root_pc']
        if high_root > 79:
            high_root -= 12
        tones = sorted([
            p - 12 if p > 83 else (p + 12 if p < 71 else p)
            for p in (high_root, high_root + tri[1], high_root + tri[2], high_root + 12)
        ])
        order = [2, 1, 3, 0, 2, 3, 1, 2]
        t = s0
        k = 0
        step = 0.5
        while t < s1 - 1e-5:
            d = min(step, s1 - t)
            p = tones[order[(k + ci) % len(order)] % len(tones)]
            bari_p = active_pitch_at(baritone_lead, t)
            if bari_p is not None and (p - bari_p) % 12 in (1, 11):
                p = tones[0]
            if bari_p is not None and p < bari_p + 7:
                p = min(84, p + 12)
            inst_b = 'arp_harpsichord' if k % 2 == 0 else 'lead_flute'
            notes_out.append(dict(channel=1, pitch=p, start=t, duration=d, velocity=68 if k % 2 == 0 else 62, inst=inst_b))
            t += d
            k += 1

    # Lighter percussion during baritone-bells episode so crystal bells shimmer clearly
    light_drums = [copy.deepcopy(d) for d in drm if d['kind'] != 'chip_kick' or abs(d['start'] % 4.0) < 1e-4]
    return sorted(notes_out, key=lambda x: (x['start'], x['channel'])), light_drums


def apply_layer_stage(arr, drm, layer_mode, style, sec_len):
    """Progressive tracker channel layering (Bubble Dizzy MOD / Wild West Seymour Overture)."""
    bar = style['meter'][0] * 4.0 / style['meter'][1]
    root = style['root']
    minor = is_minor_style(style)
    notes = copy.deepcopy(arr)
    drums = copy.deepcopy(drm)

    if layer_mode == 'solo_to_duet':
        # Bars 0..3: pure solo ChA + 1-ch tracker echo! Bars 4..7: ChB contrapuntal lute joins (still no bass/drums)
        half = 4 * bar
        kept = []
        for n in notes:
            if n['channel'] == 2:
                continue
            if n['channel'] == 1 and n['start'] < half - 1e-5:
                continue
            if n['channel'] == 1:
                n['velocity'] = min(n.get('velocity', 72), 68)
            kept.append(n)
        return kept, []

    prof = style.get('instrumentProfile', 'classic_reed_flute')

    if layer_mode == 'bass_no_drums':
        # Full 3-voice groove (ChA + ChB + ChC syncopated bass), holding drums back until the big drop + 2-beat pickup fill!
        if prof in ('harpsichord_consort', 'music_box_celesta'):
            fill_drums = []
        elif prof in ('baritone_cello_duet', 'bowed_swell_echo'):
            fill_drums = [dict(start=sec_len - 0.5, kind='soft_brush', channel=1)]
        else:
            fill_drums = [
                dict(start=sec_len - 1.0, kind='chip_tom', channel=1),
                dict(start=sec_len - 0.5, kind='chip_snare', channel=1),
            ]
        return notes, fill_drums

    if layer_mode == 'overture_fanfare':
        # Non-repeating Overture: bars 0..3 delicate chamber duet -> bars 4..7 rising bass + snare fanfare into loopAnchor!
        half = 4 * bar
        kept = [n for n in notes if n['channel'] == 0 or (n['channel'] == 1 and n['start'] >= 0)]
        for n in kept:
            if n['channel'] == 1 and n['start'] < half:
                n['velocity'] = min(n.get('velocity', 68), 58)
        # Rising 4-bar dominant fanfare bass in bars 4..7
        dom_low = 36 + ((root + 7) % 12) - (12 if 36 + ((root + 7) % 12) > 46 else 0)
        home_low = 36 + (root % 12) - (12 if 36 + (root % 12) > 46 else 0)
        b_inst = {
            'music_box_celesta': 'bass_pizzicato',
            'baritone_cello_duet': 'bass_warm',
            'harpsichord_consort': 'bass_gentle_bounce',
            'bowed_swell_echo': 'bass_warm',
            'demoscene_saw_synth': 'bass_hw_saw',
        }.get(prof, 'bass_bouncy')
        if prof == 'music_box_celesta':
            dom_low = clamp_octave_band(dom_low, 40, 52)
            home_low = clamp_octave_band(home_low, 40, 52)
        elif prof in ('baritone_cello_duet', 'demoscene_saw_synth'):
            dom_low = clamp_octave_band(dom_low, 31, 43)
            home_low = clamp_octave_band(home_low, 31, 43)
        t = half
        k = 0
        while t < sec_len - 1e-5:
            d = min(1.0 if t < sec_len - bar else 0.5, sec_len - t)
            prog = (t - half) / max(1.0, sec_len - half)
            bp = (home_low if t < sec_len - 2 * bar else dom_low) + (12 if k % 2 == 1 and t >= sec_len - bar else 0)
            kept.append(dict(channel=2, pitch=bp, start=t, duration=d, velocity=int(round(62 + 22 * prog)), inst=b_inst))
            t += d
            k += 1
        if prof in ('harpsichord_consort', 'music_box_celesta'):
            fanfare_drums = []
        elif prof in ('baritone_cello_duet', 'bowed_swell_echo'):
            fanfare_drums = [
                dict(start=sec_len - 1.0, kind='soft_tabor', channel=2),
                dict(start=sec_len - 0.5, kind='soft_brush', channel=1),
            ]
        else:
            fanfare_drums = [
                dict(start=sec_len - 2.0, kind='chip_kick', channel=2),
                dict(start=sec_len - 1.5, kind='chip_tom', channel=1),
                dict(start=sec_len - 1.0, kind='chip_tom', channel=1),
                dict(start=sec_len - 0.5, kind='chip_snare', channel=1),
            ]
        return sorted(kept, key=lambda x: (x['start'], x['channel'])), fanfare_drums

    return notes, drums


def apply_chipfx_block(arr, drm, melody, chords, style, sec_len, blk):
    """
    Isolated Factor 4 (ChipFX): Single-channel tracker delay echo in ChA, 50Hz portamento slides &
    Vortex octave-blip attacks, fat detuned 2-channel unison lead on climax blocks, and ZX pitch-drop drums!
    """
    bar = style['meter'][0] * 4.0 / style['meter'][1]
    is_closing = bool(blk.get('closing'))
    is_climax = bool(blk.get('climax')) or (blk['label'] in ("AA'(var)", "A(+2)→A'(+4)", "AA'(+2st)"))

    lead_in = sorted([copy.deepcopy(n) for n in arr if n['channel'] == 0], key=lambda x: x['start'])
    ch1_in = [copy.deepcopy(n) for n in arr if n['channel'] == 1]
    ch2_in = [copy.deepcopy(n) for n in arr if n['channel'] == 2]

    # 1. Expressive 50Hz pitch slides, octave-blip attacks & single-channel delay echo in Channel A
    lead_out = []
    prev_p = None
    for i, n in enumerate(lead_in):
        nxt_start = lead_in[i + 1]['start'] if i + 1 < len(lead_in) else sec_len
        avail = nxt_start - n['start']
        # Guard final bar of closing block so loop pickup seam stays clean
        allow_echo = not (is_closing and n['start'] >= sec_len - bar - 1e-5)
        # Preserve cross-barline syncopated anticipations (off-beat starts) so echo never re-attacks prematurely on the downbeat
        is_syncopated_offbeat = abs(n['start'] - round(n['start'])) > 1e-4 and not (abs(bar - 3.0) < 1e-4 and abs(n['start'] % 1.5) < 1e-4)
        min_echo_avail = 1.5 if is_syncopated_offbeat else 1.0

        if prev_p is not None and (n['pitch'] - prev_p) >= 4 and n['duration'] >= 0.5:
            n['slideFrom'] = max(n['pitch'] - 3, prev_p)
            n['slideFrames'] = 3
        elif abs(n['start'] % (2 * bar)) < 1e-5:
            n['inst'] = 'lead_blip'
            n['ornament'] = [12, 0]

        if allow_echo and avail >= min_echo_avail - 1e-5:
            main_d = 1.0 if is_syncopated_offbeat else (0.75 if avail >= 1.5 - 1e-5 else 0.5)
            n_main = copy.deepcopy(n)
            n_main['duration'] = min(n['duration'], main_d)
            lead_out.append(n_main)

            e1_start = n['start'] + main_d
            e1_dur = min(0.5, nxt_start - e1_start)
            if e1_dur >= 0.24:
                echo_p1 = prev_p if (prev_p is not None and abs(prev_p - n['pitch']) <= 5 and avail < 1.49) else n['pitch']
                lead_out.append(dict(channel=0, pitch=echo_p1, start=e1_start, duration=e1_dur, velocity=45, inst='lead_echo'))
            e2_start = e1_start + 0.5
            e2_dur = min(0.5, nxt_start - e2_start)
            if e2_dur >= 0.24:
                echo_p2 = n['pitch'] + 12 if n['pitch'] + 12 <= 83 else n['pitch']
                lead_out.append(dict(channel=0, pitch=echo_p2, start=e2_start, duration=e2_dur, velocity=33, inst='lead_echo'))
        else:
            lead_out.append(n)
        prev_p = n['pitch']

    # 2. Fat Detuned 2-Channel Unison Lead (PWM / phase chorus) on climax blocks!
    if is_climax:
        ch1_out = []
        for n in lead_in:
            ch1_out.append(dict(
                channel=1,
                pitch=n['pitch'],
                start=n['start'],
                duration=n['duration'],
                velocity=78,
                inst='lead_detuned_double',
            ))
        for n in ch2_in:
            n['inst'] = 'bass_bouncy'
            n['velocity'] = min(86, n.get('velocity', 78) + 5)
    else:
        ch1_out = ch1_in

    # 3. Punchy 3-frame ZX pitch-drop drums (chip_kick + chip_snare) on active sections
    drums_out = []
    if blk['src'] != 'C':
        n_bars = int(round(sec_len / bar))
        for b in range(n_bars):
            b0 = b * bar
            drums_out.append(dict(start=b0, kind='chip_kick', channel=2))
            if style['meter'] == [4, 4]:
                drums_out.append(dict(start=b0 + 1.0, kind='chip_snare', channel=1))
                drums_out.append(dict(start=b0 + 2.0, kind='chip_kick', channel=2))
                drums_out.append(dict(start=b0 + 3.0, kind='chip_snare', channel=1))
            elif style['meter'] == [6, 8]:
                drums_out.append(dict(start=b0 + 1.5, kind='chip_snare', channel=1))
            elif style['meter'] == [3, 4]:
                drums_out.append(dict(start=b0 + 2.0, kind='chip_snare', channel=1))
            elif style['meter'] == [2, 4]:
                drums_out.append(dict(start=b0 + 1.0, kind='chip_snare', channel=1))

    cleaned_all = sanitize_echo_clashes(lead_out + ch1_out + ch2_in, chords=chords)
    return cleaned_all, sorted(drums_out, key=lambda x: x['start'])


INSTRUMENT_PROFILE_ORDER = [
    'classic_reed_flute',
    'music_box_celesta',
    'baritone_cello_duet',
    'harpsichord_consort',
    'bowed_swell_echo',
    'demoscene_saw_synth',
]

INSTRUMENT_PROFILES = {
    'classic_reed_flute': dict(label='Singing Flute & Lute (C4–G5)', grooveSnap=True),
    'music_box_celesta': dict(label='High Music-Box Celesta & Harp (C5–C6, +1 oct)', grooveSnap=False),
    'baritone_cello_duet': dict(label='Low Baritone Cello + High Bell Descant (D3–G4, -1 oct)', grooveSnap=True),
    'harpsichord_consort': dict(label='Baroque Plucked Harpsichord Consort (Chiff 8\'+4\')', grooveSnap=False),
    'bowed_swell_echo': dict(label='Bowed Strings / Concertina Swell & Lush Echo', grooveSnap=False),
    'demoscene_saw_synth': dict(label='R13 Analog Sawtooth Synth Bass + Razor Lead', grooveSnap=True),
    'orchestral_journey': dict(label='Multi-Ensemble Chapter Journey (Dynamic Rotation)', grooveSnap=True),
}


def resolve_block_profile(profile_name, blk, blk_idx, total_blocks, style):
    """Resolve the active AY ensemble for a given macrostructure block, supporting per-block overrides and orchestral_journey."""
    override = blk.get('profileOverride') or blk.get('profile')
    if override in INSTRUMENT_PROFILES and override != 'orchestral_journey':
        return override
    if profile_name != 'orchestral_journey':
        return profile_name
    bpm = float(style.get('exactBpm') or style.get('bpm') or 120.0)
    if blk.get('closing') or blk.get('loopAnchor'):
        return 'classic_reed_flute'
    if blk_idx == 0:
        return 'harpsichord_consort'
    if blk['src'] in ('C', 'C_SEQ'):
        return 'bowed_swell_echo'
    if blk.get('registerSwap') == 'baritone_bells' or blk.get('modal') == 'flip':
        return 'baritone_cello_duet'
    if blk.get('climax') or blk['src'] in ('A_SEQ', 'B_SEQ'):
        return 'demoscene_saw_synth' if bpm >= 108.0 else 'harpsichord_consort'
    if blk['src'] == 'B':
        return 'music_box_celesta' if (blk_idx % 2 == 1 and bpm < 134.0) else 'classic_reed_flute'
    return 'classic_reed_flute'


def choose_instrument_profile(style, index=0):
    raw = (style.get('instrumentProfile') or 'auto_diverse').strip()
    if raw in INSTRUMENT_PROFILES:
        return raw
    # Deterministic rotation across all 6 profiles so batches cover every sonic world evenly
    seed_hint = int(style.get('seedHint') or 0)
    rnd_num = int(str(style.get('round') or 0)) if str(style.get('round') or '').isdigit() else 0
    return INSTRUMENT_PROFILE_ORDER[(rnd_num + seed_hint + index) % len(INSTRUMENT_PROFILE_ORDER)]


def clamp_octave_band(pitch, low, high):
    p = int(pitch)
    while p < low:
        p += 12
    while p > high:
        p -= 12
    return p


def choose_phrase_octave_shift(notes, base_offset, target_low, target_high):
    """Choose a single block-wide octave offset so the melody shifts rigidly without breaking intervals mid-phrase."""
    pitches = [int(n['pitch']) + base_offset for n in notes if 'echo' not in n.get('inst', '')]
    if not pitches:
        return base_offset
    min_p, max_p = min(pitches), max(pitches)
    mid_p = 0.5 * (min_p + max_p)
    target_mid = 0.5 * (target_low + target_high)
    best_adj = 0
    best_cost = float('inf')
    for adj in (-24, -12, 0, 12, 24):
        over_low = max(0, target_low - (min_p + adj))
        over_high = max(0, (max_p + adj) - target_high)
        cost = over_low * 1.2 + over_high * 1.4 + 0.12 * abs((mid_p + adj) - target_mid)
        if cost < best_cost:
            best_cost = cost
            best_adj = adj
    return base_offset + best_adj


def apply_instrument_profile_block(arr, drm, chords, style, sec_len, blk, cur_root, cur_scale, profile_name):
    """
    Reshape 3-channel octave architecture, 50Hz ADSR/chiff/swell/R13 timbres, climax coupling,
    and drum kit policy for the chosen AY-3-8910 Ensemble Profile.
    """
    if profile_name == 'classic_reed_flute':
        return arr, drm

    bar = style['meter'][0] * 4.0 / style['meter'][1]
    n_bars = max(1, int(round(sec_len / bar)))
    is_climax = bool(blk.get('climax')) or (blk['label'] in ("AA'(var)", "A(+2)→A'(+4)", "AA'(+2st)"))
    is_c_sec = (blk['src'] == 'C')

    lead_notes = sorted([copy.deepcopy(n) for n in arr if n['channel'] == 0], key=lambda x: x['start'])
    ch1_notes = sorted([copy.deepcopy(n) for n in arr if n['channel'] == 1], key=lambda x: x['start'])
    ch2_notes = sorted([copy.deepcopy(n) for n in arr if n['channel'] == 2], key=lambda x: x['start'])

    # 1. HIGH SOPRANO MUSIC-BOX CELESTA & HARP (+1 OCTAVE: Bb4..C#6)
    if profile_name == 'music_box_celesta':
        lead_shift = choose_phrase_octave_shift(lead_notes, 12, 72, 84)
        main_lead = []
        for n in lead_notes:
            n['pitch'] = clamp_octave_band(n['pitch'] + lead_shift, 67, 86)
            n.pop('slideFrom', None)
            n.pop('slideFrames', None)
            if n.get('inst') == 'lead_echo':
                n['inst'] = 'lead_echo_crystal'
                n['velocity'] = min(50, n.get('velocity', 42) + 4)
            else:
                n['inst'] = 'arp_harpsichord' if is_c_sec else 'lead_celesta'
                n['velocity'] = 88
                if abs(n['start'] % (4 * bar)) < 1e-5 and n['pitch'] + 12 <= 93:
                    n['ornament'] = [12, 0]
                else:
                    n.pop('ornament', None)
                main_lead.append(n)

        if is_climax:
            ch1_out = []
            for m in main_lead:
                if m['duration'] < 0.24:
                    continue
                p2 = diatonic_below(m['pitch'], cur_root, cur_scale, steps_down=5)
                p2 = clamp_octave_band(p2, 58, min(77, m['pitch'] - 3))
                if (m['pitch'] - p2) % 12 in (1, 11):
                    p2 = diatonic_below(m['pitch'], cur_root, cur_scale, steps_down=2)
                ch1_out.append(dict(channel=1, pitch=p2, start=m['start'], duration=m['duration'], velocity=70, inst='counter_harp'))
        else:
            ch1_out = []
            for n in ch1_notes:
                mp = active_pitch_at(main_lead, n['start'])
                hi_cap = min(74, (mp - 3) if mp else 74)
                p = clamp_octave_band(n['pitch'] + 12, 58, max(62, hi_cap))
                if mp and (mp - p) % 12 in (1, 11):
                    p = clamp_octave_band(p - 2, 57, max(62, hi_cap))
                n['pitch'] = p
                n['inst'] = 'arp_gentle' if n.get('arp') else 'counter_harp'
                n['velocity'] = min(72, n.get('velocity', 68))
                ch1_out.append(n)

        for n in ch2_notes:
            p = clamp_octave_band(n['pitch'], 40, 52)
            mp = active_pitch_at(main_lead, n['start'])
            if mp and (mp - p) % 12 in (1, 11):
                p = clamp_octave_band(p - 2, 38, 52)
            n['pitch'] = p
            n['inst'] = 'bass_pizzicato'
            n['velocity'] = min(76, n.get('velocity', 76))

        drums_out = []
        if is_climax:
            for b in range(n_bars):
                drums_out.append(dict(start=b * bar, kind='soft_brush', channel=1))
        return sanitize_echo_clashes(lead_notes + ch1_out + ch2_notes, chords=chords), drums_out

    # 2. BARITONE CELLO LEAD (-1 OCTAVE: D3..F#4) + HIGH BELL/FLUTE DESCANT ABOVE (B4..B5)
    if profile_name == 'baritone_cello_duet':
        # If the macrostructure itself asks for a register-swap contrast block, flip briefly to soprano flute relief!
        if blk.get('registerSwap') == 'baritone_bells':
            for n in lead_notes:
                n['pitch'] = clamp_octave_band(n['pitch'], 62, 79)
                if n.get('inst') != 'lead_echo':
                    n['inst'] = 'lead_flute'
            for n in ch2_notes:
                n['pitch'] = clamp_octave_band(n['pitch'], 33, 45)
                n['inst'] = 'bass_warm'
            light = [dict(start=b * bar, kind='soft_tabor', channel=2) for b in range(n_bars)]
            return sorted(lead_notes + ch1_notes + ch2_notes, key=lambda x: (x['start'], x['channel'])), light

        bari_shift = choose_phrase_octave_shift(lead_notes, -12, 50, 64)
        main_bari = []
        for n in lead_notes:
            n['pitch'] = clamp_octave_band(n['pitch'] + bari_shift, 46, 68)
            n.pop('ornament', None)
            if n.get('inst') == 'lead_echo':
                n['velocity'] = 38
            else:
                n['inst'] = 'lead_pluck' if blk['src'] == 'B' else 'lead_baritone_cello'
                n['velocity'] = 92
                main_bari.append(n)

        for n in ch2_notes:
            p = clamp_octave_band(n['pitch'] - 12, 31, 43)
            mp = active_pitch_at(main_bari, n['start'])
            if mp and (mp - p) % 12 in (1, 11):
                p = clamp_octave_band(p - 2, 30, 43)
            n['pitch'] = p
            n['inst'] = 'bass_warm'
            n['velocity'] = min(75, n.get('velocity', 76))

        ch1_out = []
        if is_climax:
            # Regal octave coupling: baritone cello in ChA + singing soprano flute +12st above in ChB!
            for m in main_bari:
                ch1_out.append(dict(
                    channel=1,
                    pitch=clamp_octave_band(m['pitch'] + 12, 64, 79),
                    start=m['start'],
                    duration=m['duration'],
                    velocity=72,
                    inst='lead_flute',
                ))
        else:
            # Shimmering crystal bell/flute descant dancing ABOVE the baritone lead in 71..83
            for ci, ch in enumerate(chords):
                s0, dur = ch['start'], ch['duration']
                s1 = s0 + dur
                tri = ch['triad']
                hi_root = clamp_octave_band(72 + ch['root_pc'], 71, 79)
                tones = sorted({clamp_octave_band(hi_root + iv, 71, 83) for iv in (0, tri[1], tri[2], 12)})
                order = [1, 2, 0, 3, 2, 1, 3, 0]
                t = s0
                k = 0
                step = 1.0 if is_c_sec else 0.5
                while t < s1 - 1e-5:
                    d = min(step, s1 - t)
                    p = tones[order[(k + ci) % len(order)] % len(tones)]
                    mp = active_pitch_at(main_bari, t)
                    if mp is not None and (p - mp) % 12 in (1, 11):
                        p = tones[0]
                    if mp is not None and p < mp + 7:
                        p = min(84, p + 12)
                    inst_b = 'counter_flute' if is_c_sec else ('counter_harp' if k % 2 == 0 else 'counter_flute')
                    ch1_out.append(dict(channel=1, pitch=p, start=t, duration=d, velocity=64 if k % 2 == 0 else 60, inst=inst_b))
                    t += d
                    k += 1

        drums_out = []
        if not is_c_sec:
            for b in range(n_bars):
                b0 = b * bar
                drums_out.append(dict(start=b0, kind='soft_tabor', channel=2))
                if bar >= 3.0:
                    drums_out.append(dict(start=b0 + bar * 0.5, kind='soft_brush', channel=1))
        return sanitize_echo_clashes(lead_notes + ch1_out + ch2_notes, chords=chords), drums_out

    # 3. BAROQUE HARPSICHORD & LUTE CONSORT (Chiff Attack, Mordents, 8'+4' Coupler, Zero Drums)
    if profile_name == 'harpsichord_consort':
        harpsi_shift = choose_phrase_octave_shift(lead_notes, 0, 60, 77)
        main_lead = []
        for i, n in enumerate(lead_notes):
            n['pitch'] = clamp_octave_band(n['pitch'] + harpsi_shift, 56, 81)
            n.pop('slideFrom', None)
            n.pop('slideFrames', None)
            if n.get('inst') == 'lead_echo':
                n['inst'] = 'lead_echo_crystal'
                n['velocity'] = 42
            else:
                n['inst'] = 'lead_harpsichord'
                n['velocity'] = 88
                if n['duration'] >= 0.75 and i % 3 == 0:
                    upper = snap_to_scale(n['pitch'] + 2, cur_root, cur_scale)
                    n['ornament'] = [0, max(1, min(2, upper - n['pitch'])), 0]
                else:
                    n.pop('ornament', None)
                main_lead.append(n)

        if is_climax:
            # Two-manual 8'+4' harpsichord coupler: upper +12st octave stop or crisp baroque 6ths!
            ch1_out = []
            for m in main_lead:
                if m['pitch'] + 12 <= 83:
                    p2 = m['pitch'] + 12
                    vel2 = 64
                else:
                    p2 = diatonic_below(m['pitch'], cur_root, cur_scale, steps_down=5)
                    vel2 = 72
                ch1_out.append(dict(channel=1, pitch=p2, start=m['start'], duration=m['duration'], velocity=vel2, inst='counter_harpsichord'))
        else:
            ch1_out = []
            for n in ch1_notes:
                n['pitch'] = clamp_octave_band(n['pitch'], 50, 69)
                n['inst'] = 'arp_harpsichord' if n.get('arp') else 'counter_harpsichord'
                n['velocity'] = min(74, n.get('velocity', 70))
                ch1_out.append(n)

        for n in ch2_notes:
            n['pitch'] = clamp_octave_band(n['pitch'], 36, 48)
            n['inst'] = 'bass_gentle_bounce'
            n['velocity'] = min(78, n.get('velocity', 78))

        return sanitize_echo_clashes(lead_notes + ch1_out + ch2_notes, chords=chords), []

    # 4. BOWED STRINGS / CONCERTINA SWELL & LUSH ECHO (Slow Fade-In, Tremolo, Legato Glides)
    if profile_name == 'bowed_swell_echo':
        swell_shift = choose_phrase_octave_shift(lead_notes, 0, 62, 79)
        prev_main_p = None
        for n in lead_notes:
            n['pitch'] = clamp_octave_band(n['pitch'] + swell_shift, 58, 83)
            n.pop('ornament', None)
            n.pop('slideFrom', None)
            n.pop('slideFrames', None)
            if n.get('inst') == 'lead_echo':
                n['inst'] = 'lead_echo'
                n['velocity'] = min(54, n.get('velocity', 44) + 7)
            else:
                n['inst'] = 'lead_flute' if is_c_sec else 'lead_bowed_swell'
                n['velocity'] = 89
                if prev_main_p is not None and abs(n['pitch'] - prev_main_p) >= 3 and n['duration'] >= 0.5:
                    step_dir = 1 if n['pitch'] > prev_main_p else -1
                    n['slideFrom'] = n['pitch'] - step_dir * min(3, abs(n['pitch'] - prev_main_p))
                    n['slideFrames'] = 4
                prev_main_p = n['pitch']

        for n in ch1_notes:
            n['pitch'] = clamp_octave_band(n['pitch'], 52, 68)
            if n.get('inst') != 'lead_detuned_double':
                n['inst'] = 'arp_gentle' if n.get('arp') else 'counter_swell_pad'
                n['velocity'] = min(70, n.get('velocity', 68))

        for n in ch2_notes:
            n['pitch'] = clamp_octave_band(n['pitch'], 36, 47)
            n['inst'] = 'bass_warm'
            n['velocity'] = min(77, n.get('velocity', 78))

        drums_out = []
        if not is_c_sec:
            for b in range(n_bars):
                b0 = b * bar
                if is_climax:
                    drums_out.append(dict(start=b0, kind='soft_tabor', channel=2))
                if bar >= 3.0:
                    drums_out.append(dict(start=b0 + bar * 0.5, kind='soft_brush', channel=1))
        return sanitize_echo_clashes(lead_notes + ch1_notes + ch2_notes, chords=chords), drums_out

    # 5. DEMOSCENE R13 ANALOG SAWTOOTH SYNTH BASS + RAZOR SYNTH LEAD
    if profile_name == 'demoscene_saw_synth':
        main_lead = []
        for i, n in enumerate(lead_notes):
            n['pitch'] = clamp_octave_band(n['pitch'], 62, 82)
            if n.get('inst') == 'lead_echo':
                n['velocity'] = 46
            else:
                n['inst'] = 'lead_razor_synth'
                n['velocity'] = 93
                if is_climax and n['duration'] >= 0.75 and i % 4 == 0 and 'slideFrom' not in n:
                    n['ornament'] = [0, 12, 0]
                elif (
                    is_climax
                    and n['duration'] >= 0.75
                    and i % 2 == 1
                    and n['pitch'] <= 74
                    and hw_env_cents_error(n['pitch'], env_div=256) <= 18.0
                    and 'ornament' not in n
                    and 'slideFrom' not in n
                ):
                    # Time-multiplex R13 onto sustained climax lead notes ONLY on sweet-spot pitches (<= 18 cents error)
                    n['inst'] = 'lead_sync_saw'
                main_lead.append(n)

        for n in ch1_notes:
            if n.get('inst') != 'lead_detuned_double':
                n['pitch'] = clamp_octave_band(n['pitch'], 52, 68)
                n['inst'] = 'arp_shimmer' if n.get('arp') else 'arp_harpsichord'
                n['velocity'] = min(74, n.get('velocity', 72))

        for n in ch2_notes:
            ch = next((c for c in chords if c['start'] <= n['start'] < c['start'] + c['duration']), None)
            ch_low = clamp_octave_band(36 + ch['root_pc'], 32, 43) if ch else 36
            is_octave_slap = (n['pitch'] >= ch_low + 10) and (n['duration'] <= 0.80)
            mp = active_pitch_at(main_lead, n['start'])
            if is_octave_slap:
                # Preserve syncopated upper-octave slap jumps (44..56) on punchy square bass, freeing R13 on offbeats!
                p = clamp_octave_band(n['pitch'], 44, 56)
                if mp and (mp - p) % 12 in (1, 11):
                    fifth_off = ch['triad'][2] if ch else 7
                    p = clamp_octave_band(ch_low + 12 + fifth_off, 44, 56)
                    if (mp - p) % 12 in (1, 11):
                        p = clamp_octave_band(ch_low + 12, 44, 56)
                n['pitch'] = p
                n['inst'] = 'bass_bouncy'
                n['velocity'] = 82
            else:
                # Keep R13 sawtooth fundamentals in clean Bb1..G#2 (34..44) to avoid <55 Hz sub-bass grinding!
                p = clamp_octave_band(n['pitch'], 34, 45)
                if mp and (mp - p) % 12 in (1, 11):
                    p = clamp_octave_band(p - 2, 33, 45)
                n['pitch'] = p
                n['inst'] = 'bass_hw_saw'
                n['velocity'] = 84

        drums_out = list(drm)
        if is_climax and not is_c_sec and style['meter'] == [4, 4]:
            for b in range(n_bars):
                b0 = b * bar
                drums_out.append(dict(start=b0 + 0.5, kind='hat', channel=1))
                drums_out.append(dict(start=b0 + 2.5, kind='hat', channel=1))
        return sanitize_echo_clashes(lead_notes + ch1_notes + ch2_notes, chords=chords), sorted(drums_out, key=lambda x: x['start'])

    return arr, drm


def build_contrasting_c_core(core_a_4bars, core_b_4bars, style):
    """Build a lyrical 4-bar C bridge core with broader note values and stepped contour."""
    bar = style['meter'][0] * 4.0 / style['meter'][1]
    minor = is_minor_style(style)
    root = style['root']
    scale = style['scale']
    src = clean_short_phrase(core_b_4bars or core_a_4bars, style, bars=4)
    if not src:
        return []
    # Retrograde-contour with calmer rhythm centered around 5th/4th degree
    pitches = [n['pitch'] for n in src][::-1]
    out = []
    for i, n in enumerate(src):
        raw_p = pitches[i % len(pitches)] + (2 if minor else -2)
        p = snap_to_scale(raw_p, root, scale, allow_leading=minor, allow_dorian=minor)
        while p < 61:
            p += 12
        while p > 78:
            p -= 12
        out.append(dict(n, pitch=p))
    return out


# Balanced mechanical macrostructures combining clear A-hook recognition with genuine B & C contrast (~50% A / 33% B / 17% C).
MACROSTRUCTURES = {
    # 1. Balanced Magicland Rondo: A - B - A(duet) - C(lute) - A(modal) - B(+2st) - A(home)
    'dizzy4_magicland_rondo': [
        dict(src='A', shift=0, modal=None, dec='plain', inst='lead_flute', tex='lute_wave', drums='none', label="AA'(flute)"),
        dict(src='B', shift=0, modal=None, dec='plain', inst='lead_bright', tex='counterpoint_dialogue', drums='gentle_tabor', label="BB'"),
        dict(src='A', shift=0, modal=None, dec='mordents', inst='lead_bright', tex='whittaker_thirds_duet', drums='gentle_tabor', label="AA'(duet)"),
        dict(src='C', shift=0, modal=None, dec='plain', inst='lead_pluck', tex='flute_pedal_sparkle', drums='none', label="CC'(lute)"),
        dict(src='A', shift=0, modal='flip', dec='mordents', inst='lead_flute', tex='lute_wave', drums='none', label="AA'(modal)"),
        dict(src='B', shift=2, modal=None, dec='octave_lift', inst='lead_bright', tex='counterpoint_dialogue', drums='gentle_tabor', label="BB'(+2st)"),
        dict(src='A', shift=0, modal=None, dec='mordents', inst='lead_flute', tex='counterpoint_dialogue', drums='none', closing=True, label="AA'(home)↺"),
    ],
    # 2. Wonderful Dizzy ABAC Squares: AA' - AA'(var) - BB' - CC'(+5st) - AA'(+2st) - BB'(home) - AA'(home)
    'dizzy8_paired_squares': [
        dict(src='A', shift=0, modal=None, dec='plain', inst='lead_flute', tex='counterpoint_dialogue', drums='none', label="AA'"),
        dict(src='A', shift=0, modal=None, dec='octave_lift', inst='lead_bright', tex='lute_wave', drums='gentle_tabor', label="AA'(var)"),
        dict(src='B', shift=0, modal=None, dec='plain', inst='lead_flute', tex='lute_wave', drums='none', label="BB'"),
        dict(src='C', shift=5, modal=None, dec='plain', inst='lead_pluck', tex='flute_pedal_sparkle', drums='none', label="CC'(+5st)"),
        dict(src='A', shift=2, modal=None, dec='mordents', inst='lead_bright', tex='whittaker_thirds_duet', drums='gentle_tabor', label="AA'(+2st)"),
        dict(src='B', shift=0, modal=None, dec='mordents', inst='lead_flute', tex='counterpoint_dialogue', drums='gentle_tabor', label="BB'(home)"),
        dict(src='A', shift=0, modal=None, dec='mordents', inst='lead_flute', tex='lute_wave', drums='none', closing=True, label="AA'(home)↺"),
    ],
    # 3. Champion Dizzy 6 Stepping Sequence (modelled on 5-star track 6B2, enriched with C bridge):
    'dizzy6_stepping_sequence': [
        dict(src='A', shift=0, modal=None, dec='plain', inst='lead_flute', tex='lute_wave', drums='none', label="AA'"),
        dict(src='B', shift=0, modal=None, dec='plain', inst='lead_flute', tex='counterpoint_dialogue', drums='gentle_tabor', label="BB'"),
        dict(src='A', shift=0, modal=None, dec='mordents', inst='lead_bright', tex='counterpoint_dialogue', drums='gentle_tabor', label="AA'(var)"),
        dict(src='A_SEQ', shifts=(2, 4), inst='lead_bright', tex='whittaker_thirds_duet', drums='gentle_tabor', label="A(+2)→A'(+4)"),
        dict(src='C', shift=0, modal=None, dec='plain', inst='lead_pluck', tex='flute_pedal_sparkle', drums='none', label="CC'(lute)"),
        dict(src='A', shift=0, modal='flip', dec='plain', inst='lead_flute', tex='lute_wave', drums='none', label="AA'(modal)"),
        dict(src='A', shift=0, modal=None, dec='octave_lift', inst='lead_flute', tex='counterpoint_dialogue', drums='none', closing=True, label="AA'(home)↺"),
    ],
    # 4. Seymour / Dizzy 3 Song Arch: AA' - BB' - AA'(modal) - CC'(+5st) - AA'(+2st,duet) - AA'(home)
    'seymour_ternary_ballad': [
        dict(src='A', shift=0, modal=None, dec='plain', inst='lead_flute', tex='lute_wave', drums='none', label="AA'(flute)"),
        dict(src='B', shift=0, modal=None, dec='plain', inst='lead_bright', tex='counterpoint_dialogue', drums='gentle_tabor', label="BB'"),
        dict(src='A', shift=0, modal='flip', dec='plain', inst='lead_pluck', tex='flute_pedal_sparkle', drums='none', label="AA'(modal)"),
        dict(src='C', shift=5, modal=None, dec='mordents', inst='lead_flute', tex='lute_wave', drums='none', label="CC'(+5st)"),
        dict(src='A', shift=2, modal=None, dec='octave_lift', inst='lead_bright', tex='whittaker_thirds_duet', drums='gentle_tabor', label="AA'(+2st)"),
        dict(src='A', shift=0, modal=None, dec='mordents', inst='lead_flute', tex='lute_wave', drums='none', closing=True, label="AA'(home)↺"),
    ],
    # --- 6 NEW MACROSTRUCTURES DISCOVERED FROM 95 GAMES IN GAMES_LIB ---
    # 5. Wild West Seymour / Dizzy Y Non-Repeating Overture + Dedicated Loop Point (loopBeat = 8 bars):
    'seymour_overture_loop': [
        dict(src='C', shift=0, modal=None, dec='plain', inst='lead_pluck', tex='flute_pedal_sparkle', drums='none', layer='overture_fanfare', label="Overture(1×)"),
        dict(src='A', shift=0, modal=None, dec='plain', inst='lead_flute', tex='lute_wave', drums='gentle_tabor', loopAnchor=True, label="▶AA'(loop)"),
        dict(src='B', shift=0, modal=None, dec='plain', inst='lead_bright', tex='counterpoint_dialogue', drums='gentle_tabor', label="BB'"),
        dict(src='A', shift=0, modal=None, dec='octave_lift', inst='lead_bright', tex='lute_wave', drums='gentle_tabor', climax=True, label="AA'(var)"),
        dict(src='C', shift=5, modal=None, dec='mordents', inst='lead_pluck', tex='flute_pedal_sparkle', drums='none', label="CC'(+5st)"),
        dict(src='A_SEQ', shifts=(2, 4), inst='lead_bright', tex='whittaker_thirds_duet', drums='gentle_tabor', climax=True, label="A(+2)→A'(+4)"),
        dict(src='A', shift=0, modal=None, dec='mordents', inst='lead_flute', tex='counterpoint_dialogue', drums='gentle_tabor', closing=True, label="AA'(home)↺"),
    ],
    # 6. Dizzy Y: City (Speed Code/DAF) Symmetrical Palindrome Journey (A -> B -> C -> C(+5) -> B(+2 climax) -> A(modal) -> A↺):
    'dizzy_y_palindrome_arch': [
        dict(src='A', shift=0, modal=None, dec='plain', inst='lead_flute', tex='lute_wave', drums='none', label="AA'"),
        dict(src='B', shift=0, modal=None, dec='plain', inst='lead_bright', tex='counterpoint_dialogue', drums='gentle_tabor', label="BB'"),
        dict(src='C', shift=0, modal=None, dec='plain', inst='lead_pluck', tex='flute_pedal_sparkle', drums='none', label="CC'(lute)"),
        dict(src='C', shift=5, modal=None, dec='mordents', inst='lead_flute', tex='whittaker_thirds_duet', drums='gentle_tabor', label="CC'(+5st)"),
        dict(src='B', shift=2, modal=None, dec='octave_lift', inst='lead_bright', tex='lute_wave', drums='gentle_tabor', climax=True, label="BB'(+2,climax)"),
        dict(src='A', shift=0, modal='flip', dec='mordents', inst='lead_flute', tex='lute_wave', drums='none', label="AA'(modal)"),
        dict(src='A', shift=0, modal=None, dec='mordents', inst='lead_flute', tex='counterpoint_dialogue', drums='gentle_tabor', closing=True, label="AA'(home)↺"),
    ],
    # 7. Rob Hubbard (Spellbound) / Melvyn Wright (Druid) Two-Chapter Verse-Chorus Suite ([A+B] couplets + Chapter II):
    'hubbard_adventure_suite': [
        dict(src='AB_COUPLET', shifts=(0, 0), inst='lead_flute', tex='lute_wave', drums='gentle_tabor', label="AB(intro→drop)"),
        dict(src='AB_COUPLET', shifts=(0, 0), inst='lead_bright', tex='counterpoint_dialogue', drums='gentle_tabor', climax=True, label="AB(chorus)"),
        dict(src='C', shift=5, modal=None, dec='plain', inst='lead_pluck', tex='flute_pedal_sparkle', drums='none', label="CC'(ch.II)"),
        dict(src='C_SEQ', shifts=(0, 2), inst='lead_flute', tex='whittaker_thirds_duet', drums='gentle_tabor', label="C(0)→C'(+2)"),
        dict(src='B', shift=4, modal=None, dec='octave_lift', inst='lead_bright', tex='lute_wave', drums='gentle_tabor', climax=True, label="BB'(+4,anthem)"),
        dict(src='A', shift=0, modal='flip', dec='mordents', inst='lead_flute', tex='lute_wave', drums='none', label="AA'(modal)"),
        dict(src='AB_COUPLET', shifts=(0, 0), inst='lead_flute', tex='counterpoint_dialogue', drums='gentle_tabor', closing=True, label="AB(home)↺"),
    ],
    # 8. Solomon's Key #4 (Whittaker) / Dizzy 3000 (Titus Andrew) Escalating Chorus Ratchet (B climbs 0 -> +2 -> +4st as main anthem!):
    'solomon_chorus_escalator': [
        dict(src='A', shift=0, modal=None, dec='plain', inst='lead_flute', tex='lute_wave', drums='none', label="AA'(verse)"),
        dict(src='B', shift=0, modal=None, dec='plain', inst='lead_bright', tex='counterpoint_dialogue', drums='gentle_tabor', label="BB'(chorus)"),
        dict(src='A', shift=2, modal=None, dec='mordents', inst='lead_flute', tex='whittaker_thirds_duet', drums='gentle_tabor', label="AA'(+2st)"),
        dict(src='B', shift=2, modal=None, dec='octave_lift', inst='lead_bright', tex='lute_wave', drums='gentle_tabor', climax=True, label="BB'(+2,climax)"),
        dict(src='C', shift=0, modal=None, dec='plain', inst='lead_pluck', tex='flute_pedal_sparkle', drums='none', label="CC'(breather)"),
        dict(src='B_SEQ', shifts=(2, 4), inst='lead_bright', tex='lute_wave', drums='gentle_tabor', climax=True, label="B(+2)→B'(+4)"),
        dict(src='A', shift=0, modal=None, dec='mordents', inst='lead_flute', tex='counterpoint_dialogue', drums='gentle_tabor', closing=True, label="AA'(home)↺"),
    ],
    # 9. Bubble Dizzy MOD / Fairy Fantasy IT Progressive Layer Passacaglia (1 voice -> 2 voices -> 3 voices -> full ZX drop!):
    'bubble_layer_passacaglia': [
        dict(src='A', shift=0, modal=None, dec='plain', inst='lead_flute', tex='counterpoint_dialogue', drums='none', layer='solo_to_duet', label="AA'(1→2ch)"),
        dict(src='B', shift=0, modal=None, dec='plain', inst='lead_bright', tex='lute_wave', drums='none', layer='bass_no_drums', label="BB'(+bass)"),
        dict(src='A', shift=0, modal=None, dec='octave_lift', inst='lead_bright', tex='lute_wave', drums='gentle_tabor', climax=True, label="AA'(full drop)"),
        dict(src='C', shift=5, modal=None, dec='plain', inst='lead_pluck', tex='flute_pedal_sparkle', drums='none', label="CC'(+5st)"),
        dict(src='A_SEQ', shifts=(2, 4), inst='lead_bright', tex='whittaker_thirds_duet', drums='gentle_tabor', climax=True, label="A(+2)→A'(+4)"),
        dict(src='B', shift=0, modal='flip', dec='mordents', inst='lead_flute', tex='counterpoint_dialogue', drums='gentle_tabor', label="BB'(modal)"),
        dict(src='A', shift=0, modal=None, dec='mordents', inst='lead_flute', tex='lute_wave', drums='gentle_tabor', closing=True, label="AA'(home)↺"),
    ],
    # 10. Wild West Seymour Act 1 / Zombi #2 Baritone-Lead (-12st) & High Crystal Bells Episode:
    'whittaker_baritone_bell_swap': [
        dict(src='A', shift=0, modal=None, dec='plain', inst='lead_flute', tex='lute_wave', drums='none', label="AA'"),
        dict(src='B', shift=0, modal=None, dec='plain', inst='lead_bright', tex='counterpoint_dialogue', drums='gentle_tabor', label="BB'"),
        dict(src='A', shift=0, modal=None, dec='plain', inst='lead_pluck', tex='lute_wave', drums='gentle_tabor', registerSwap='baritone_bells', label="AA'(bari+bells)"),
        dict(src='C', shift=5, modal=None, dec='plain', inst='lead_pluck', tex='flute_pedal_sparkle', drums='none', label="CC'(+5st)"),
        dict(src='A_SEQ', shifts=(2, 4), inst='lead_bright', tex='whittaker_thirds_duet', drums='gentle_tabor', climax=True, label="A(+2)→A'(+4)"),
        dict(src='B', shift=2, modal=None, dec='octave_lift', inst='lead_bright', tex='counterpoint_dialogue', drums='gentle_tabor', climax=True, label="BB'(+2st)"),
        dict(src='A', shift=0, modal=None, dec='mordents', inst='lead_flute', tex='lute_wave', drums='gentle_tabor', closing=True, label="AA'(home)↺"),
    ],
}

LEGACY_FORM_MAP = {
    'whittaker_rondo_mod2': 'dizzy4_magicland_rondo',
    'magicland_jig_swap': 'dizzy4_magicland_rondo',
    'yolkfolk_stepup': 'dizzy6_stepping_sequence',
    'wonderful_modal_arch': 'dizzy8_paired_squares',
}


def choose_macrostructure(style, index=0):
    f = style.get('form')
    if f in MACROSTRUCTURES:
        return f
    if f in LEGACY_FORM_MAP and f in ('yolkfolk_stepup', 'wonderful_modal_arch'):
        return LEGACY_FORM_MAP[f]
    names = ['dizzy8_paired_squares', 'dizzy6_stepping_sequence']
    return names[index % len(names)]


def normalize_cue_sheet(cue_sheet, macro_blocks):
    """Build a normalized list of macrostructure blocks from an optional scene cueSheet specification."""
    if not isinstance(cue_sheet, list) or not cue_sheet:
        return [copy.deepcopy(b) for b in macro_blocks]
    normalized = []
    for idx, item in enumerate(cue_sheet):
        if not isinstance(item, dict):
            continue
        tmpl = copy.deepcopy(macro_blocks[idx % len(macro_blocks)])
        src = item.get('src', tmpl['src'])
        if src not in ('A', 'B', 'C', 'A_SEQ', 'B_SEQ', 'C_SEQ', 'AB_COUPLET'):
            src = 'A'
        tmpl['src'] = src
        if src in ('A_SEQ', 'B_SEQ', 'C_SEQ', 'AB_COUPLET'):
            shifts = item.get('shifts', tmpl.get('shifts', (0, 2)))
            tmpl['shifts'] = (int(shifts[0]), int(shifts[1])) if isinstance(shifts, (list, tuple)) and len(shifts) >= 2 else (0, 2)
            tmpl.pop('shift', None)
        else:
            tmpl['shift'] = int(item.get('shift', tmpl.get('shift', 0)))
            tmpl.pop('shifts', None)
        for opt_k in ('modal', 'dec', 'inst', 'tex', 'drums', 'layer', 'registerSwap', 'climax', 'loopAnchor', 'closing'):
            if opt_k in item:
                tmpl[opt_k] = item[opt_k]
        prof_ov = item.get('profileOverride') or item.get('profile') or item.get('ensemble')
        if prof_ov in INSTRUMENT_PROFILES:
            tmpl['profileOverride'] = prof_ov
        bars_req = int(item.get('bars', 8))
        tmpl['bars'] = 4 if bars_req == 4 else 8
        tmpl['label'] = str(item.get('label') or tmpl.get('label') or f'Ch.{idx + 1}')[:40]
        normalized.append(tmpl)
    if normalized and not any(b.get('closing') for b in normalized):
        normalized[-1]['closing'] = True
    return normalized or [copy.deepcopy(b) for b in macro_blocks]


def compose_full_piece(core_a_raw, core_b_raw, style, index=0, chroma_a=None, chroma_b=None, theme_c_raw=None):
    """Build a rock-solid 70-105s looped 3-channel AY track by mechanically transforming a short 4-bar core."""
    work_style = copy.deepcopy(style)
    frame_rate = float(work_style.get('frameRate') or 50.0)
    if not (24.0 <= frame_rate <= 120.0):
        frame_rate = 50.0
    work_style['frameRate'] = round(frame_rate, 6)
    exact_bpm = work_style.get('exactBpm') or snap_tracker_bpm(work_style['bpm'], work_style['meter'], frame_rate=frame_rate)
    work_style['exactBpm'] = exact_bpm
    work_style['bpm'] = int(round(exact_bpm))

    bar = work_style['meter'][0] * 4.0 / work_style['meter'][1]
    minor = is_minor_style(work_style)
    pitch_range = (work_style.get('pitchRange', [60, 79])[0], min(work_style.get('pitchRange', [60, 79])[1], 80))

    feature_mode = work_style.get('featureMode', 'synergy')
    rich_harm = (feature_mode == 'harmony')
    profile_name = choose_instrument_profile(work_style, index=index)
    work_style['instrumentProfile'] = profile_name
    profile_cfg = INSTRUMENT_PROFILES[profile_name]
    archetype = work_style.get('seedArchetype', '')

    # Build rhymed 8-bar periods [4b + 4b] from short 4-bar cores A, B, and C!
    period_a_base = build_rhymed_period([n for n in core_a_raw if n['start'] < 4 * bar], work_style, role='A')
    b_src = [n for n in (core_b_raw or []) if n['start'] < 4 * bar]
    if len(b_src) < 6 or not phrases_are_distinct(period_a_base, b_src, bar):
        b_src = build_contrasting_b_core(core_a_raw, work_style)
    period_b_base = build_rhymed_period(b_src, work_style, role='B')

    c_src = [n for n in (theme_c_raw or []) if n['start'] < 4 * bar]
    if len(c_src) < 6 or not phrases_are_distinct(period_a_base, c_src, bar) or not phrases_are_distinct(period_b_base, c_src, bar):
        c_src = build_contrasting_c_core(core_a_raw, b_src, work_style)
    period_c_base = build_rhymed_period(c_src, work_style, role='B')

    if feature_mode in ('groove', 'synergy'):
        allow_snap = bool(profile_cfg.get('grooveSnap', True)) and (archetype not in ('lyrical_cantilena', 'baroque_motor_16th', 'courtly_waltz_3_4'))
        allow_ant = archetype not in ('baroque_motor_16th', 'courtly_waltz_3_4')
        period_a = sculpt_groove_period(period_a_base, work_style, allow_dotted_snap=allow_snap, allow_anticipation=allow_ant)
        period_b = sculpt_groove_period(period_b_base, work_style, allow_dotted_snap=allow_snap, allow_anticipation=allow_ant)
        period_c = sculpt_groove_period(period_c_base, work_style, allow_dotted_snap=allow_snap, allow_anticipation=allow_ant)
    else:
        period_a, period_b, period_c = period_a_base, period_b_base, period_c_base

    chords_a = infer_chords_for_section(period_a, work_style, bars=8, role='A', chroma_bars=chroma_a, rich=rich_harm)
    chords_b = infer_chords_for_section(period_b, work_style, bars=8, role='B', chroma_bars=chroma_b, rich=rich_harm)
    chords_c = infer_chords_for_section(period_c, work_style, bars=8, role='B', rich=rich_harm)

    if rich_harm:
        period_a = inflect_melody_to_chords(period_a, chords_a, work_style)
        period_b = inflect_melody_to_chords(period_b, chords_b, work_style)
        period_c = inflect_melody_to_chords(period_c, chords_c, work_style)

    macro_name = choose_macrostructure(work_style, index=index)
    blocks = normalize_cue_sheet(work_style.get('cueSheet'), MACROSTRUCTURES[macro_name])
    if work_style.get('cueSheet'):
        macro_name = 'custom_cue_sheet'
    bass_style = work_style.get('bassStyle') or ('syncopated_folk' if exact_bpm <= 108 else 'octave_bounce')
    if bass_style == 'tracker_env_drive':
        bass_style = 'walking_warm'
    allow_drums = (work_style.get('drums', 'gentle_tabor') != 'none') or (feature_mode in ('drama', 'chipfx', 'synergy'))
    first_pitch = period_a[0]['pitch'] if period_a else work_style['root']
    has_loop_anchor = any(b.get('loopAnchor') for b in blocks)
    loop_beat = 0.0

    all_notes = []
    all_drums = []
    cursor = 0.0
    bar_cursor = 0
    form_labels = []
    block_profiles = []
    chapter_cues = []
    sec_per_beat = 60.0 / exact_bpm

    for blk_idx, blk in enumerate(blocks):
        blk_bars = int(blk.get('bars', 8))
        sec_len = blk_bars * bar
        blk_profile = resolve_block_profile(profile_name, blk, blk_idx, len(blocks), work_style)
        block_profiles.append(blk_profile)
        blk_style = dict(work_style, instrumentProfile=blk_profile)
        if blk.get('loopAnchor'):
            loop_beat = cursor
        nxt_blk = blocks[(blk_idx + 1) % len(blocks)]
        nxt_shift = nxt_blk['shifts'][0] if 'shifts' in nxt_blk else nxt_blk.get('shift', 0)
        next_root_pc = (work_style['root'] + nxt_shift) % 12

        if blk['src'] in ('A_SEQ', 'B_SEQ', 'C_SEQ', 'AB_COUPLET') and blk_bars == 8:
            s1, s2 = blk['shifts']
            half_len = 4 * bar
            if blk['src'] == 'AB_COUPLET':
                src1_m, src1_c = period_a, chords_a
                src2_m, src2_c = period_b, chords_b
            elif blk['src'] == 'B_SEQ':
                src1_m, src1_c = src2_m, src2_c = (period_b, chords_b)
            elif blk['src'] == 'C_SEQ':
                src1_m, src1_c = src2_m, src2_c = (period_c, chords_c)
            else:
                src1_m, src1_c = src2_m, src2_c = (period_a, chords_a)

            a_half1 = [copy.deepcopy(n) for n in src1_m if n['start'] < half_len]
            c_half1 = [copy.deepcopy(c) for c in src1_c if c['start'] < half_len]
            a_half2 = [dict(copy.deepcopy(n), start=n['start'] - half_len) for n in src2_m if n['start'] >= half_len]
            c_half2 = [dict(copy.deepcopy(c), start=c['start'] - half_len) for c in src2_c if c['start'] >= half_len]

            m1, ch1 = transpose_section(a_half1, c_half1, s1, home_root=work_style['root'], pitch_range=pitch_range)
            m2, ch2 = transpose_section(a_half2, c_half2, s2, home_root=work_style['root'], pitch_range=pitch_range)
            mel_blk = m1 + [dict(n, start=n['start'] + half_len) for n in m2]
            ch_blk = ch1 + [dict(c, start=c['start'] + half_len) for c in ch2]

            if blk.get('closing'):
                mel_blk, ch_blk = prepare_loop_tail(mel_blk, ch_blk, first_pitch, work_style)
                m1 = [copy.deepcopy(n) for n in mel_blk if n['start'] < half_len]
                ch1 = [copy.deepcopy(c) for c in ch_blk if c['start'] < half_len]
                m2 = [dict(copy.deepcopy(n), start=n['start'] - half_len) for n in mel_blk if n['start'] >= half_len]
                ch2 = [dict(copy.deepcopy(c), start=c['start'] - half_len) for c in ch_blk if c['start'] >= half_len]

            d_mode = 'gentle_tabor' if (allow_drums and blk.get('drums') == 'gentle_tabor') else 'none'
            arr1, drm1 = arrange_three_channels(
                m1, ch1, blk_style, half_len, texture=blk['tex'], bass_style=bass_style,
                drum_style=d_mode, lead_inst=blk['inst'], cur_root=work_style['root'] + s1, cur_scale=work_style['scale'],
                feature_mode=feature_mode,
            )
            arr2, drm2 = arrange_three_channels(
                m2, ch2, blk_style, half_len, texture=blk['tex'], bass_style=bass_style,
                drum_style=d_mode, lead_inst=blk['inst'], cur_root=work_style['root'] + s2, cur_scale=work_style['scale'],
                feature_mode=feature_mode,
            )
            arr_blk = arr1 + [dict(n, start=n['start'] + half_len) for n in arr2]
            drm_blk = drm1 + [dict(d, start=d['start'] + half_len) for d in drm2]
            if feature_mode == 'drama':
                arr_blk, drm_blk = apply_drama_block(arr_blk, drm_blk, mel_blk, ch_blk, blk_style, sec_len, blk, blk_idx, len(blocks), next_root_pc)
            elif feature_mode in ('chipfx', 'synergy'):
                arr_blk, drm_blk = apply_chipfx_block(arr_blk, drm_blk, mel_blk, ch_blk, blk_style, sec_len, blk)
                arr_blk, drm_blk = apply_instrument_profile_block(arr_blk, drm_blk, ch_blk, blk_style, sec_len, blk, work_style['root'] + s1, work_style['scale'], blk_profile)
                if blk.get('layer'):
                    arr_blk, drm_blk = apply_layer_stage(arr_blk, drm_blk, blk['layer'], blk_style, sec_len)
                elif feature_mode == 'synergy' and blk_idx == 0 and not has_loop_anchor:
                    arr_blk, drm_blk = apply_opening_staging(arr_blk, drm_blk, blk_style, profile_name=blk_profile, index=index)
            elif feature_mode == 'harmony':
                arr_blk, drm_blk = apply_instrument_profile_block(arr_blk, drm_blk, ch_blk, blk_style, sec_len, blk, work_style['root'] + s1, work_style['scale'], blk_profile)
            if blk.get('registerSwap') == 'baritone_bells' and blk_profile != 'baritone_cello_duet':
                arr_blk, drm_blk = apply_baritone_bells_swap(arr_blk, drm_blk, ch_blk, blk_style, sec_len)
            for n in arr_blk:
                n['start'] += cursor
                all_notes.append(n)
            for d in drm_blk:
                d['start'] += cursor
                all_drums.append(d)
        else:
            src_key = 'A' if blk['src'].startswith('A') else ('B' if blk['src'].startswith('B') else 'C')
            base_mel = period_a if src_key == 'A' else (period_b if src_key == 'B' else period_c)
            base_ch = chords_a if src_key == 'A' else (chords_b if src_key == 'B' else chords_c)
            if blk_bars < 8:
                base_mel = [copy.deepcopy(n) for n in base_mel if n['start'] < sec_len]
                for n in base_mel:
                    n['duration'] = min(n['duration'], sec_len - n['start'])
                base_ch = [copy.deepcopy(c) for c in base_ch if c['start'] < sec_len]
            target_minor = (not minor) if blk.get('modal') == 'flip' else None
            shift = blk['shifts'][0] if 'shifts' in blk else blk.get('shift', 0)

            mel_t, ch_t = transpose_section(base_mel, base_ch, shift, target_minor=target_minor, home_root=work_style['root'], pitch_range=pitch_range)
            cur_scale = scale_for_mode(target_minor if target_minor is not None else minor)
            cur_root = work_style['root'] + shift
            if rich_harm and target_minor is not None and blk_bars == 8:
                flip_style = dict(blk_style, root=cur_root, scale=cur_scale, key=('Minor' if target_minor else 'Major'))
                ch_t = infer_chords_for_section(mel_t, flip_style, bars=8, role='A', rich=True)
                mel_t = inflect_melody_to_chords(mel_t, ch_t, flip_style)
            mel_v = decorate_repeat(mel_t, cur_root, cur_scale, mode=blk.get('dec', 'plain'), pitch_range=pitch_range)

            if blk.get('closing') and blk_bars == 8:
                mel_v, ch_t = prepare_loop_tail(mel_v, ch_t, first_pitch, work_style)

            d_mode = 'gentle_tabor' if (allow_drums and blk.get('drums') == 'gentle_tabor') else 'none'
            arr, drm = arrange_three_channels(
                mel_v, ch_t, blk_style, sec_len, texture=blk['tex'], bass_style=bass_style,
                drum_style=d_mode, lead_inst=blk['inst'], cur_root=cur_root, cur_scale=cur_scale,
                feature_mode=feature_mode,
            )
            if feature_mode == 'drama' and blk_bars == 8:
                arr, drm = apply_drama_block(arr, drm, mel_v, ch_t, blk_style, sec_len, blk, blk_idx, len(blocks), next_root_pc)
            elif feature_mode in ('chipfx', 'synergy'):
                arr, drm = apply_chipfx_block(arr, drm, mel_v, ch_t, blk_style, sec_len, blk)
                arr, drm = apply_instrument_profile_block(arr, drm, ch_t, blk_style, sec_len, blk, cur_root, cur_scale, blk_profile)
                if blk.get('layer') and blk_bars == 8:
                    arr, drm = apply_layer_stage(arr, drm, blk['layer'], blk_style, sec_len)
                elif feature_mode == 'synergy' and blk_idx == 0 and not has_loop_anchor and blk_bars == 8:
                    arr, drm = apply_opening_staging(arr, drm, blk_style, profile_name=blk_profile, index=index)
            elif feature_mode == 'harmony':
                arr, drm = apply_instrument_profile_block(arr, drm, ch_t, blk_style, sec_len, blk, cur_root, cur_scale, blk_profile)
            if blk.get('registerSwap') == 'baritone_bells' and blk_profile != 'baritone_cello_duet':
                arr, drm = apply_baritone_bells_swap(arr, drm, ch_t, blk_style, sec_len)

            for n in arr:
                n['start'] += cursor
                all_notes.append(n)
            for d in drm:
                d['start'] += cursor
                all_drums.append(d)

        start_frame = int(round(cursor * sec_per_beat * frame_rate))
        end_frame = int(round((cursor + sec_len) * sec_per_beat * frame_rate))
        chapter_cues.append(dict(
            index=blk_idx,
            label=blk['label'],
            section=blk['src'],
            ensemble=blk_profile,
            startBar=bar_cursor,
            bars=blk_bars,
            startBeat=round(cursor, 4),
            startFrame=start_frame,
            endFrame=end_frame,
            startSec=round(start_frame / frame_rate, 4),
        ))
        form_labels.append(blk['label'])
        cursor += sec_len
        bar_cursor += blk_bars

    # Guard loop-turnaround octave seam when multi-ensemble / custom cueSheet pairs contrasting octave registers
    lead_sorted = sorted([n for n in all_notes if n['channel'] == 0], key=lambda n: n['start'])
    if len(lead_sorted) >= 2:
        loop_target = next((n for n in lead_sorted if n['start'] >= loop_beat - 1e-4), lead_sorted[0])
        tail_note = lead_sorted[-1]
        while tail_note['pitch'] - loop_target['pitch'] > 6 and tail_note['pitch'] - 12 >= 48:
            tail_note['pitch'] -= 12
        while loop_target['pitch'] - tail_note['pitch'] > 6 and tail_note['pitch'] + 12 <= 88:
            tail_note['pitch'] += 12

    total_bars = int(round(cursor / bar))
    work_style['targetBars'] = total_bars
    total_frames = int(round(cursor * sec_per_beat * frame_rate))
    loop_frame = int(round(loop_beat * sec_per_beat * frame_rate))
    beat_step = 1.5 if work_style['meter'] == [6, 8] else 1.0
    beat_frames = [int(round(b_idx * beat_step * sec_per_beat * frame_rate)) for b_idx in range(int(round(cursor / beat_step)))]
    cues = dict(
        frameRate=round(frame_rate, 6),
        exactBpm=exact_bpm,
        framesPerBeat=int(round(beat_step * sec_per_beat * frame_rate)),
        framesPerBar=int(round(bar * sec_per_beat * frame_rate)),
        totalFrames=total_frames,
        loopFrame=loop_frame,
        chapters=chapter_cues,
        beatFrames=beat_frames,
    )
    qc = composition_quality(all_notes, work_style, cursor, period_a_base, loop_beat, period_for_rhyme=period_a)
    return dict(
        style=work_style,
        notes=all_notes,
        drums=all_drums,
        totalBeats=cursor,
        totalBars=total_bars,
        loopBeat=loop_beat,
        frameRate=round(frame_rate, 6),
        cues=cues,
        blockProfiles=block_profiles,
        macrostructure=macro_name,
        instrumentProfile=profile_name,
        formSummary=' → '.join(form_labels),
        qc=qc,
    )


def composition_quality(all_notes, style, total_beats, period_a, loop_beat, period_for_rhyme=None):
    bar = style['meter'][0] * 4.0 / style['meter'][1]
    hook_eval = evaluate_short_hook([n for n in period_a if n['start'] < 4 * bar], style)
    lead = sorted([n for n in all_notes if n['channel'] == 0], key=lambda n: n['start'])
    ch1 = sorted([n for n in all_notes if n['channel'] == 1], key=lambda n: n['start'])
    ch2 = sorted([n for n in all_notes if n['channel'] == 2], key=lambda n: n['start'])

    occ = [
        round(min(1.0, sum(n['duration'] for n in grp) / max(1.0, total_beats)), 3)
        for grp in (lead, ch1, ch2)
    ]
    arp_share = round(sum(n['duration'] for n in ch1 if n.get('arp')) / max(1.0, sum(n['duration'] for n in ch1)), 3)

    # Verify internal hook repetition inside period_a (bars 0..1 == bars 4..5)!
    rhyme_src = period_for_rhyme if period_for_rhyme is not None else period_a
    min_hook_len = 3 if (bar <= 3.0 or style.get('seedArchetype') in ('lyrical_cantilena', 'courtly_waltz_3_4')) else 4
    b01 = [(round(n['start'] * 4), n['pitch']) for n in rhyme_src if 0.0 <= n['start'] < 2 * bar]
    b45 = [(round((n['start'] - 4 * bar) * 4), n['pitch']) for n in rhyme_src if 4 * bar <= n['start'] < 6 * bar]
    hook_rhymed = (len(b01) >= min_hook_len and b01 == b45)

    # 16th-note resolution (0.25 beat) minor-2nd/9th dissonance check across all 3 voice pairs weighted by velocity
    step = 0.25
    lb_clash = 0
    lb_overlap = 0
    pair_clash_w = 0.0
    pair_overlap_w = 0.0
    for i in range(int(total_beats / step)):
        t = i * step
        n0 = active_note_at(lead, t)
        n1 = active_note_at(ch1, t)
        n2 = active_note_at(ch2, t)
        if i % 2 == 0 and n0 is not None and n2 is not None:
            lb_overlap += 1
            if (n0['pitch'] - n2['pitch']) % 12 in (1, 11):
                lb_clash += 1
        for na, nb in ((n0, n2), (n0, n1), (n1, n2)):
            if na is not None and nb is not None:
                w = min(float(na.get('velocity', 80)), float(nb.get('velocity', 80))) / 85.0
                pair_overlap_w += w
                if (na['pitch'] - nb['pitch']) % 12 in (1, 11):
                    pair_clash_w += w
    dissonance = round(lb_clash / max(1, lb_overlap), 3)
    pairwise_dissonance = round(pair_clash_w / max(1e-6, pair_overlap_w), 3) if pair_overlap_w > 0 else 0.0

    loop_target_note = next((n for n in lead if n['start'] >= loop_beat - 1e-4), lead[0] if lead else None)
    seam_jump = abs(lead[-1]['pitch'] - loop_target_note['pitch']) if (len(lead) >= 2 and loop_target_note) else 0

    reasons = []
    if not hook_eval['valid']:
        reasons.append(hook_eval['reason'])
    if not hook_rhymed:
        reasons.append('missing_internal_hook_repeat')
    if occ[1] < 0.55:
        reasons.append('sparse_channel_b')
    if occ[2] < 0.65:
        reasons.append('sparse_bass')
    if arp_share > 0.15:
        reasons.append('excessive_arp_buzz')
    if dissonance > 0.12:
        reasons.append('lead_bass_clash')
    if pairwise_dissonance > 0.10:
        reasons.append('inter_channel_clash')
    if seam_jump > 5:
        reasons.append('rough_loop_seam')

    return dict(
        **{'pass': not reasons},
        reasons=reasons,
        phraseScore=hook_eval.get('score', -99),
        phraseMetrics=hook_eval,
        hookRhymed=hook_rhymed,
        channelOccupancy=occ,
        arpeggioShareChB=arp_share,
        leadBassMinor9thShare=dissonance,
        pairwiseMinor9thShare=pairwise_dissonance,
        loopSeamSemitones=seam_jump,
        totalNotes=len(all_notes),
        leadNotes=len(lead),
        rankCost=round(max(0.0, 15.0 - hook_eval.get('score', 0)) + (dissonance + pairwise_dissonance) * 2.0 + seam_jump * 0.1, 4),
    )
