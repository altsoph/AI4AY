"""Short-core + mechanical macrostructure AY composer modelled on classic Dizzy (3, 4, 6, 8, Seymour) reference forms."""
import collections
import copy
import math

MAJOR_SCALE = [0, 2, 4, 5, 7, 9, 11]
NATURAL_MINOR = [0, 2, 3, 5, 7, 8, 10]
CONSONANT_INTERVALS = {0, 3, 4, 5, 7, 8, 9}
STRONG_CONSONANCES = {0, 3, 4, 7, 8, 9}


def snap_tracker_bpm(bpm, meter):
    """Snap BPM to true 50Hz quarter-beat frame multiples in a relaxed gameplay tempo zone."""
    rate = 50.0
    if meter == [6, 8]:
        clamped = max(115.0, min(140.0, float(bpm)))
        candidates = [60.0 * rate / (2 * f8) for f8 in [11, 12, 13]]  # 136.36, 125.0, 115.38
    else:
        clamped = max(104.0, min(125.0, float(bpm)))
        candidates = [60.0 * rate / fpb for fpb in [24, 25, 26, 28]]  # 125.0, 120.0, 115.38, 107.14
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
    high = min(high, 80)

    core = clean_short_phrase(core_4bars_raw, style, bars=4)
    if not core:
        return []

    # Anchor bar 0 downbeat on a clear triad tone so the hook starts with authority
    if core[0]['start'] > 0.5:
        core[0]['start'] = 0.0
    triad_pcs = [0, 3 if minor else 4, 7] if role == 'A' else [3 if minor else 4, 7, 2, 0]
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
    if not core_4bars or len(core_4bars) < max(8, int(4 * 2.2)):
        return dict(valid=False, score=-100.0, reason='too_few_notes')
    if len(core_4bars) > int(length * 2.3):
        return dict(valid=False, score=-60.0, reason='overly_busy_hook')

    lead = sorted(core_4bars, key=lambda n: n['start'])
    hook_notes = [n for n in lead if n['start'] < 2 * bar]
    ans_notes = [n for n in lead if 2 * bar <= n['start'] < 4 * bar]
    if len(hook_notes) < 4 or len(ans_notes) < 3:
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
    if not (5 <= span <= 15):
        return dict(valid=False, score=-40.0, reason='bad_pitch_span')

    # Reject monotonous single-pitch hammering
    same_runs = sum(1 for a, b, c in zip(pitches, pitches[1:], pitches[2:]) if a == b == c)
    if same_runs > 1:
        return dict(valid=False, score=-35.0, reason='repeated_note_stutter')

    jumps = [abs(b - a) for a, b in zip(pitches, pitches[1:])]
    step_share = sum(1 <= j <= 4 for j in jumps) / max(1, len(jumps))
    large_share = sum(j > 7 for j in jumps) / max(1, len(jumps))
    if large_share > 0.18 or any(j > 12 for j in jumps):
        return dict(valid=False, score=-35.0, reason='excessive_leaps')

    total_n = len(lead)
    dur_counts = collections.Counter(round(n['duration'] * 4) for n in lead)
    entropy = -sum((c / total_n) * math.log2(c / total_n) for c in dur_counts.values())
    dom_dur = max(dur_counts.values()) / total_n
    if dom_dur > (0.86 if style['meter'] == [6, 8] else 0.80):
        return dict(valid=False, score=-32.0, reason='flat_monotonous_rhythm')

    # Bonus when bar 0 and bar 1 (or bar 2) share a catchy rhythmic motif cell
    b_rhy = [[round(n['duration'] * 4) for n in lead if b * bar <= n['start'] < (b + 1) * bar] for b in range(4)]
    cell_bonus = 1.5 if (b_rhy[0] and (b_rhy[0] == b_rhy[2] or b_rhy[0][:2] == b_rhy[1][:2])) else 0.0
    # Penalize literal 1-bar loop 3x
    if len(set(tuple(r) for r in b_rhy)) == 1 and len(set(lead[i]['pitch'] for i in range(len(lead)))) <= 4:
        return dict(valid=False, score=-30.0, reason='trivial_loop')

    score = (
        11.0
        + min(2.2, entropy * 1.3)
        + (1.6 if 7 <= span <= 13 else 0.5)
        + (1.5 if 0.60 <= step_share <= 0.88 else -0.4)
        + cell_bonus
        - large_share * 5.0
        - max_gap * 0.7
    )
    return dict(
        valid=True,
        score=round(score, 3),
        span=span,
        entropy=round(entropy, 3),
        short16thShare=round(sum(n['duration'] <= 0.26 for n in lead) / total_n, 3),
        sustainedShare=round(sum(n['duration'] >= 0.74 for n in lead) / total_n, 3),
        stepShare=round(step_share, 3),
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


def chord_palette(root, minor):
    base = root % 12
    if not minor:
        return [
            dict(name='I', root_pc=(base + 0) % 12, triad=[0, 4, 7], fn='T'),
            dict(name='ii', root_pc=(base + 2) % 12, triad=[0, 3, 7], fn='S'),
            dict(name='iii', root_pc=(base + 4) % 12, triad=[0, 3, 7], fn='T'),
            dict(name='IV', root_pc=(base + 5) % 12, triad=[0, 4, 7], fn='S'),
            dict(name='V', root_pc=(base + 7) % 12, triad=[0, 4, 7], fn='D'),
            dict(name='vi', root_pc=(base + 9) % 12, triad=[0, 3, 7], fn='T'),
        ]
    return [
        dict(name='i', root_pc=(base + 0) % 12, triad=[0, 3, 7], fn='T'),
        dict(name='III', root_pc=(base + 3) % 12, triad=[0, 4, 7], fn='T'),
        dict(name='iv', root_pc=(base + 5) % 12, triad=[0, 3, 7], fn='S'),
        dict(name='IV', root_pc=(base + 5) % 12, triad=[0, 4, 7], fn='S'),
        dict(name='v', root_pc=(base + 7) % 12, triad=[0, 3, 7], fn='D'),
        dict(name='V', root_pc=(base + 7) % 12, triad=[0, 4, 7], fn='D'),
        dict(name='VI', root_pc=(base + 8) % 12, triad=[0, 4, 7], fn='S'),
        dict(name='VII', root_pc=(base + 10) % 12, triad=[0, 4, 7], fn='D'),
    ]


def infer_chords_for_section(melody, style, bars=8, role='A', chroma_bars=None):
    """Harmonize an 8-bar rhymed period so bars 0..1 and bars 4..5 share consistent harmonic identity!"""
    bar = style['meter'][0] * 4.0 / style['meter'][1]
    minor = is_minor_style(style)
    palette = chord_palette(style['root'], minor)
    n_ch = len(palette)

    def transition_bonus(c1, c2):
        n1, n2 = c1['name'], c2['name']
        if n1 == n2:
            return -0.45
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
                elif (pc - ch['root_pc']) % 12 in (1, 6):
                    emit -= w * 2.5
                else:
                    emit -= w * 0.4

            # Structural anchors for classical 8-bar period [I .. V | I .. V-I]
            if b in (0, 4) and role == 'A' and ch['name'] in ('I', 'i'):
                emit += 4.5
            if b == 0 and role == 'B' and ch['name'] in ('III', 'VI', 'IV', 'vi', 'V'):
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
    pickup_p = snap_to_scale(first_pitch - 1 if minor else first_pitch + 2, root, scale, allow_leading=True)
    if abs(pickup_p - first_pitch) > 3 or pickup_p == first_pitch:
        pickup_p = snap_to_scale(first_pitch + 2, root, scale, allow_leading=True)
    trimmed.append(dict(channel=0, pitch=pickup_p, start=b7_start + half, duration=half, velocity=80))
    return trimmed, chords


def active_pitch_at(notes, t):
    for n in notes:
        if n['start'] <= t < n['start'] + n['duration']:
            return n['pitch']
    return None


def arrange_three_channels(melody, chords, style, length, texture='lute_wave', bass_style='octave_bounce', drum_style='none', lead_inst='lead_flute', cur_root=None, cur_scale=None):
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

    # --- CHANNEL C (GENTLE BASS) ---
    for ci, ch in enumerate(chords):
        s0, dur = ch['start'], ch['duration']
        s1 = s0 + dur
        nxt_pc = chords[ci + 1]['root_pc'] if ci + 1 < len(chords) else (eff_root % 12)
        base_low = 36 + ch['root_pc']
        if base_low > 46:
            base_low -= 12
        fifth_iv = ch['triad'][2]
        third_iv = ch['triad'][1]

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

            if texture == 'lute_wave':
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

    return result, drums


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
    if f in LEGACY_FORM_MAP and index % 2 == 0:
        return LEGACY_FORM_MAP[f]
    names = ['dizzy4_magicland_rondo', 'dizzy8_paired_squares', 'dizzy6_stepping_sequence', 'seymour_ternary_ballad']
    return names[index % len(names)]


def compose_full_piece(core_a_raw, core_b_raw, style, index=0, chroma_a=None, chroma_b=None, theme_c_raw=None):
    """Build a rock-solid 70-105s looped 3-channel AY track by mechanically transforming a short 4-bar core."""
    work_style = copy.deepcopy(style)
    exact_bpm = work_style.get('exactBpm') or snap_tracker_bpm(work_style['bpm'], work_style['meter'])
    work_style['exactBpm'] = exact_bpm
    work_style['bpm'] = int(round(exact_bpm))

    bar = work_style['meter'][0] * 4.0 / work_style['meter'][1]
    minor = is_minor_style(work_style)
    pitch_range = (work_style.get('pitchRange', [60, 79])[0], min(work_style.get('pitchRange', [60, 79])[1], 80))

    # Build rhymed 8-bar periods [4b + 4b] from short 4-bar cores A, B, and C!
    period_a = build_rhymed_period([n for n in core_a_raw if n['start'] < 4 * bar], work_style, role='A')
    b_src = [n for n in (core_b_raw or []) if n['start'] < 4 * bar]
    if len(b_src) < 6 or not phrases_are_distinct(period_a, b_src, bar):
        b_src = build_contrasting_b_core(core_a_raw, work_style)
    period_b = build_rhymed_period(b_src, work_style, role='B')

    c_src = [n for n in (theme_c_raw or []) if n['start'] < 4 * bar]
    if len(c_src) < 6 or not phrases_are_distinct(period_a, c_src, bar) or not phrases_are_distinct(period_b, c_src, bar):
        c_src = build_contrasting_c_core(core_a_raw, b_src, work_style)
    period_c = build_rhymed_period(c_src, work_style, role='B')

    chords_a = infer_chords_for_section(period_a, work_style, bars=8, role='A', chroma_bars=chroma_a)
    chords_b = infer_chords_for_section(period_b, work_style, bars=8, role='B', chroma_bars=chroma_b)
    chords_c = infer_chords_for_section(period_c, work_style, bars=8, role='B')

    macro_name = choose_macrostructure(work_style, index=index)
    blocks = MACROSTRUCTURES[macro_name]
    bass_style = work_style.get('bassStyle') or ('syncopated_folk' if exact_bpm <= 108 else 'octave_bounce')
    if bass_style == 'tracker_env_drive':
        bass_style = 'walking_warm'
    allow_drums = work_style.get('drums', 'gentle_tabor') != 'none'
    first_pitch = period_a[0]['pitch'] if period_a else work_style['root']

    all_notes = []
    all_drums = []
    cursor = 0.0
    form_labels = []

    for blk in blocks:
        sec_len = 8 * bar
        if blk['src'] == 'A_SEQ':
            # Whittaker stepping sequence: first 4 bars of A at +2st, second 4 bars (A') at +4st!
            s1, s2 = blk['shifts']
            half_len = 4 * bar
            a_half1 = [copy.deepcopy(n) for n in period_a if n['start'] < half_len]
            c_half1 = [copy.deepcopy(c) for c in chords_a if c['start'] < half_len]
            a_half2 = [dict(copy.deepcopy(n), start=n['start'] - half_len) for n in period_a if n['start'] >= half_len]
            c_half2 = [dict(copy.deepcopy(c), start=c['start'] - half_len) for c in chords_a if c['start'] >= half_len]

            m1, ch1 = transpose_section(a_half1, c_half1, s1, home_root=work_style['root'], pitch_range=pitch_range)
            m2, ch2 = transpose_section(a_half2, c_half2, s2, home_root=work_style['root'], pitch_range=pitch_range)
            d_mode = 'gentle_tabor' if (allow_drums and blk.get('drums') == 'gentle_tabor') else 'none'

            arr1, drm1 = arrange_three_channels(
                m1, ch1, work_style, half_len, texture=blk['tex'], bass_style=bass_style,
                drum_style=d_mode, lead_inst=blk['inst'], cur_root=work_style['root'] + s1, cur_scale=work_style['scale'],
            )
            arr2, drm2 = arrange_three_channels(
                m2, ch2, work_style, half_len, texture=blk['tex'], bass_style=bass_style,
                drum_style=d_mode, lead_inst=blk['inst'], cur_root=work_style['root'] + s2, cur_scale=work_style['scale'],
            )
            for n in arr1:
                n['start'] += cursor
                all_notes.append(n)
            for n in arr2:
                n['start'] += cursor + half_len
                all_notes.append(n)
            for d in drm1:
                d['start'] += cursor
                all_drums.append(d)
            for d in drm2:
                d['start'] += cursor + half_len
                all_drums.append(d)
        else:
            base_mel = period_a if blk['src'] == 'A' else (period_b if blk['src'] == 'B' else period_c)
            base_ch = chords_a if blk['src'] == 'A' else (chords_b if blk['src'] == 'B' else chords_c)
            target_minor = (not minor) if blk.get('modal') == 'flip' else None
            shift = blk.get('shift', 0)

            mel_t, ch_t = transpose_section(base_mel, base_ch, shift, target_minor=target_minor, home_root=work_style['root'], pitch_range=pitch_range)
            cur_scale = scale_for_mode(target_minor if target_minor is not None else minor)
            cur_root = work_style['root'] + shift
            mel_v = decorate_repeat(mel_t, cur_root, cur_scale, mode=blk.get('dec', 'plain'), pitch_range=pitch_range)

            if blk.get('closing'):
                mel_v, ch_t = prepare_loop_tail(mel_v, ch_t, first_pitch, work_style)

            d_mode = 'gentle_tabor' if (allow_drums and blk.get('drums') == 'gentle_tabor') else 'none'
            arr, drm = arrange_three_channels(
                mel_v, ch_t, work_style, sec_len, texture=blk['tex'], bass_style=bass_style,
                drum_style=d_mode, lead_inst=blk['inst'], cur_root=cur_root, cur_scale=cur_scale,
            )
            for n in arr:
                n['start'] += cursor
                all_notes.append(n)
            for d in drm:
                d['start'] += cursor
                all_drums.append(d)

        form_labels.append(blk['label'])
        cursor += sec_len

    total_bars = int(round(cursor / bar))
    work_style['targetBars'] = total_bars
    qc = composition_quality(all_notes, work_style, cursor, period_a, 0.0)
    return dict(
        style=work_style,
        notes=all_notes,
        drums=all_drums,
        totalBeats=cursor,
        totalBars=total_bars,
        loopBeat=0.0,
        macrostructure=macro_name,
        formSummary=' → '.join(form_labels),
        qc=qc,
    )


def composition_quality(all_notes, style, total_beats, period_a, loop_beat):
    bar = style['meter'][0] * 4.0 / style['meter'][1]
    hook_eval = evaluate_short_hook([n for n in period_a if n['start'] < 4 * bar], style)
    lead = sorted([n for n in all_notes if n['channel'] == 0], key=lambda n: n['start'])
    ch1 = [n for n in all_notes if n['channel'] == 1]
    ch2 = [n for n in all_notes if n['channel'] == 2]

    occ = [
        round(min(1.0, sum(n['duration'] for n in grp) / max(1.0, total_beats)), 3)
        for grp in (lead, ch1, ch2)
    ]
    arp_share = round(sum(n['duration'] for n in ch1 if n.get('arp')) / max(1.0, sum(n['duration'] for n in ch1)), 3)

    # Verify internal hook repetition inside period_a (bars 0..1 == bars 4..5)!
    b01 = [(round(n['start'] * 4), n['pitch']) for n in period_a if n['start'] < 2 * bar]
    b45 = [(round((n['start'] - 4 * bar) * 4), n['pitch']) for n in period_a if 4 * bar <= n['start'] < 6 * bar]
    hook_rhymed = (len(b01) >= 4 and b01 == b45)

    step = 0.5
    clash = 0
    overlap = 0
    for i in range(int(total_beats / step)):
        t = i * step
        p0 = active_pitch_at(lead, t)
        p2 = active_pitch_at(ch2, t)
        if p0 is not None and p2 is not None:
            overlap += 1
            if (p0 - p2) % 12 in (1, 11):
                clash += 1
    dissonance = round(clash / max(1, overlap), 3)

    seam_jump = abs(lead[-1]['pitch'] - lead[0]['pitch']) if len(lead) >= 2 else 0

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
        loopSeamSemitones=seam_jump,
        totalNotes=len(all_notes),
        leadNotes=len(lead),
        rankCost=round(max(0.0, 15.0 - hook_eval.get('score', 0)) + dissonance * 3.0 + seam_jump * 0.1, 4),
    )
