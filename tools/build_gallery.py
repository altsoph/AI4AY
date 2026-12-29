"""Build the self-contained English-first AI4AY showcase and 3-channel AY-3-8910 finalists gallery in gallery/ (offline & GitHub Pages ready)."""
import argparse
import collections
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai4ay.storage import Library, read_json
from ai4ay.zx_export import (
    build_cues_fallback,
    generate_z80_player_asm,
    parse_ym_bytes,
    validate_vt2,
    ym_to_ayz,
    ym_to_vt2,
)

EXCLUDED_CAVEATS = {
    'r101-heritage-wonderful-caprice-1',
    'r101-heritage-yolkfolk-ballad-1',
    'r101-sky-clockwork-minuet-1',
    'r105-heritage-harmony-tapestry-lute-air-1',
    'r108-sky-celesta-crystal-carousel-1',
}

# Keep 8 of the highest-rated, most structurally/tonally/metrically diverse classics from Rounds 101-107 (zero duplicate seeds!)
CLASSIC_CURATED_FINALISTS = {
    'r107-sky-bari-velvet-masquerade-1',        # 5★ · C Major · 115 4/4 · whittaker_baritone_bell_swap
    'r107-sky-suite-phantom-galleon-1',         # 5★ · D Minor · 120 4/4 · hubbard_adventure_suite
    'r107-sky-esc-clockwork-bazaar-1',          # 5★ · A Minor · 120 4/4 · solomon_chorus_escalator
    'r107-sky-arch-emerald-causeway-1',         # 5★ · G Major · 120 4/4 · dizzy_y_palindrome_arch
    'r107-heritage-ovt-gaslight-promenade-1',   # 5★ · F Major · 115 4/4 · seymour_overture_loop
    'r106-heritage-synergy-oak-hollow-pastoral-1',  # 5★ · E Minor · 115 4/4 · dizzy6_stepping_sequence
    'r106-heritage-synergy-witchwood-bridge-1', # 4★ · D Minor · 125 6/8 · dizzy8_paired_squares (minor folk jig)
    'r104-heritage-cloud-castle-minuet-1',      # 4★ · Eb Major · 107 3/4 · seymour_ternary_ballad (courtly minuet)
}

ENSEMBLE_MAP = {
    'classic_reed_flute': (
        'Flute & lute',
        'Singing flute & lute (C4–G5)',
        'Флейта и лютня',
        'Певучая флейта и лютня (C4–G5)',
    ),
    'music_box_celesta': (
        'Celesta +1 oct',
        'Music-box celesta & harp (+1 oct, C5–C6)',
        'Челеста +1 окт.',
        'Музыкальная шкатулка и арфа (+1 окт., C5–C6)',
    ),
    'baritone_cello_duet': (
        'Baritone cello −1 oct',
        'Baritone cello (−1 oct, D3–F#4) + high bell descant',
        'Виолончель −1 окт.',
        'Баритон-виолончель (−1 окт.) + высокий дискант',
    ),
    'harpsichord_consort': (
        "Harpsichord 8'+4'",
        "Baroque plucked harpsichord 8'+4' (chiff attack, no drums)",
        "Клавесин 8'+4'",
        "Барочный щипковый клавесин 8'+4' (без ударных)",
    ),
    'bowed_swell_echo': (
        'Bowed swell & echo',
        'Bowed strings fade-in swell, 50 Hz tremolo & lush echo',
        'Смычковый swell',
        'Смычковый fade-in, тремоло 50 Гц и глубокое эхо',
    ),
    'demoscene_saw_synth': (
        'R13 sawtooth synth',
        'Demoscene R13 analog sawtooth synth bass + razor lead',
        'Пила-бас R13',
        'Демосцена · аналоговый пила-бас R13 + острый лид',
    ),
    'orchestral_journey': (
        'Multi-ensemble',
        'Multi-ensemble chapter rotation across structural sections',
        'Смена ансамблей',
        'Поглавная смена ансамблей AY между разделами формы',
    ),
}

MACRO_GENERIC_MAP = {
    'dizzy6_stepping_sequence': ('zx_stepping_sequence', 'Whole-tone stepping sequence (+2 → +4 st)', 'Ступенчатая секвенция (+2 → +4 пт)'),
    'dizzy8_paired_squares': ('zx_paired_squares', 'Paired ABAC squares (+5 st & +2 st shifts)', 'Парные квадраты ABAC (сдвиги +5 и +2 пт)'),
    'dizzy4_magicland_rondo': ('zx_rondo_variation', 'Rondo with 3rds duet & modal shift', 'Рондо с терцовым дуэтом и сменой лада'),
    'whittaker_rondo_mod2': ('zx_rondo_variation', 'Rondo with octave lift & +2 st modulation', 'Рондо с октавным раскрытием и модуляцией +2 пт'),
    'seymour_ternary_ballad': ('zx_ternary_ballad', 'Ternary song arch with subdominant bridge', 'Трёхчастная балладная арка с субдоминантой'),
    'wonderful_modal_arch': ('zx_modal_arch', 'Parallel major/minor arch with +5 st episode', 'Модальная арка с перекраской лада и квартовым сдвигом'),
    'seymour_overture_loop': ('zx_overture_loop', 'Non-repeating overture + dedicated game loop', 'Однократная увертюра + основной игровой цикл'),
    'dizzy_y_palindrome_arch': ('zx_palindrome_arch', 'Symmetrical arch journey (A → B → C → B → A)', 'Зеркальная арка-путешествие (A → B → C → B → A)'),
    'hubbard_adventure_suite': ('zx_adventure_suite', 'Two-chapter verse-chorus suite ([A+B] + Ch. II)', 'Двухчастная сюита со сквозным куплетом-припевом'),
    'solomon_chorus_escalator': ('zx_chorus_escalator', 'Escalating chorus ratchet (0 → +2 → +4 st)', 'Ступенчатый эскалатор припева (0 → +2 → +4 пт)'),
    'bubble_layer_passacaglia': ('zx_layer_passacaglia', 'Progressive 1→2→3 channel passacaglia build', 'Трекерная пассакалия с послойной сборкой каналов'),
    'whittaker_baritone_bell_swap': ('zx_baritone_bell_swap', 'Baritone -12 st episode under high crystal bells', 'Баритоновый переворот регистров под колокольчиками'),
}

ENGLISH_TITLES = {
    'oak-hollow-pastoral': 'Oak Hollow Pastoral',
    'copper-weathervane': 'Copper Weathervane',
    'crimson-alchemist': 'Crimson Alchemist',
    'moonlit-ramparts': 'Moonlit Ramparts',
    'kingfisher-ballad': 'Kingfisher Shore',
    'alchemist-clocktower': 'Stargazer Clocktower',
    'smugglers-cove': "Smuggler's Cove at Dawn",
    'witchwood-bridge': 'Enchanted Brook Bridge',
    'gaslight-promenade': 'Gaslight Park Promenade',
    'neon-catacombs': 'Sparks in the Catacombs',
    'skyship-deck': 'Skyship Quarterdeck',
    'bramble-chase': 'Bramble Trail Chase',
    'windmill-capers': 'Windmill Sail Capers',
    'cloud-castle-minuet': 'Cloud Turret Minuet',
    'willow-brook-air': 'Willow Brook by the Mill',
    'millpond-hornpipe': 'Old Millpond Ford',
    'fantasy-courtyard': 'Sunlit Castle Courtyard',
    'royal-courtyard': 'Royal Castle Courtyard',
    'abbey-undercroft': 'Abbey Undercroft Passage',
    'thimble-fair-jig': 'Thimble Valley Fair',
    'applecart-jig': 'Market Applecart Jig',
    'cobblestone-march': 'Cobblestone Promenade',
    'tapestry-lute-air': 'Tapestry Hall Lute Air',
    'amber-bastion': 'Amber Cliff Bastion',
    'emerald-causeway': 'Emerald Bay Causeway',
    'phantom-galleon': 'Phantom Cove Galleon',
    'clockwork-bazaar': 'Clockmaker Bazaar',
    'frostfire-cavern': 'Frostfire Cavern',
    'velvet-masquerade': 'Velvet Palace Masquerade',
    'starlight-musicbox': 'Observatory Music Box',
    'cathedral-harpsichord': 'Abbey Harpsichord Consort',
    'sunken-cello-elegy': 'Subterranean River Elegy',
    'cyber-citadel-drive': 'Iron Mechanism Citadel',
    'misty-fjord-ballad': 'Misty Fjord Beacon',
    'highland-falcon-jig': 'Heather Hills Falconry Jig',
    'celesta-crystal-carousel': 'Crystal Fairground Carousel',
    'harpsi-velvet-invention': 'Hall of Mirrors Invention',
    'cello-lantern-harbour': 'Lantern Harbour Nocturne',
    'saw-starfighter-gate': 'Orbital Cruiser Gate',
    'swell-meadow-pastoral': 'Evening Wind Over the Moor',
    'flute-corsair-sprint': 'Harbour Rooftop Chase',
    'journey-aurora-express': 'Aurora Mail Express',
    'journey-obsidian-observatory': 'Obsidian Astrolabe',
    'journey-solstice-carillon': 'Solstice Bell Tower',
    'journey-crimson-airship': 'Crimson Airship Regatta',
    'journey-winter-conservatory': 'Winter Glasshouse Suite',
    'saw-neon-switchyard': 'Magneto Switchyard',
    'saw-cobalt-telegraph': 'Cobalt Telegraph Galop',
    'saw-mercury-foundry': 'Mercury Piston Foundry',
    'celesta-frost-orrery': 'Frostwork Planetarium',
    'celesta-porcelain-polka': 'Porcelain Automaton Polka',
    'celesta-silver-menagerie': 'Silver Paper Menagerie',
    'cello-amber-catacombs': 'Amber Salt Catacombs',
    'cello-ironclad-anchor': 'Ironclad Breakwater',
    'cello-briar-gorge': 'Briar Gorge Crossing',
    'harpsi-gilded-astrolabe': 'Gilded Library Toccata',
    'harpsi-scarlet-chaconne': 'Scarlet Staircase Chaconne',
    'harpsi-quicksilver-courante': 'Quicksilver Courante',
    'swell-northern-estuary': 'Northern Tidal Estuary',
    'swell-twilight-viaduct': 'Twilight Stone Viaduct',
    'swell-saffron-mirage': 'Saffron Dune Caravan',
    'saw-hyperion-rail': 'Hyperion Rail Express',
    'saw-vector-hangar': 'Vector Assembly Hangar',
    'saw-plasma-turbine': 'Beacon Plasma Turbine',
    'saw-storm-interceptor': 'Stormfront Interceptor',
    'celesta-glass-planetarium': 'Glass Celestial Globe',
    'celesta-starlight-pavilion': 'Starlight Garden Pavilion',
    'celesta-clockwork-aviary': 'Clockwork Songbird Aviary',
    'celesta-moonstone-carousel': 'Moonstone Watchmaker Box',
    'cello-basalt-harbour': 'Basalt Harbour at Dusk',
    'cello-oak-library': 'Evening in the Oak Library',
    'cello-copper-foundry': 'Old Copper Lockgate',
    'cello-heather-ridge': 'Heather Ridge Crossing',
    'harpsi-amber-gallery': 'Amber Gallery Invention',
    'harpsi-velvet-staircase': 'Grand Hall Passacaglia',
    'harpsi-royal-orangery': 'Royal Orangery Minuet',
    'silver-fountain-gigue': 'Silver Fountain Gigue',
    'swell-emerald-fjord': 'Emerald Northern Fjord',
    'swell-lantern-canal': 'Evening Canal Lanterns',
    'swell-autumn-causeway': 'Autumn Bay Causeway',
    'swell-crimson-horizon': 'Crimson Heather Horizon',
}


def sha256_file(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def find_ffmpeg():
    for cand in [ROOT / '.runtime/ffmpeg.exe', ROOT / '.runtime/ffmpeg', shutil.which('ffmpeg')]:
        if cand and Path(cand).exists():
            return str(cand)
    raise FileNotFoundError('ffmpeg not found in .runtime/ or PATH')


def find_node():
    for cand in [ROOT / '.runtime/node.exe', ROOT / '.runtime/node', shutil.which('node')]:
        if cand and Path(cand).exists():
            return str(cand)
    raise FileNotFoundError('node not found in .runtime/ or PATH')


def load_existing_gallery_tracks(dest: Path) -> list[dict]:
    """Load existing curated finalists (including embedded 3-channel piano-roll notes) when data/ is absent."""
    html_path = dest / 'index.html'
    if html_path.exists():
        html_text = html_path.read_text(encoding='utf8')
        m = re.search(r'<script id="gallery-data" type="application/json">(.*?)</script>', html_text, flags=re.S)
        if m:
            raw = m.group(1).replace('<\\/', '</')
            parsed = json.loads(raw)
            if parsed.get('tracks'):
                return parsed['tracks']
    tracks_path = dest / 'tracks.json'
    if tracks_path.exists():
        return read_json(tracks_path, {}).get('tracks', [])
    return []


def compact_notes_for_roll(gen_record, duration_sec):
    """Extract compact [startSec, durSec, pitch, channel] tuples for the 3-channel canvas piano roll."""
    notes = gen_record.get('notes', [])
    ppq = float(gen_record.get('ppq', 480))
    total_beats = float(gen_record.get('durationBeats') or 1.0)
    if not notes or duration_sec <= 0:
        return []
    sec_per_tick = duration_sec / max(1.0, total_beats * ppq)
    compact = []
    for n in notes:
        s = round(n['t'] * sec_per_tick, 3)
        d = max(0.04, round(n['duration'] * sec_per_tick, 3))
        compact.append([s, d, int(n['pitch']), int(n['channel'])])
    return compact


def find_generated_record(data_dir, track):
    rnd = str(track.get('round', ''))
    if rnd:
        cand = data_dir / f'revision-{rnd}/generated/{track["id"]}.json'
        if cand.exists():
            return read_json(cand, {})
    for p in sorted(data_dir.glob(f'revision-*/generated/{track["id"]}.json')):
        return read_json(p, {})
    return {}


def extract_theme_slug(track_id):
    s = re.sub(r'^r\d+-(?:sky|heritage)-', '', track_id)
    s = re.sub(r'-\d+$', '', s)
    s = re.sub(r'^(?:synergy|chipfx|groove|drama|harmony|ovt|arch|suite|esc|lay|bari)-', '', s)
    return s


def sanitize_ru_text(text):
    """Strip internal prefixes and replace any specific franchise names with generic classic ZX Spectrum phrasing."""
    s = re.sub(r'^\[[^\]]+\]\s*', '', text or '').strip()
    replacements = [
        (r'с ДНК\s+Magicland\s+Dizzy', 'в традициях сказочных игр ZX Spectrum'),
        (r'с ДНК\s+Dizzy\s*\d*', 'по канонам британских приключенческих игр ZX Spectrum'),
        (r'с ДНК\s+Seymour', 'в духе классических британских аркад ZX Spectrum'),
        (r'по композиционной арке\s+Wonderful\s+Dizzy', 'по классической замковой арке ZX Spectrum'),
        (r'в парных квадратах\s+Wonderful\s+Dizzy', 'в форме парных квадратов ABAC'),
        (r'по схеме\s+Dizzy\s*\d*', 'со ступенчатой модуляцией'),
        (r'по мотивам приёмов\s+Dizzy\s*\d*', 'в классической британской чиптюн-традиции'),
        (r'по мотивам фактуры титульной темы\s+Magicland', 'в прозрачной клавесинно-флейтовой фактуре'),
        (r'по рондо\s+Magicland', 'в форме классического рондо с вариациями'),
        (r'Wonderful\s+Dizzy', 'классических приключений ZX Spectrum'),
        (r'Magicland\s+Dizzy', 'британских сказочных игр 8-бит'),
        (r'Magicland', 'классического рондо'),
        (r'Prince of the Yolkfolk', 'британского 8-битного фолка'),
        (r'Yolkfolk', 'старинного фолка'),
        (r'Seymour(?:\s+Goes\s+to\s+Hollywood)?', 'британских 8-битных квестов'),
        (r'Dizzy\s*\d*', 'ZX Spectrum'),
    ]
    for pat, rep in replacements:
        s = re.sub(pat, rep, s, flags=re.I)
    return s


def build_english_brief(key, bpm, meter, source_kind, form_en, feat_mode, inst_prof='classic_reed_flute'):
    if meter == '6/8':
        genre = '6/8 pastoral siciliana' if inst_prof in ('bowed_swell_echo', 'music_box_celesta') else '6/8 British folk jig'
    elif meter == '3/4':
        genre = '3/4 music-box waltz' if inst_prof == 'music_box_celesta' else '3/4 courtly minuet'
    elif meter == '2/4':
        genre = 'Crisp 2/4 clockwork polka' if inst_prof == 'music_box_celesta' else 'Brisk 2/4 chiptune galop'
    elif float(bpm) >= 135:
        genre = 'Brisk 4/4 arcade chiptune'
    elif float(bpm) <= 101:
        genre = 'Atmospheric 4/4 nocturnal ballad'
    else:
        genre = '4/4 British adventure tune'

    origin = 'Transformed 1980s ZX Spectrum motivic seed answered by SkyTNT' if source_kind == 'zx-heritage' else 'Four-bar symbolic MIDI hook generated by SkyTNT'
    prof_tex = {
        'music_box_celesta': 'Voiced +1 octave higher in crystalline celesta bells (C5–C6) over airy harp waves and plucked pizzicato bass without heavy drums.',
        'baritone_cello_duet': 'Full register inversion: warm baritone cello lead (−1 octave, D3–F#4) singing beneath a shimmering high bell descant (B4–B5) and octave flute climax.',
        'harpsichord_consort': "Two-manual baroque harpsichord consort (8'+4' octave coupler) with 20 ms plectrum chiff transients, crisp mordents, and drumless continuo bass.",
        'bowed_swell_echo': 'Slow fade-in bowed strings envelope with 50 Hz amplitude tremolo, 4-frame portamento glides, breathing pad harmony, and lush 2-tap delay echo.',
        'demoscene_saw_synth': 'Driven by phase-locked R13 hardware-envelope analog sawtooth synth bass with syncopated octave slap, free-window R13 lead accents, detuned climax chorus, and 3-frame ZX drums.',
        'orchestral_journey': 'Multi-ensemble chapter orchestration rotating baroque harpsichord, celesta bells, baritone cello, bowed fade-in swell, and R13 sawtooth synth across structural sections.',
    }.get(inst_prof)

    if prof_tex:
        tex = prof_tex
    elif feat_mode == 'synergy':
        tex = 'Arranged with chamber opening drop, hornpipe dotted groove, single-channel tracker delay echo, 50 Hz pitch slides, detuned dual-channel chorus on climax, and 3-frame ZX drums.'
    else:
        tex = 'Three-channel contrapuntal AY arrangement with rhymed 8-bar periods, Whittaker-style thirds duet, gentle walking bass, and seamless loop turnaround.'
    form_phrase = (form_en[0].lower() + form_en[1:]) if form_en else 'looped macrostructure'
    return f'{genre} in {key} at {bpm} BPM. {origin}, expanded via {form_phrase}. {tex}'


def select_finalists(manifest, feedback, max_round=108, data_dir=None):
    fb_tracks = feedback.get('tracks', {})
    picked = []
    for t in manifest.get('tracks', []):
        tid = t['id']
        rnd_str = str(t.get('round', ''))
        if not rnd_str.isdigit() or not (101 <= int(rnd_str) <= max_round):
            continue
        rnd_num = int(rnd_str)
        if tid in EXCLUDED_CAVEATS:
            continue
        if rnd_num <= 107 and tid not in CLASSIC_CURATED_FINALISTS:
            continue
        rev = fb_tracks.get(tid, {})
        rating = int(rev.get('rating') or 0)
        decision = rev.get('decision', '')
        comment = str(rev.get('comment') or '')
        if re.search(r'(?:^|\s)4\s*[-−–]|4\s+с\s+минусом', comment, flags=re.I):
            continue
        if rating >= 4 and decision in ('keep', ''):
            picked.append((rating, decision == 'keep', rnd_num, tid, t, rev))
    picked.sort(key=lambda x: (-x[0], -int(x[1]), -x[2], x[3]))
    if data_dir is not None and len(picked) > 2:
        picked = interleave_for_variety(picked, data_dir)
    return picked


def interleave_for_variety(picked, data_dir):
    """Deterministically interleave finalists for maximal track-to-track contrast in ensemble, octave, theme, meter, tempo, key, and form."""
    enriched = []
    for item in picked:
        rating, is_keep, rnd, tid, t, rev = item
        gen = find_generated_record(data_dir, t)
        st = gen.get('style', {})
        key = st.get('key', t.get('key', 'C Major'))
        mode = 'minor' if 'minor' in key.lower() else 'major'
        meter_arr = st.get('meter') or t.get('meter') or [4, 4]
        meter = f'{meter_arr[0]}/{meter_arr[1]}' if isinstance(meter_arr, list) else str(meter_arr)
        bpm = float(st.get('exactBpm') or st.get('bpm') or t.get('bpm') or 115)
        form = st.get('form') or 'default'
        prof = gen.get('instrumentProfile') or st.get('instrumentProfile') or 'classic_reed_flute'
        slug = extract_theme_slug(tid)
        src = t.get('source', '')
        enriched.append(dict(item=item, rating=rating, rnd=rnd, tid=tid, slug=slug, key=key, mode=mode, meter=meter, bpm=bpm, form=form, prof=prof, src=src))

    # Open with a striking 5-star non-flute ensemble track (e.g. R13 sawtooth synth or baroque harpsichord passacaglia)
    remaining = list(enriched)
    remaining.sort(key=lambda e: (-e['rating'], 0 if e['prof'] == 'demoscene_saw_synth' and e['bpm'] >= 145 else 1, e['tid']))
    ordered = [remaining.pop(0)]

    while remaining:
        # Boost whichever bucket (classic_reed_flute vs specialized ensembles) has more remaining items so they alternate 1:1 across all 20 tracks!
        rem_flute = sum(1 for r in remaining if r['prof'] == 'classic_reed_flute')
        rem_other = len(remaining) - rem_flute

        def score_candidate(cand):
            s = cand['rating'] * 1.4
            if cand['prof'] == 'classic_reed_flute' and rem_flute > rem_other:
                s += 3.0
            elif cand['prof'] != 'classic_reed_flute' and rem_other > rem_flute:
                s += 3.0
            if cand['meter'] != '4/4':
                s += 1.5
            for dist, prev in enumerate(reversed(ordered[-8:]), start=1):
                if cand['slug'] == prev['slug']:
                    s -= 40.0 / dist
                if dist == 1 and cand['prof'] == prev['prof']:
                    s -= 25.0
                elif dist <= 4 and cand['prof'] == prev['prof'] and cand['prof'] != 'classic_reed_flute':
                    s -= 9.0 / dist
                if dist <= 3:
                    w = {1: 1.0, 2: 0.45, 3: 0.2}[dist]
                    if cand['key'] == prev['key']:
                        s -= 11.0 * w
                    if cand['mode'] == prev['mode']:
                        s -= 3.5 * w
                    if cand['form'] == prev['form']:
                        s -= 7.5 * w
                    if cand['src'] == prev['src']:
                        s -= 3.5 * w
                    if abs(cand['bpm'] - prev['bpm']) < 4.0 and cand['meter'] == prev['meter']:
                        s -= 4.5 * w
                    if cand['meter'] != prev['meter'] and dist == 1:
                        s += 2.2
            return (round(s, 4), cand['rating'], cand['tid'])

        best = max(remaining, key=score_candidate)
        remaining.remove(best)
        ordered.append(best)

    return [e['item'] for e in ordered]


HTML_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI4AY · 3-Channel AY-3-8910 / YM2149 Chiptune Workstation &amp; Gallery</title>
<meta name="description" content="Local neural + algorithmic music composition for the 3-channel AY-3-8910 / YM2149 chip: curated ZX Spectrum chiptune gallery, live 3-channel piano roll, YM6 hardware register streams, and architecture overview.">
<meta name="theme-color" content="#18191b">
<link rel="canonical" href="https://altsoph.github.io/AI4AY/">
<meta property="og:type" content="website">
<meta property="og:site_name" content="AI4AY">
<meta property="og:url" content="https://altsoph.github.io/AI4AY/">
<meta property="og:title" content="AI4AY · 3-Channel AY-3-8910 / YM2149 Chiptune Workstation &amp; Gallery">
<meta property="og:description" content="Neural + algorithmic 3-channel ZX Spectrum chiptune workstation: __FINALIST_COUNT__ curated finalists, live 3-channel piano roll, 6 AY ensembles, 50 Hz YM6 register streams, and Ayumi emulation.">
<meta property="og:image" content="https://altsoph.github.io/AI4AY/og-preview.png">
<meta property="og:image:type" content="image/png">
<meta property="og:image:width" content="1280">
<meta property="og:image:height" content="640">
<meta property="og:image:alt" content="AI4AY 3-channel AY-3-8910 chiptune workstation logo and piano roll preview">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="AI4AY · 3-Channel AY-3-8910 / YM2149 Chiptune Workstation &amp; Gallery">
<meta name="twitter:description" content="Neural + algorithmic 3-channel ZX Spectrum chiptune workstation: __FINALIST_COUNT__ curated finalists, live 3-channel piano roll, 6 AY ensembles, 50 Hz YM6 register streams, and Ayumi emulation.">
<meta name="twitter:image" content="https://altsoph.github.io/AI4AY/og-preview.png">
<meta name="twitter:image:alt" content="AI4AY 3-channel AY-3-8910 chiptune workstation logo and piano roll preview">
<link rel="icon" href="favicon.svg" type="image/svg+xml">
<link rel="icon" href="favicon.ico" sizes="any">
<link rel="icon" type="image/png" sizes="32x32" href="icon-32.png">
<link rel="apple-touch-icon" href="logo-256.png">
<style>
:root {
  color-scheme: dark;
  --bg: #18191b;
  --panel: #202225;
  --surface: #26282c;
  --line: #393c40;
  --line-strong: #55595f;
  --text: #eeeff0;
  --ink-2: #d0d3d8;
  --muted: #b0b4ba;
  --gold: #e4ba79;
  --mint: #97c8bb;
  --copper: #d49a89;
  font: 14px/1.55 "Segoe UI", system-ui, -apple-system, sans-serif;
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text); }
a { color: var(--gold); text-decoration: none; }
a:hover { text-decoration: underline; text-underline-offset: 4px; }
button, select, input { font: inherit; color: inherit; }
button, select {
  background: var(--surface);
  border: 1px solid var(--line-strong);
  border-radius: 4px;
  min-height: 32px;
  padding: 4px 12px;
  cursor: pointer;
  transition: background-color 140ms cubic-bezier(0.22, 1, 0.36, 1), border-color 140ms cubic-bezier(0.22, 1, 0.36, 1);
}
button:hover, select:hover { background: #32353a; border-color: #898e95; }
button:focus-visible, select:focus-visible, input:focus-visible, a:focus-visible {
  outline: 2px solid var(--gold);
  outline-offset: 2px;
}
input[type=range], input[type=checkbox] { accent-color: var(--gold); }
code, pre { font-family: "Consolas", ui-monospace, SFMono-Regular, monospace; }

.container { max-width: 1360px; margin: 0 auto; padding: 0 24px; }

.masthead { border-bottom: 1px solid var(--line); }
.masthead-inner {
  min-height: 64px;
  padding-top: 12px;
  padding-bottom: 12px;
  display: flex;
  align-items: center;
  gap: 20px;
  flex-wrap: wrap;
}
.brand-lockup {
  display: inline-flex;
  align-items: center;
  gap: 12px;
  color: var(--text);
  text-decoration: none;
}
.brand-lockup:hover { text-decoration: none; }
.brand-logo {
  width: 32px;
  height: 32px;
  display: block;
  image-rendering: pixelated;
  flex-shrink: 0;
}
.brand { font: 600 22px/1.2 "Consolas", ui-monospace, monospace; letter-spacing: -0.02em; color: var(--text); }
.tagline { color: var(--muted); font-size: 13px; }
.nav-links { margin-left: auto; display: flex; align-items: center; gap: 20px; font-size: 13px; flex-wrap: wrap; }
.nav-links a { color: var(--ink-2); }
.nav-links a:hover { color: var(--gold); }
.lang-wrap { display: flex; align-items: center; gap: 8px; }

.hero {
  padding: 32px 0 24px;
  border-bottom: 1px solid var(--line);
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr);
  gap: 32px;
  align-items: end;
}
.hero h1 {
  margin: 0 0 12px;
  font-size: 24px;
  font-weight: 600;
  line-height: 1.3;
  letter-spacing: -0.01em;
}
.hero p {
  margin: 0;
  color: var(--ink-2);
  font-size: 14px;
  line-height: 1.6;
  max-width: 72ch;
}
.metrics-strip {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px 24px;
  padding-left: 24px;
  border-left: 1px solid var(--line);
}
.metric-val {
  display: block;
  font: 600 18px/1.25 "Consolas", ui-monospace, monospace;
  color: var(--text);
  font-variant-numeric: tabular-nums;
}
.metric-lbl {
  display: block;
  font-size: 12px;
  color: var(--muted);
  margin-top: 4px;
}

.gallery-grid {
  padding: 24px 0 40px;
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.15fr);
  gap: 32px;
  align-items: start;
  border-bottom: 1px solid var(--line);
}

.list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--line);
  flex-wrap: wrap;
}
.filter-bar { display: flex; flex-wrap: wrap; gap: 8px; }
.filter-bar button { font-size: 12px; min-height: 28px; padding: 4px 12px; }
.filter-bar button[aria-pressed="true"] {
  color: var(--gold);
  border-color: var(--gold);
  background: #2d2a24;
}
.count-label { font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }

.track-list {
  margin: 0;
  padding: 0;
  max-height: 680px;
  overflow-y: auto;
  scrollbar-width: thin;
}
.track-row {
  width: 100%;
  display: grid;
  grid-template-columns: 32px minmax(0, 1fr) auto;
  gap: 12px;
  align-items: baseline;
  text-align: left;
  background: transparent;
  border: 0;
  border-bottom: 1px solid var(--line);
  border-radius: 0;
  padding: 12px 8px;
}
.track-row:hover { background: #202226; }
.track-row[aria-current="true"] {
  background: #2b2822;
  border-bottom-color: var(--gold);
}
.row-idx { font: 12px "Consolas", ui-monospace, monospace; color: var(--muted); font-variant-numeric: tabular-nums; }
.track-row[aria-current="true"] .row-idx { color: var(--gold); }
.row-title { font-size: 14px; font-weight: 500; color: var(--text); display: block; }
.row-sub { font-size: 12px; color: var(--muted); display: block; margin-top: 4px; }
.row-meta {
  font: 12px "Consolas", ui-monospace, monospace;
  color: var(--ink-2);
  text-align: right;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.row-score { color: var(--gold); }

.stage {
  position: sticky;
  top: 20px;
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 20px;
}
.stage-top { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; }
.stage-kicker { font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }
.stage h2 { margin: 4px 0 8px; font-size: 20px; font-weight: 600; line-height: 1.3; }
.stage-brief { margin: 0 0 12px; font-size: 13px; color: var(--ink-2); line-height: 1.55; }
.spec-line {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  font-size: 12px;
  color: var(--muted);
  padding: 8px 0;
  border-top: 1px solid var(--line);
  border-bottom: 1px solid var(--line);
  font-variant-numeric: tabular-nums;
}
.spec-line strong { color: var(--text); font-weight: 500; }

.roll-box {
  margin-top: 16px;
  height: 152px;
  position: relative;
  background: #151618;
  border: 1px solid var(--line);
  border-radius: 4px;
  overflow: hidden;
  cursor: pointer;
}
#roll { width: 100%; height: 100%; display: block; }
.playhead {
  position: absolute;
  top: 24px;
  bottom: 0;
  width: 1px;
  background: var(--text);
  pointer-events: none;
}
.legend {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  font-size: 12px;
  margin: 8px 0 12px;
  color: var(--muted);
}
.dot { display: inline-block; width: 8px; height: 8px; border-radius: 2px; margin-right: 8px; vertical-align: middle; }

.form-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin: 12px 0 16px;
}
.sec-btn {
  font: 12px "Consolas", ui-monospace, monospace;
  min-height: 28px;
  padding: 4px 8px;
  background: #1b1d20;
  border-color: var(--line);
  color: var(--muted);
}
.sec-btn[data-active="true"] {
  color: var(--gold);
  border-color: var(--gold);
  background: #2b2822;
}

.transport { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.primary {
  background: #e2e0db;
  color: #18191b;
  border-color: #e2e0db;
  font-weight: 600;
  min-width: 108px;
}
.primary:hover { background: #f3f1ec; border-color: #f3f1ec; }
.loop-toggle { margin-left: auto; display: flex; align-items: center; gap: 8px; font-size: 12px; color: var(--ink-2); cursor: pointer; }

.seek-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 12px 0 16px;
  font: 12px "Consolas", ui-monospace, monospace;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.seek-row input { flex: 1; margin: 0; }

.downloads {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  padding-top: 12px;
  border-top: 1px solid var(--line);
  font-size: 12px;
}

.docs-section {
  padding: 40px 0;
  border-bottom: 1px solid var(--line);
}
.docs-section h2 {
  margin: 0 0 20px;
  font-size: 20px;
  font-weight: 600;
  line-height: 1.3;
}
.docs-cols {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 32px 48px;
}
.doc-block h3 {
  margin: 0 0 8px;
  font-size: 15px;
  font-weight: 600;
  color: var(--text);
}
.doc-block p {
  margin: 0 0 12px;
  font-size: 14px;
  color: var(--ink-2);
  line-height: 1.6;
}
.doc-block ul {
  margin: 0;
  padding-left: 18px;
  color: var(--ink-2);
  font-size: 13px;
  line-height: 1.65;
}
.doc-block li { margin-bottom: 8px; }
.doc-block code {
  background: #232529;
  padding: 0 4px;
  border-radius: 4px;
  font-size: 12px;
  color: var(--text);
}

.code-block {
  background: #141517;
  border: 1px solid var(--line);
  border-radius: 4px;
  padding: 16px;
  margin: 12px 0 0;
  font-size: 13px;
  line-height: 1.55;
  color: var(--ink-2);
  overflow-x: auto;
}

footer {
  padding: 24px 0 40px;
  color: var(--muted);
  font-size: 12px;
  display: flex;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
}

@media (max-width: 960px) {
  .hero { grid-template-columns: minmax(0, 1fr); gap: 20px; }
  .metrics-strip { border-left: 0; padding-left: 0; border-top: 1px solid var(--line); padding-top: 16px; }
  .gallery-grid { grid-template-columns: minmax(0, 1fr); gap: 24px; }
  .stage { position: static; order: -1; min-width: 0; }
  .docs-cols { grid-template-columns: minmax(0, 1fr); gap: 24px; }
  .doc-block { min-width: 0; }
  .track-list { max-height: 420px; }
}
@media (prefers-reduced-motion: reduce) {
  * { transition: none !important; }
}
</style>
</head>
<body>
<header class="masthead">
  <div class="container masthead-inner">
    <a href="#" class="brand-lockup">
      <img src="favicon.svg" width="32" height="32" alt="" class="brand-logo">
      <span class="brand">AI4AY</span>
    </a>
    <span class="tagline" data-en="Neural + algorithmic 3-channel AY-3-8910 / YM2149 workstation" data-ru="Нейросетевая и алгоритмическая мастерская музыки для 3-канального чипа AY-3-8910 / YM2149">Neural + algorithmic 3-channel AY-3-8910 / YM2149 workstation</span>
    <nav class="nav-links" aria-label="Primary">
      <a href="#gallery" data-en="Gallery" data-ru="Галерея">Gallery</a>
      <a href="#architecture" data-en="How it works" data-ru="Как это устроено">How it works</a>
      <a href="#run-locally" data-en="Run locally" data-ru="Локальный запуск">Run locally</a>
      <a href="https://github.com/altsoph/AI4AY" target="_blank" rel="noopener">GitHub</a>
      <span class="lang-wrap">
        <select id="lang" aria-label="Language">
          <option value="en" selected>EN</option>
          <option value="ru">RU</option>
        </select>
      </span>
    </nav>
  </div>
</header>

<div class="container">
  <section class="hero" aria-label="Overview">
    <div>
      <h1 data-en="Three-channel ZX Spectrum chiptunes built from short neural hooks and mechanical game macrostructures"
          data-ru="Трёхканальная музыка для ZX Spectrum (AY-3-8910) из коротких нейросетевых хуков и механических игровых макроструктур">Three-channel ZX Spectrum chiptunes built from short neural hooks and mechanical game macrostructures</h1>
      <p data-en="AI4AY generates concise 4-bar symbolic MIDI hooks locally on GPU across 11 melodic seed archetypes (SkyTNT and transformed motivic seeds inspired by classic 1980s ZX Spectrum games), expands them into 49–143 second seamlessly looped macrostructures, and voices them across seven 3-channel AY-3-8910 ensemble modes (six dedicated timbral &amp; octave ensembles plus multi-ensemble chapter rotation, rendered via cycle-accurate Ayumi stereo emulation)."
         data-ru="AI4AY генерирует локально на GPU короткие 4-тактовые символьные хуки по 11 мелодическим архетипам (SkyTNT и трансформированные мотивные зёрна по канонам классических игр ZX Spectrum 1980-х), разворачивает их в зацикленные 49–143-секундные формы и озвучивает в семи режимах ансамблей чипа AY-3-8910 (шесть контрастных темброво-октавных ансамблей и поглавная смена ансамблей, стереорендер Ayumi).">AI4AY generates concise 4-bar symbolic MIDI hooks locally on GPU across 11 melodic seed archetypes (SkyTNT and transformed motivic seeds inspired by classic 1980s ZX Spectrum games), expands them into 49–143 second seamlessly looped macrostructures, and voices them across seven 3-channel AY-3-8910 ensemble modes (six dedicated timbral &amp; octave ensembles plus multi-ensemble chapter rotation, rendered via cycle-accurate Ayumi stereo emulation).</p>
    </div>
    <div class="metrics-strip">
      <div>
        <span class="metric-val" id="hero-count">__FINALIST_COUNT__</span>
        <span class="metric-lbl" data-en="Curated finalists (MP3 · YM6 · MIDI)" data-ru="Отобранных финалистов (MP3 · YM6 · MIDI)">Curated finalists (MP3 · YM6 · MIDI)</span>
      </div>
      <div>
        <span class="metric-val">7 AY ensemble modes</span>
        <span class="metric-lbl" data-en="6 ensembles + chapter rotation · __KEY_COUNT__ keys" data-ru="6 ансамблей + смена по главам · __KEY_COUNT__ тональностей">6 ensembles + chapter rotation · __KEY_COUNT__ keys</span>
      </div>
      <div>
        <span class="metric-val">1.7734 MHz · 50 Hz</span>
        <span class="metric-lbl" data-en="ZX Spectrum 128K clock · YM6 registers" data-ru="Тактовая частота ZX Spectrum · регистры YM6">ZX Spectrum 128K clock · YM6 registers</span>
      </div>
      <div>
        <span class="metric-val">3 PSG voices</span>
        <span class="metric-lbl" data-en="Zero samples · Pure square + noise synthesis" data-ru="Без сэмплов · Чистый синтез меандра и шума">Zero samples · Pure square + noise synthesis</span>
      </div>
    </div>
  </section>

  <section id="gallery" class="gallery-grid" aria-label="Finalists gallery">
    <div>
      <div class="list-head">
        <div class="filter-bar" role="group" aria-label="Track filter">
          <button type="button" data-filter="all" aria-pressed="true" data-en="All" data-ru="Все">All</button>
          <button type="button" data-filter="five" data-en="5★ top picks" data-ru="Только 5★">5★ top picks</button>
          <button type="button" data-filter="skytnt">SkyTNT</button>
          <button type="button" data-filter="zx-heritage" data-en="ZX Heritage" data-ru="Наследие ZX">ZX Heritage</button>
          <select id="ensemble-filter" aria-label="Ensemble filter" style="font-size:12px;min-height:28px;padding:2px 8px">
            <option value="all" data-en="All ensembles" data-ru="Все ансамбли">All ensembles</option>
            <option value="orchestral_journey" data-en="Multi-ensemble" data-ru="Смена ансамблей">Multi-ensemble</option>
            <option value="demoscene_saw_synth" data-en="R13 sawtooth synth" data-ru="Пила-бас R13">R13 sawtooth synth</option>
            <option value="music_box_celesta" data-en="Celesta +1 oct" data-ru="Челеста +1 окт.">Celesta +1 oct</option>
            <option value="baritone_cello_duet" data-en="Baritone cello −1 oct" data-ru="Виолончель −1 окт.">Baritone cello −1 oct</option>
            <option value="harpsichord_consort" data-en="Harpsichord 8'+4'" data-ru="Клавесин 8'+4'">Harpsichord 8'+4'</option>
            <option value="bowed_swell_echo" data-en="Bowed swell &amp; echo" data-ru="Смычковый swell">Bowed swell &amp; echo</option>
            <option value="classic_reed_flute" data-en="Flute &amp; lute" data-ru="Флейта и лютня">Flute &amp; lute</option>
          </select>
        </div>
        <span class="count-label" id="count-label"></span>
      </div>
      <div id="track-list" class="track-list" role="list"></div>
    </div>

    <div class="stage" aria-label="Player">
      <div class="stage-top">
        <span class="stage-kicker" id="stage-kicker"></span>
        <span class="stage-kicker" id="stage-rating"></span>
      </div>
      <h2 id="stage-title"></h2>
      <p class="stage-brief" id="stage-brief"></p>

      <div class="spec-line" id="stage-specs"></div>

      <div class="roll-box" id="roll-box" title="Click to jump to position" data-title-en="Click to jump to position" data-title-ru="Нажмите для перехода к позиции">
        <canvas id="roll"></canvas>
        <div class="playhead" id="playhead"></div>
      </div>
      <div class="legend">
        <span><i class="dot" style="background:var(--gold)"></i><span data-en="Ch A · Lead + 1-ch echo" data-ru="Канал A · Мелодия + эхо">Ch A · Lead + 1-ch echo</span></span>
        <span><i class="dot" style="background:var(--mint)"></i><span data-en="Ch B · Counterpoint / 3rds / detuned double" data-ru="Канал B · Контрапункт / дуэт / detuned-унисон">Ch B · Counterpoint / 3rds / detuned double</span></span>
        <span><i class="dot" style="background:var(--copper)"></i><span data-en="Ch C · Groove bass + 3-frame ZX drums" data-ru="Канал C · Синкопированный бас + ZX-ударные">Ch C · Groove bass + 3-frame ZX drums</span></span>
      </div>

      <div class="form-strip" id="form-strip" aria-label="Macrostructure sections"></div>

      <div class="transport">
        <button type="button" id="prev-btn" data-en="Prev" data-ru="Пред.">Prev</button>
        <button type="button" id="play-btn" class="primary" data-en="Play" data-ru="Слушать">Play</button>
        <button type="button" id="next-btn" data-en="Next" data-ru="След.">Next</button>
        <select id="stage-mode" aria-label="Stereo stage">
          <option value="stereo" data-en="Stereo · ACB" data-ru="Стерео · ACB">Stereo · ACB</option>
          <option value="narrow" data-en="Narrow stereo" data-ru="Узкое стерео">Narrow stereo</option>
          <option value="mono" data-en="Mono" data-ru="Моно">Mono</option>
        </select>
        <label class="loop-toggle">
          <input type="checkbox" id="loop-chk" checked>
          <span data-en="Seamless loop" data-ru="Бесшовная петля">Seamless loop</span>
        </label>
      </div>

      <div class="seek-row">
        <span id="cur-time">0:00</span>
        <input type="range" id="seek" min="0" max="1000" value="0" aria-label="Seek">
        <span id="tot-time">0:00</span>
      </div>

      <audio id="audio" preload="metadata"></audio>

      <div class="downloads" id="downloads"></div>
    </div>
  </section>

  <section id="architecture" class="docs-section">
    <h2 data-en="How AI4AY works" data-ru="Как устроен AI4AY">How AI4AY works</h2>
    <div class="docs-cols">
      <div class="doc-block">
        <h3 data-en="1. Short 4-bar core → Mechanical macrostructure" data-ru="1. Короткое 4-тактовое ядро → Механическая макроструктура">1. Short 4-bar core → Mechanical macrostructure</h3>
        <p data-en="Analysis of 70+ classic 1980s ZX Spectrum YM6 game soundtracks (David Whittaker, Rob Hubbard, Tim Follin, Lyndon Sharp) shows that memorable 8-bit game music never relies on long, wandering improvisation. Instead, composers craft tight 4-bar hooks (~7.5 s), immediately rhyme them into 8-bar periods, and develop the full piece mechanically."
           data-ru="Анализ более 70 классических игровых саундтреков ZX Spectrum 1980-х в формате YM6 (David Whittaker, Rob Hubbard, Tim Follin, Lyndon Sharp) показывает, что запоминающаяся 8-битная музыка никогда не строится как длинная импровизация. В основе всегда лежит короткое 4-тактовое ядро (~7,5 с), немедленно срифмованное в 8-тактовый период и развитое механически.">Analysis of 70+ classic 1980s ZX Spectrum YM6 game soundtracks (David Whittaker, Rob Hubbard, Tim Follin, Lyndon Sharp) shows that memorable 8-bit game music never relies on long, wandering improvisation. Instead, composers craft tight 4-bar hooks (~7.5 s), immediately rhyme them into 8-bar periods, and develop the full piece mechanically.</p>
        <ul>
          <li data-en="SkyTNT generates a pool of 20+ short 4-bar continuations; the hook filter rejects gaps, pitch hammering, awkward leaps, and rhythmic monotony."
              data-ru="Модель SkyTNT генерирует пул из 20+ коротких 4-тактовых кандидатов; фильтр отбрасывает провалы, топтание на одной ноте, рваные скачки и ритмическую монотонность.">SkyTNT generates a pool of 20+ short 4-bar continuations; the hook filter rejects gaps, pitch hammering, awkward leaps, and rhythmic monotony.</li>
          <li data-en="The 2-bar opening motif is mechanically rhymed into an 8-bar period AA': half-cadence on bar 4 (dominant V) answered by exact motif repetition and tonic closure on bar 8."
              data-ru="Первые 2 такта хука механически собираются в рифмованный 8-тактовый период AA': половинный каданс на доминанте в 4-м такте и повтор хука с разрешением в тонику на 8-м.">The 2-bar opening motif is mechanically rhymed into an 8-bar period AA': half-cadence on bar 4 (dominant V) answered by exact motif repetition and tonic closure on bar 8.</li>
          <li data-en="Full 48–56 bar game forms unfold via whole-tone stepping sequences (+2 → +4 semitones), fourth modulations (+5 st), parallel major/minor shifts, contrasting B and C episodes, and a dominant pickup for a seamless loop."
              data-ru="Полная форма (48–56 тактов) разворачивается через ступенчатые секвенции (+2 → +4 пт), сдвиги в субдоминанту (+5 пт), перекраску в одноимённый минор/мажор, контрастные эпизоды B и C и доминантовый затакт в бесшовную петлю.">Full 48–56 bar game forms unfold via whole-tone stepping sequences (+2 → +4 semitones), fourth modulations (+5 st), parallel major/minor shifts, contrasting B and C episodes, and a dominant pickup for a seamless loop.</li>
        </ul>
      </div>

      <div class="doc-block">
        <h3 data-en="2. Six AY-3-8910 ensembles, octave registers &amp; 50 Hz synthesis" data-ru="2. Шесть ансамблей AY-3-8910, октавные регистры и синтез 50 Гц">2. Six AY-3-8910 ensembles, octave registers &amp; 50 Hz synthesis</h3>
        <p data-en="AY-3-8910 provides three square-wave tone generators, one shared noise generator, and one 16-bit hardware envelope generator (R11–R13). AI4AY combines octave architecture and 50 Hz Vortex Tracker techniques across six distinct sonic ensembles:"
           data-ru="Чип AY-3-8910 располагает тремя генераторами меандра, одним общим генератором шума и 16-битной аппаратной огибающей (R11–R13). AI4AY меняет октавную геометрию и 50-герцовые огибающие между шестью контрастными ансамблями:">AY-3-8910 provides three square-wave tone generators, one shared noise generator, and one 16-bit hardware envelope generator (R11–R13). AI4AY combines octave architecture and 50 Hz Vortex Tracker techniques across six distinct sonic ensembles:</p>
        <ul>
          <li data-en="Register inversions &amp; celesta bells: +1 octave soprano celesta (C5–C6) over harp and pizzicato bass, or −1 octave baritone cello (D3–F#4) singing beneath a high crystal bell descant (B4–B5)."
              data-ru="Инверсия регистров и челеста: высокая шкатулка +1 октава (C5–C6) над арфой и пиццикато-басом либо низкий баритон-виолончель −1 октава (D3–F#4) под высоким перезвоном колокольчиков (B4–B5).">Register inversions &amp; celesta bells: +1 octave soprano celesta (C5–C6) over harp and pizzicato bass, or −1 octave baritone cello (D3–F#4) singing beneath a high crystal bell descant (B4–B5).</li>
          <li data-en="Phase-locked R13 sawtooth &amp; 20 ms plectrum chiff: 7-frame hardware-envelope analog sawtooth synth bass locked to integer tone dividers, and two-manual 8'+4' baroque harpsichord with 20 ms noise-plectrum transients."
              data-ru="Синхронизированная пила R13 и клавесин 8'+4': 7-кадровый аналоговый синт-бас на аппаратной огибающей R13 без расстройки по частоте и двухмануальный барочный клавесин с 20-мс шумовым щипком плектра.">Phase-locked R13 sawtooth &amp; 20 ms plectrum chiff: 7-frame hardware-envelope analog sawtooth synth bass locked to integer tone dividers, and two-manual 8'+4' baroque harpsichord with 20 ms noise-plectrum transients.</li>
          <li data-en="Bowed fade-in swell &amp; single-channel delay echo: slow 6-frame string fade-in with 50 Hz tremolo, portamento slides, and decaying echo taps woven directly into rests of Channel A."
              data-ru="Смычковый fade-in и одноканальное эхо: плавное 6-кадровое раздувание громкости с тремоло 50 Гц, глиссандо и затухающие повторы эха прямо в паузах канала A.">Bowed fade-in swell &amp; single-channel delay echo: slow 6-frame string fade-in with 50 Hz tremolo, portamento slides, and decaying echo taps woven directly into rests of Channel A.</li>
          <li data-en="Chamber opening drop, detuned chorus &amp; 3-frame ZX drums: 2-voice opening before bass drop, dual-oscillator detuned unison on climax sections, and 3-frame pitch-sweep kick/snare multiplexing."
              data-ru="Камерный вход, detuned-унисон и 3-кадровые ZX-ударные: дуэтное открытие перед басовым дропом, жирный унисон двух расстроенных каналов на кульминациях и 3-кадровые ударные.">Chamber opening drop, detuned chorus &amp; 3-frame ZX drums: 2-voice opening before bass drop, dual-oscillator detuned unison on climax sections, and 3-frame pitch-sweep kick/snare multiplexing.</li>
        </ul>
      </div>
    </div>
  </section>

  <section id="run-locally" class="docs-section" style="border-bottom:0">
    <h2 data-en="Hardware formats &amp; local workstation setup" data-ru="Форматы файлов и запуск локальной мастерской">Hardware formats &amp; local workstation setup</h2>
    <div class="docs-cols">
      <div class="doc-block">
        <h3 data-en="Play on real ZX Spectrum / Atari ST hardware or emulators" data-ru="Воспроизведение на реальном железе и в эмуляторах">Play on real ZX Spectrum / Atari ST hardware or emulators</h3>
        <p data-en="Every track in this gallery ships in five synchronized formats under media/ with SHA-256 verification in tracks.json:"
           data-ru="Каждый трек в этой галерее доступен в пяти синхронных форматах с контрольными суммами SHA-256 в tracks.json:">Every track in this gallery ships in five synchronized formats under media/ with SHA-256 verification in tracks.json:</p>
        <ul>
          <li data-en="MP3 (.mp3) — cycle-accurate ACB stereo AY-3-8910 render via Ayumi (Ch A left, Ch C center, Ch B right)."
              data-ru="MP3 (.mp3) — стереорендер ACB через точный эмулятор чипа Ayumi (канал A слева, C по центру, B справа).">MP3 (.mp3) — cycle-accurate ACB stereo AY-3-8910 render via Ayumi (Ch A left, Ch C center, Ch B right).</li>
          <li data-en="YM6 (.ym) — raw 50 Hz 14-register dumps (1.7734 MHz ZX Spectrum clock) with loop frame pointer for Ayumi, ZX Spectrum / Atari ST players, and PSG toolchains."
              data-ru="YM6 (.ym) — точный 50-герцовый поток 14 регистров чипа (частота 1.7734 МГц) с указателем кадра петли для эмуляторов и аппаратных плееров.">YM6 (.ym) — raw 50 Hz 14-register dumps (1.7734 MHz ZX Spectrum clock) with loop frame pointer for Ayumi, ZX Spectrum / Atari ST players, and PSG toolchains.</li>
          <li data-en="VT2 (.vt2) — Vortex Tracker II text module (PT3.7 compatible) with hardware R13 shapes, tone+noise plectrum/drum masks, deduplicated bar patterns, and loop marker."
              data-ru="VT2 (.vt2) — текстовый модуль Vortex Tracker II (совместим с компиляцией в PT3.7) с формами R13, шумовыми масками, дедупликацией паттернов и точкой возврата L.">VT2 (.vt2) — Vortex Tracker II text module (PT3.7 compatible) with hardware R13 shapes, tone+noise plectrum/drum masks, deduplicated bar patterns, and loop marker.</li>
          <li data-en="Z80 AYZ1 (.ayz + ai4ay_z80_player.asm) — bit-exact lossless compact Z80 register stream (~75% smaller than YM6) paired with a 115-byte sjasmplus/pasmo IM 1 / IM 2 Z80 player (~215 T-states avg) exposing beat/bar/chapter sync flags."
              data-ru="Z80 AYZ1 (.ayz + ai4ay_z80_player.asm) — побитово точный компактный поток регистров (~в 4 раза меньше YM6) и готовый Z80-плеер для sjasmplus/pasmo (~215 тактов в среднем) с флагами синхронизации долей и глав.">Z80 AYZ1 (.ayz + ai4ay_z80_player.asm) — bit-exact lossless compact Z80 register stream (~75% smaller than YM6) paired with a 115-byte sjasmplus/pasmo IM 1 / IM 2 Z80 player (~215 T-states avg) exposing beat/bar/chapter sync flags.</li>
          <li data-en="MIDI (.mid) — 3-channel symbolic score (Ch 1 Lead, Ch 2 Counterpoint/Double, Ch 3 Bass) for DAW or tracker import."
              data-ru="MIDI (.mid) — трёхканальная символьная партитура (канал 1 — лид, канал 2 — контрапункт/унисон, канал 3 — бас) для импорта в DAW или трекер.">MIDI (.mid) — 3-channel symbolic score (Ch 1 Lead, Ch 2 Counterpoint/Double, Ch 3 Bass) for DAW or tracker import.</li>
        </ul>
      </div>
      <div class="doc-block">
        <h3 data-en="Run the local AI4AY generator &amp; workstation" data-ru="Запуск локального генератора и мастерской">Run the local AI4AY generator &amp; workstation</h3>
        <p data-en="Requires Windows, Python 3.11, uv, Node.js, FFmpeg, and a CUDA-capable NVIDIA GPU. No external APIs or cloud services are used:"
           data-ru="Требуются Windows, Python 3.11, uv, Node.js, FFmpeg и видеокарта NVIDIA с поддержкой CUDA. Облачные API не используются:">Requires Windows, Python 3.11, uv, Node.js, FFmpeg, and a CUDA-capable NVIDIA GPU. No external APIs or cloud services are used:</p>
        <pre class="code-block">git clone https://github.com/altsoph/AI4AY.git
cd AI4AY
python bootstrap.py
python main.py --open          # http://127.0.0.1:8878/</pre>
      </div>
    </div>
  </section>

  <footer>
    <span data-en="AI4AY · MIT License (application code) · Static showcase for offline playback &amp; GitHub Pages"
          data-ru="AI4AY · Лицензия MIT (код приложения) · Статичная витрина для офлайн-прослушивания и GitHub Pages">AI4AY · MIT License (application code) · Static showcase for offline playback &amp; GitHub Pages</span>
    <span><a href="tracks.json">tracks.json</a> · <a href="https://github.com/altsoph/AI4AY" target="_blank" rel="noopener">github.com/altsoph/AI4AY</a></span>
  </footer>
</div>

<script id="gallery-data" type="application/json">__GALLERY_JSON__</script>
<script>
(() => {
  const DATA = JSON.parse(document.getElementById('gallery-data').textContent);
  const tracks = DATA.tracks;
  let lang = localStorage.getItem('ai4ay-site-lang') || 'en';
  if (lang !== 'en' && lang !== 'ru') lang = 'en';
  let filter = 'all';
  let ensembleFilter = 'all';
  const rawHash = location.hash.slice(1);
  let currentId = tracks.some(t => t.id === rawHash) ? rawHash : tracks[0].id;

  const audio = document.getElementById('audio');
  const playBtn = document.getElementById('play-btn');
  const prevBtn = document.getElementById('prev-btn');
  const nextBtn = document.getElementById('next-btn');
  const loopChk = document.getElementById('loop-chk');
  const seek = document.getElementById('seek');
  const curTimeEl = document.getElementById('cur-time');
  const totTimeEl = document.getElementById('tot-time');
  const listEl = document.getElementById('track-list');
  const countEl = document.getElementById('count-label');
  const rollCanvas = document.getElementById('roll');
  const rollBox = document.getElementById('roll-box');
  const playhead = document.getElementById('playhead');
  const formStrip = document.getElementById('form-strip');
  const langSel = document.getElementById('lang');
  const stageModeSel = document.getElementById('stage-mode');
  const ensFilterSel = document.getElementById('ensemble-filter');

  let stereoCtx = null, stereoGains = null;
  function applyStereoStage(mode) {
    if (location.protocol === 'file:') return;
    if (!stereoCtx) {
      if (mode === 'stereo') return;
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      stereoCtx = new Ctx();
      const src = stereoCtx.createMediaElementSource(audio);
      const split = stereoCtx.createChannelSplitter(2);
      const merge = stereoCtx.createChannelMerger(2);
      const gLL = stereoCtx.createGain(), gLR = stereoCtx.createGain();
      const gRL = stereoCtx.createGain(), gRR = stereoCtx.createGain();
      split.connect(gLL, 0); split.connect(gLR, 0);
      split.connect(gRL, 1); split.connect(gRR, 1);
      gLL.connect(merge, 0, 0); gRL.connect(merge, 0, 0);
      gLR.connect(merge, 0, 1); gRR.connect(merge, 0, 1);
      src.connect(split); merge.connect(stereoCtx.destination);
      stereoGains = { gLL, gLR, gRL, gRR };
    }
    if (stereoCtx.state === 'suspended') stereoCtx.resume().catch(() => {});
    const m = mode === 'mono' ? [0.5, 0.5, 0.5, 0.5] : (mode === 'narrow' ? [0.78, 0.22, 0.22, 0.78] : [1, 0, 0, 1]);
    stereoGains.gLL.gain.value = m[0]; stereoGains.gRL.gain.value = m[1];
    stereoGains.gLR.gain.value = m[2]; stereoGains.gRR.gain.value = m[3];
  }
  if (stageModeSel) {
    const savedMode = localStorage.getItem('ai4ay-stage-mode');
    if (['stereo', 'narrow', 'mono'].includes(savedMode)) stageModeSel.value = savedMode;
    stageModeSel.onchange = () => {
      localStorage.setItem('ai4ay-stage-mode', stageModeSel.value);
      applyStereoStage(stageModeSel.value);
    };
    audio.addEventListener('play', () => {
      if (stageModeSel.value !== 'stereo') applyStereoStage(stageModeSel.value);
      else if (stereoCtx && stereoCtx.state === 'suspended') stereoCtx.resume().catch(() => {});
    });
  }

  function fmtTime(sec) {
    if (!Number.isFinite(sec) || sec < 0) return '0:00';
    const m = Math.floor(sec / 60);
    const s = Math.floor(sec % 60);
    return m + ':' + String(s).padStart(2, '0');
  }

  function trackTitle(t) {
    return lang === 'ru' ? (t.titleRu || t.titleEn) : t.titleEn;
  }

  function trackBrief(t) {
    return lang === 'ru' ? (t.briefRu || t.briefEn) : t.briefEn;
  }

  function sourceLabel(t) {
    if (t.source === 'zx-heritage') return lang === 'ru' ? 'Наследие ZX' : 'ZX Heritage';
    return 'SkyTNT';
  }

  function visibleTracks() {
    return tracks.filter(t => {
      if (filter === 'five' && t.rating < 5) return false;
      if (filter !== 'all' && filter !== 'five' && t.source !== filter) return false;
      if (ensembleFilter !== 'all' && t.instrumentProfile !== ensembleFilter) return false;
      return true;
    });
  }

  function currentTrack() {
    return tracks.find(t => t.id === currentId) || tracks[0];
  }

  function updatePlayLabel() {
    playBtn.textContent = audio.paused
      ? (lang === 'ru' ? 'Слушать' : 'Play')
      : (lang === 'ru' ? 'Пауза' : 'Pause');
  }

  function applyLang() {
    document.documentElement.lang = lang;
    langSel.value = lang;
    document.querySelectorAll('[data-en]').forEach(el => {
      if (el === playBtn) return;
      el.textContent = el.dataset[lang] || el.dataset.en;
    });
    if (rollBox.dataset.titleEn) {
      rollBox.title = lang === 'ru' ? rollBox.dataset.titleRu : rollBox.dataset.titleEn;
    }
    updatePlayLabel();
    renderList();
    renderStage(false);
  }

  function escapeHtml(s) {
    return String(s || '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  }

  function renderList() {
    const vis = visibleTracks();
    countEl.textContent = lang === 'ru'
      ? `${vis.length} из ${tracks.length}`
      : `${vis.length} of ${tracks.length}`;
    listEl.innerHTML = '';
    vis.forEach((t, i) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'track-row';
      btn.setAttribute('role', 'listitem');
      btn.setAttribute('aria-current', t.id === currentId ? 'true' : 'false');
      const stars = '★'.repeat(t.rating);
      const ensShort = lang === 'ru' ? (t.ensembleShortRu || t.ensembleShortEn) : t.ensembleShortEn;
      btn.innerHTML = `
        <span class="row-idx">${String(i + 1).padStart(2, '0')}</span>
        <span>
          <span class="row-title">${escapeHtml(trackTitle(t))}</span>
          <span class="row-sub">${escapeHtml(ensShort)} · ${escapeHtml(t.key)} · ${t.bpm} BPM · ${escapeHtml(t.meter)}</span>
        </span>
        <span class="row-meta"><span class="row-score">${stars}</span> · ${fmtTime(t.duration)}</span>
      `;
      btn.onclick = () => selectTrack(t.id, true);
      listEl.appendChild(btn);
    });
  }

  function parseSections(t) {
    if (!t.formSummary) return [];
    const parts = t.formSummary.split(' → ').map(s => s.trim()).filter(Boolean);
    if (!parts.length) return [];
    const step = t.duration / parts.length;
    return parts.map((label, idx) => ({ label, start: idx * step, end: (idx + 1) * step }));
  }

  function renderStage(reloadAudio) {
    const t = currentTrack();
    document.getElementById('stage-kicker').textContent = `${sourceLabel(t)} · ${t.id}`;
    document.getElementById('stage-rating').textContent = `${t.rating} / 5 ★`;
    document.getElementById('stage-title').textContent = trackTitle(t);
    document.getElementById('stage-brief').textContent = trackBrief(t);

    const formLabel = lang === 'ru' ? (t.formLabelRu || t.formLabelEn) : t.formLabelEn;
    const ensLabel = lang === 'ru' ? (t.ensembleLabelRu || t.ensembleLabelEn) : t.ensembleLabelEn;
    const specs = [
      [lang === 'ru' ? 'Ансамбль' : 'Ensemble', ensLabel],
      [lang === 'ru' ? 'Тональность' : 'Key', t.key],
      [lang === 'ru' ? 'Темп' : 'Tempo', `${t.bpm} BPM (${t.meter})`],
      [lang === 'ru' ? 'Длительность' : 'Duration', fmtTime(t.duration)],
      [lang === 'ru' ? 'Форма' : 'Form', formLabel],
    ];
    document.getElementById('stage-specs').innerHTML = specs
      .map(([k, v]) => `<span>${escapeHtml(k)}: <strong>${escapeHtml(v)}</strong></span>`)
      .join('');

    const secs = parseSections(t);
    formStrip.innerHTML = '';
    secs.forEach((sec, idx) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'sec-btn';
      b.dataset.idx = idx;
      b.textContent = sec.label;
      b.title = `${fmtTime(sec.start)}`;
      b.onclick = () => {
        audio.currentTime = sec.start;
        if (audio.paused) audio.play();
      };
      formStrip.appendChild(b);
    });

    const dl = document.getElementById('downloads');
    const ayzKb = t.ayzBytes ? ` (${Math.max(1, Math.round(t.ayzBytes / 1024))} KB)` : '';
    dl.innerHTML = [
      `<a href="${t.files.mp3}" download>${lang === 'ru' ? 'MP3 (стерео AY)' : 'MP3 (Stereo AY)'}</a>`,
      `<a href="${t.files.ym}" download>${lang === 'ru' ? 'YM6 (50 Гц)' : 'YM6 (50 Hz)'}</a>`,
      t.files.vt2 ? `<a href="${t.files.vt2}" download>VT2 (Vortex Tracker)</a>` : '',
      t.files.ayz ? `<a href="${t.files.ayz}" download>${lang === 'ru' ? 'Z80 поток .ayz' + ayzKb : 'Z80 stream .ayz' + ayzKb}</a>` : '',
      t.files.z80Asm ? `<a href="${t.files.z80Asm}" download>${lang === 'ru' ? 'Плеер Z80 .asm' : 'Z80 player .asm'}</a>` : '',
      `<a href="${t.files.midi}" download>${lang === 'ru' ? 'MIDI (3 кан.)' : 'MIDI (3-ch)'}</a>`,
    ].filter(Boolean).join('');

    totTimeEl.textContent = fmtTime(t.duration);
    if (reloadAudio) {
      const wasPlaying = !audio.paused;
      audio.src = t.files.mp3;
      audio.loop = loopChk.checked;
      audio.currentTime = 0;
      if (wasPlaying) audio.play().catch(() => {});
    }
    drawRoll();
    syncProgress();
  }

  function selectTrack(id, autoplay) {
    currentId = id;
    history.replaceState(null, '', '#' + id);
    renderList();
    audio.src = currentTrack().files.mp3;
    audio.loop = loopChk.checked;
    renderStage(false);
    if (autoplay) audio.play().catch(() => {});
  }

  function drawRoll() {
    const t = currentTrack();
    const dpr = window.devicePixelRatio || 1;
    const w = rollBox.clientWidth || 600;
    const h = rollBox.clientHeight || 152;
    rollCanvas.width = Math.round(w * dpr);
    rollCanvas.height = Math.round(h * dpr);
    const ctx = rollCanvas.getContext('2d');
    ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, w, h);

    const topBar = 24;
    ctx.fillStyle = '#1b1d20';
    ctx.fillRect(0, 0, w, topBar);
    ctx.strokeStyle = '#2d3035';
    ctx.beginPath();
    ctx.moveTo(0, topBar + 0.5);
    ctx.lineTo(w, topBar + 0.5);
    ctx.stroke();

    const secs = parseSections(t);
    ctx.font = '11px Consolas, ui-monospace, monospace';
    ctx.textBaseline = 'middle';
    secs.forEach((sec, idx) => {
      const x = Math.round((sec.start / t.duration) * w);
      if (idx > 0) {
        ctx.strokeStyle = '#2c2f34';
        ctx.beginPath();
        ctx.moveTo(x + 0.5, 0);
        ctx.lineTo(x + 0.5, h);
        ctx.stroke();
      }
      ctx.fillStyle = '#9ea3aa';
      ctx.fillText(sec.label, x + 5, topBar / 2);
    });

    const notes = t.notes || [];
    if (!notes.length) return;
    let minP = 127, maxP = 0;
    for (const n of notes) {
      if (n[2] < minP) minP = n[2];
      if (n[2] > maxP) maxP = n[2];
    }
    minP = Math.max(24, minP - 2);
    maxP = Math.min(96, maxP + 2);
    const span = Math.max(12, maxP - minP);
    const colors = ['#e4ba79', '#97c8bb', '#d49a89'];
    const bodyH = h - topBar - 8;

    for (const ch of [2, 1, 0]) {
      ctx.fillStyle = colors[ch];
      ctx.globalAlpha = ch === 0 ? 0.96 : 0.72;
      for (const n of notes) {
        if (n[3] !== ch) continue;
        const x = (n[0] / t.duration) * w;
        const nw = Math.max(1.5, (n[1] / t.duration) * w - 0.5);
        const y = topBar + 4 + (1 - (n[2] - minP) / span) * bodyH;
        ctx.fillRect(x, y, nw, ch === 0 ? 3.2 : 2.4);
      }
    }
    ctx.globalAlpha = 1;
  }

  function syncProgress() {
    const t = currentTrack();
    const dur = audio.duration || t.duration || 1;
    const cur = audio.currentTime || 0;
    const ratio = Math.min(1, Math.max(0, cur / dur));
    seek.value = Math.round(ratio * 1000);
    curTimeEl.textContent = fmtTime(cur);
    playhead.style.left = (ratio * 100).toFixed(3) + '%';

    const secs = parseSections(t);
    const buttons = formStrip.querySelectorAll('.sec-btn');
    secs.forEach((sec, idx) => {
      const active = cur >= sec.start - 0.05 && (cur < sec.end - 0.05 || idx === secs.length - 1);
      if (buttons[idx]) buttons[idx].dataset.active = active ? 'true' : 'false';
    });
  }

  playBtn.onclick = () => {
    if (!audio.src) audio.src = currentTrack().files.mp3;
    if (audio.paused) audio.play(); else audio.pause();
  };
  audio.addEventListener('play', updatePlayLabel);
  audio.addEventListener('pause', updatePlayLabel);
  audio.addEventListener('timeupdate', syncProgress);
  audio.addEventListener('ended', () => {
    if (!loopChk.checked) {
      const vis = visibleTracks();
      const idx = vis.findIndex(x => x.id === currentId);
      if (idx >= 0 && idx + 1 < vis.length) selectTrack(vis[idx + 1].id, true);
    }
  });

  loopChk.onchange = () => { audio.loop = loopChk.checked; };
  seek.oninput = () => {
    const dur = audio.duration || currentTrack().duration || 1;
    audio.currentTime = (Number(seek.value) / 1000) * dur;
    syncProgress();
  };
  rollBox.onclick = (e) => {
    const rect = rollBox.getBoundingClientRect();
    const ratio = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
    const dur = audio.duration || currentTrack().duration || 1;
    audio.currentTime = ratio * dur;
    if (audio.paused) audio.play();
    syncProgress();
  };

  function stepTrack(delta) {
    const vis = visibleTracks();
    if (!vis.length) return;
    const idx = vis.findIndex(t => t.id === currentId);
    const next = vis[(idx + delta + vis.length) % vis.length];
    selectTrack(next.id, !audio.paused);
  }
  prevBtn.onclick = () => stepTrack(-1);
  nextBtn.onclick = () => stepTrack(1);

  document.querySelectorAll('[data-filter]').forEach(btn => {
    btn.onclick = () => {
      filter = btn.dataset.filter;
      document.querySelectorAll('[data-filter]').forEach(b => b.setAttribute('aria-pressed', b === btn ? 'true' : 'false'));
      const vis = visibleTracks();
      if (vis.length && !vis.some(t => t.id === currentId)) {
        selectTrack(vis[0].id, !audio.paused);
      } else {
        renderList();
      }
    };
  });

  if (ensFilterSel) {
    ensFilterSel.onchange = () => {
      ensembleFilter = ensFilterSel.value;
      const vis = visibleTracks();
      if (vis.length && !vis.some(t => t.id === currentId)) {
        selectTrack(vis[0].id, !audio.paused);
      } else {
        renderList();
      }
    };
  }

  langSel.onchange = () => {
    lang = langSel.value;
    localStorage.setItem('ai4ay-site-lang', lang);
    applyLang();
  };

  window.addEventListener('resize', drawRoll);
  window.addEventListener('keydown', (e) => {
    if (['INPUT', 'SELECT', 'TEXTAREA'].includes(document.activeElement?.tagName)) return;
    if (e.code === 'Space') { e.preventDefault(); playBtn.click(); }
    else if (e.code === 'ArrowDown' || e.code === 'ArrowRight') { e.preventDefault(); stepTrack(1); }
    else if (e.code === 'ArrowUp' || e.code === 'ArrowLeft') { e.preventDefault(); stepTrack(-1); }
  });

  audio.src = currentTrack().files.mp3;
  audio.loop = loopChk.checked;
  applyLang();
  requestAnimationFrame(function tick() {
    if (!audio.paused) syncProgress();
    requestAnimationFrame(tick);
  });
})();
</script>
</body>
</html>
"""


def render_stereo_wavs_from_ym(node_bin: str, ym_jobs: list[dict]):
    """Batch-render YM6 files into 2-channel ACB stereo WAVs using pinned tools/generation/render_ayumi.mjs."""
    if not ym_jobs:
        return
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf8') as tf:
        json.dump(ym_jobs, tf)
        batch_path = Path(tf.name)
    try:
        subprocess.run(
            [node_bin, str(ROOT / 'tools/generation/render_ayumi.mjs'), '--batch-json', str(batch_path)],
            cwd=ROOT,
            check=True,
        )
    finally:
        batch_path.unlink(missing_ok=True)


def emit_zx_files_for_track(dest: Path, tid: str, title_en: str, bpm_val: float, meter_str: str, form_summary: str) -> dict:
    """Compile .vt2 and bit-exact lossless .ayz hardware files from dest/media/<tid>.ym."""
    ym_path = dest / f'media/{tid}.ym'
    song = parse_ym_bytes(ym_path.read_bytes())
    m_parts = tuple(int(x) for x in meter_str.split('/', 1))
    vt2_text = ym_to_vt2(song, title=title_en, author='AI4AY', bpm=float(bpm_val), meter=m_parts)
    validate_vt2(vt2_text)
    cues = build_cues_fallback(song, bpm=float(bpm_val), meter=meter_str, form_summary=form_summary)
    ayz_bytes = ym_to_ayz(song, cues=cues)
    vt2_rel = f'media/{tid}.vt2'
    ayz_rel = f'media/{tid}.ayz'
    (dest / vt2_rel).write_text(vt2_text, encoding='utf8')
    (dest / ayz_rel).write_bytes(ayz_bytes)
    return dict(vt2_rel=vt2_rel, ayz_rel=ayz_rel, ayz_len=len(ayz_bytes), ym_len=ym_path.stat().st_size)


def interleave_gallery_entries(entries: list[dict]) -> list[dict]:
    """Deterministically interleave finalized gallery track dicts for maximal track-to-track contrast across all 7 ensembles, keys, meters, tempos, and forms."""
    if len(entries) <= 2:
        return list(entries)
    remaining = list(entries)
    # Open with a 5-star multi-ensemble journey or R13 demoscene sawtooth synth showcase
    remaining.sort(key=lambda e: (
        -int(e.get('rating', 4)),
        0 if e.get('instrumentProfile') == 'orchestral_journey' and float(e.get('bpm', 120)) >= 130 else (
            1 if e.get('instrumentProfile') == 'demoscene_saw_synth' and float(e.get('bpm', 120)) >= 145 else 2
        ),
        e['id'],
    ))
    ordered = [remaining.pop(0)]

    while remaining:
        n_rem = len(remaining)
        prof_counts = collections.Counter(r.get('instrumentProfile', 'classic_reed_flute') for r in remaining)
        src_counts = collections.Counter(r.get('source', 'skytnt') for r in remaining)
        seen_profs = {o.get('instrumentProfile', 'classic_reed_flute') for o in ordered}

        def score_cand(cand):
            prof = cand.get('instrumentProfile', 'classic_reed_flute')
            src = cand.get('source', 'skytnt')
            key = cand.get('key', 'C Major')
            mode = 'minor' if 'minor' in key.lower() else 'major'
            meter = cand.get('meter', '4/4')
            bpm = float(cand.get('bpm') or 120.0)
            form = cand.get('macrostructure', '')
            slug = extract_theme_slug(cand['id'])

            # Introduce all 7 distinct AY ensemble modes across the opening 5-star tracks, then interleave proportionally
            s = float(cand.get('rating', 4)) * 3.5
            if prof not in seen_profs and int(cand.get('rating', 4)) >= 5:
                s += 18.0
            s += (prof_counts[prof] / n_rem) * 14.0
            s += (src_counts[src] / n_rem) * 4.5
            if meter != '4/4':
                s += 1.4

            for dist, prev in enumerate(reversed(ordered[-8:]), start=1):
                p_prof = prev.get('instrumentProfile', 'classic_reed_flute')
                p_key = prev.get('key', 'C Major')
                p_mode = 'minor' if 'minor' in p_key.lower() else 'major'
                p_meter = prev.get('meter', '4/4')
                p_bpm = float(prev.get('bpm') or 120.0)
                p_form = prev.get('macrostructure', '')
                p_slug = extract_theme_slug(prev['id'])
                p_src = prev.get('source', 'skytnt')

                if slug == p_slug:
                    s -= 48.0 / dist
                if dist == 1 and prof == p_prof:
                    s -= 30.0
                elif dist <= 4 and prof == p_prof:
                    s -= (11.0 if prof != 'classic_reed_flute' else 7.5) / dist
                if dist <= 3:
                    w = {1: 1.0, 2: 0.45, 3: 0.2}[dist]
                    if key == p_key:
                        s -= 13.0 * w
                    if mode == p_mode:
                        s -= 3.5 * w
                    if form == p_form:
                        s -= 8.0 * w
                    if src == p_src:
                        s -= 3.0 * w
                    if abs(bpm - p_bpm) < 4.0 and meter == p_meter:
                        s -= 4.5 * w
                    if meter != p_meter and dist == 1:
                        s += 2.2
            return (round(s, 4), int(cand.get('rating', 4)), cand['id'])

        best = max(remaining, key=score_cand)
        remaining.remove(best)
        ordered.append(best)
    return ordered


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=ROOT / 'data')
    parser.add_argument('--dest', type=Path, default=ROOT / 'gallery')
    parser.add_argument('--bitrate', default='128k')
    parser.add_argument('--max-round', type=int, default=120, help='Highest round to include (prevents leaking an active review batch)')
    parser.add_argument('--reencode', action='store_true', help='Force re-rendering ACB stereo MP3 files from YM6 via Ayumi and refreshing ID3 metadata')
    parser.add_argument('--from-gallery', action='store_true', help='Rebuild directly from existing gallery/media/*.ym without requiring local data/')
    parser.add_argument('--replace-existing', action='store_true', help='Do not retain existing frozen gallery tracks whose IDs are absent from --data')
    args = parser.parse_args()

    ffmpeg = find_ffmpeg()
    node_bin = find_node()
    dest = args.dest
    media_dir = dest / 'media'
    media_dir.mkdir(parents=True, exist_ok=True)

    picked = []
    if not args.from_gallery and (args.data / 'public/manifest.json').exists():
        library = Library(args.data)
        manifest = library.manifest()
        if manifest.get('tracks'):
            feedback = library.feedback()
            picked = select_finalists(manifest, feedback, max_round=args.max_round, data_dir=args.data)

    # Copy 09-Alien brand icons & 1280x640 Open Graph social preview into gallery/
    brand_dir = ROOT / 'assets/brand'
    if brand_dir.exists():
        shutil.copy2(brand_dir / 'favicon.svg', dest / 'favicon.svg')
        shutil.copy2(brand_dir / 'favicon.ico', dest / 'favicon.ico')
        shutil.copy2(brand_dir / '32.png', dest / 'icon-32.png')
        shutil.copy2(brand_dir / '256.png', dest / 'logo-256.png')
        if (brand_dir / 'social-preview.png').exists():
            shutil.copy2(brand_dir / 'social-preview.png', dest / 'og-preview.png')

    z80_asm_rel = 'media/ai4ay_z80_player.asm'
    (dest / z80_asm_rel).write_text(
        generate_z80_player_asm('track.ayz', title='AI4AY Gallery Track (replace INCBIN filename)', frame_rate=50.0),
        encoding='utf8',
    )

    existing = load_existing_gallery_tracks(dest)
    gallery_tracks = []
    if picked:
        manifest_ids = {t['id'] for t in (library.manifest().get('tracks', []) if not args.from_gallery and (args.data / 'public/manifest.json').exists() else [])}
        picked_ids = {tid for _, _, _, tid, _, _ in picked}
        retained_existing = [] if args.replace_existing else [
            e for e in existing
            if e['id'] not in picked_ids and e['id'] not in manifest_ids and e['id'] not in EXCLUDED_CAVEATS
        ]
        expected_ids = picked_ids | {e['id'] for e in retained_existing}
        for old_f in media_dir.iterdir():
            if old_f.stem not in expected_ids and old_f.name != 'ai4ay_z80_player.asm':
                old_f.unlink()

        # Assign chronological Roman numerals (I / II / III) to multi-version themes across retained + newly picked
        slug_members = collections.defaultdict(list)
        for e in retained_existing:
            m_rnd = re.match(r'^r(\d+)-', e['id'])
            e_rnd = int(m_rnd.group(1)) if m_rnd else 100
            slug_members[extract_theme_slug(e['id'])].append((e_rnd, e['id']))
        for _, _, rnd, tid, _, _ in picked:
            slug_members[extract_theme_slug(tid)].append((rnd, tid))
        for slug in slug_members:
            slug_members[slug].sort()
        roman_numerals = {1: 'I', 2: 'II', 3: 'III', 4: 'IV'}

        with tempfile.TemporaryDirectory(prefix='ai4ay-gal-wav-') as tmp_wav_dir:
            tmp_wav_root = Path(tmp_wav_dir)
            ym_render_jobs = []
            staged_items = []
            for rating, _, rnd, tid, track, rev in picked:
                ym_src = args.data / 'public' / track['files']['ym']
                mid_src = args.data / 'public' / track['files']['midi']
                ym_rel = f'media/{tid}.ym'
                mid_rel = f'media/{tid}.mid'
                mp3_rel = f'media/{tid}.mp3'
                shutil.copy2(ym_src, dest / ym_rel)
                shutil.copy2(mid_src, dest / mid_rel)
                stereo_wav = tmp_wav_root / f'{tid}.wav'
                if args.reencode or not (dest / mp3_rel).exists():
                    ym_render_jobs.append(dict(
                        ym=str(dest / ym_rel),
                        out=str(stereo_wav),
                        duration=float(track.get('duration', 0)),
                        stereoMode='acb',
                    ))
                staged_items.append((rating, rnd, tid, track, stereo_wav))

            render_stereo_wavs_from_ym(node_bin, ym_render_jobs)

            for rating, rnd, tid, track, stereo_wav in staged_items:
                gen = find_generated_record(args.data, track)
                style = gen.get('style', {})
                slug = extract_theme_slug(tid)
                members = slug_members[slug]
                ver_idx = members.index((rnd, tid)) + 1
                ver_suffix = f' ({roman_numerals.get(ver_idx, ver_idx)})' if len(members) > 1 else ''

                base_en = ENGLISH_TITLES.get(slug) or slug.replace('-', ' ').title()
                title_en = base_en + ver_suffix
                title_ru = track['title'].split('·')[0].strip() + ver_suffix

                source_generic = 'zx-heritage' if track['source'] == 'dizzy-heritage' else 'skytnt'
                raw_macro = style.get('form') or ''
                macro_slug, form_en, form_ru = MACRO_GENERIC_MAP.get(
                    raw_macro,
                    ('zx_structured_form', 'Looped multi-section AY macrostructure', 'Многочастная зацикленная макроструктура AY'),
                )
                feat_mode = gen.get('featureMode') or style.get('featureMode') or ('synergy' if rnd >= 106 else 'classic')
                inst_prof = gen.get('instrumentProfile') or style.get('instrumentProfile') or 'classic_reed_flute'
                ens_short_en, ens_full_en, ens_short_ru, ens_full_ru = ENSEMBLE_MAP.get(
                    inst_prof,
                    ENSEMBLE_MAP['classic_reed_flute'],
                )

                meter_arr = style.get('meter') or track.get('meter') or [4, 4]
                meter_str = f'{meter_arr[0]}/{meter_arr[1]}'
                bpm_val = round(float(style.get('exactBpm') or style.get('bpm') or track.get('bpm') or 115), 1)
                if bpm_val.is_integer():
                    bpm_val = int(bpm_val)
                key_str = style.get('key', track.get('key', 'C Major'))

                brief_en = build_english_brief(key_str, bpm_val, meter_str, source_generic, form_en, feat_mode, inst_prof=inst_prof)
                brief_ru = sanitize_ru_text(gen.get('musicalBrief') or style.get('brief') or track.get('brief', ''))

                mp3_rel = f'media/{tid}.mp3'
                ym_rel = f'media/{tid}.ym'
                mid_rel = f'media/{tid}.mid'

                if stereo_wav.exists():
                    subprocess.run([
                        ffmpeg, '-y', '-loglevel', 'error',
                        '-i', str(stereo_wav),
                        '-ac', '2', '-ar', '44100', '-b:a', args.bitrate,
                        '-metadata', f'title={title_en}',
                        '-metadata', 'artist=AI4AY (AY-3-8910 / Ayumi Stereo ACB)',
                        '-metadata', 'album=AI4AY ZX Spectrum Chiptune Finalists',
                        str(dest / mp3_rel),
                    ], check=True)

                form_sum = gen.get('formSummary', track.get('formSummary', ''))
                zx_info = emit_zx_files_for_track(dest, tid, title_en, float(bpm_val), meter_str, form_sum)

                gallery_tracks.append(dict(
                    id=tid,
                    titleEn=title_en,
                    titleRu=title_ru,
                    source=source_generic,
                    model=gen.get('model', track.get('model', '')),
                    rating=rating,
                    key=key_str,
                    bpm=bpm_val,
                    meter=meter_str,
                    duration=round(float(track.get('duration', 0)), 2),
                    stereo='ACB',
                    instrumentProfile=inst_prof,
                    ensembleShortEn=ens_short_en,
                    ensembleShortRu=ens_short_ru,
                    ensembleLabelEn=ens_full_en,
                    ensembleLabelRu=ens_full_ru,
                    macrostructure=macro_slug,
                    formLabelEn=form_en,
                    formLabelRu=form_ru,
                    formSummary=form_sum,
                    briefEn=brief_en,
                    briefRu=brief_ru,
                    seed=gen.get('seed'),
                    ymBytes=zx_info['ym_len'],
                    ayzBytes=zx_info['ayz_len'],
                    files=dict(
                        mp3=mp3_rel,
                        ym=ym_rel,
                        vt2=zx_info['vt2_rel'],
                        ayz=zx_info['ayz_rel'],
                        z80Asm=z80_asm_rel,
                        midi=mid_rel,
                    ),
                    sha256=dict(
                        mp3=sha256_file(dest / mp3_rel),
                        ym=sha256_file(dest / ym_rel),
                        vt2=sha256_file(dest / zx_info['vt2_rel']),
                        ayz=sha256_file(dest / zx_info['ayz_rel']),
                        z80Asm=sha256_file(dest / z80_asm_rel),
                        midi=sha256_file(dest / mid_rel),
                    ),
                    notes=compact_notes_for_roll(gen, float(track.get('duration', 0))),
                ))

        for entry in retained_existing:
            tid = entry['id']
            mp3_rel = entry['files']['mp3']
            ym_rel = entry['files']['ym']
            mid_rel = entry['files']['midi']
            vt2_rel = f'media/{tid}.vt2'
            ayz_rel = f'media/{tid}.ayz'
            if not (dest / vt2_rel).exists() or not (dest / ayz_rel).exists():
                zx_info = emit_zx_files_for_track(dest, tid, entry['titleEn'], float(entry['bpm']), entry['meter'], entry.get('formSummary', ''))
            else:
                zx_info = dict(vt2_rel=vt2_rel, ayz_rel=ayz_rel, ayz_len=(dest / ayz_rel).stat().st_size, ym_len=(dest / ym_rel).stat().st_size)
            upd = dict(entry)
            upd['stereo'] = 'ACB'
            upd['ymBytes'] = zx_info['ym_len']
            upd['ayzBytes'] = zx_info['ayz_len']
            upd['files'] = dict(mp3=mp3_rel, ym=ym_rel, vt2=zx_info['vt2_rel'], ayz=zx_info['ayz_rel'], z80Asm=z80_asm_rel, midi=mid_rel)
            upd['sha256'] = dict(
                mp3=sha256_file(dest / mp3_rel),
                ym=sha256_file(dest / ym_rel),
                vt2=sha256_file(dest / zx_info['vt2_rel']),
                ayz=sha256_file(dest / zx_info['ayz_rel']),
                z80Asm=sha256_file(dest / z80_asm_rel),
                midi=sha256_file(dest / mid_rel),
            )
            gallery_tracks.append(upd)

        gallery_tracks = interleave_gallery_entries(gallery_tracks)
    else:
        if not existing:
            raise SystemExit('No selected finalists found in data/ or existing gallery/.')
        with tempfile.TemporaryDirectory(prefix='ai4ay-gal-wav-') as tmp_wav_dir:
            tmp_wav_root = Path(tmp_wav_dir)
            ym_render_jobs = []
            for entry in existing:
                tid = entry['id']
                ym_rel = entry['files']['ym']
                mp3_rel = entry['files']['mp3']
                if args.reencode or not (dest / mp3_rel).exists():
                    ym_render_jobs.append(dict(
                        ym=str(dest / ym_rel),
                        out=str(tmp_wav_root / f'{tid}.wav'),
                        duration=float(entry.get('duration', 0)),
                        stereoMode='acb',
                    ))
            render_stereo_wavs_from_ym(node_bin, ym_render_jobs)

            for entry in existing:
                tid = entry['id']
                title_en = entry['titleEn']
                mp3_rel = entry['files']['mp3']
                ym_rel = entry['files']['ym']
                mid_rel = entry['files']['midi']
                stereo_wav = tmp_wav_root / f'{tid}.wav'
                if stereo_wav.exists():
                    subprocess.run([
                        ffmpeg, '-y', '-loglevel', 'error',
                        '-i', str(stereo_wav),
                        '-ac', '2', '-ar', '44100', '-b:a', args.bitrate,
                        '-metadata', f'title={title_en}',
                        '-metadata', 'artist=AI4AY (AY-3-8910 / Ayumi Stereo ACB)',
                        '-metadata', 'album=AI4AY ZX Spectrum Chiptune Finalists',
                        str(dest / mp3_rel),
                    ], check=True)
                zx_info = emit_zx_files_for_track(
                    dest,
                    tid,
                    title_en,
                    float(entry['bpm']),
                    entry['meter'],
                    entry.get('formSummary', ''),
                )
                updated = dict(entry)
                updated['stereo'] = 'ACB'
                updated['ymBytes'] = zx_info['ym_len']
                updated['ayzBytes'] = zx_info['ayz_len']
                updated['files'] = dict(
                    mp3=mp3_rel,
                    ym=ym_rel,
                    vt2=zx_info['vt2_rel'],
                    ayz=zx_info['ayz_rel'],
                    z80Asm=z80_asm_rel,
                    midi=mid_rel,
                )
                updated['sha256'] = dict(
                    mp3=sha256_file(dest / mp3_rel),
                    ym=sha256_file(dest / ym_rel),
                    vt2=sha256_file(dest / zx_info['vt2_rel']),
                    ayz=sha256_file(dest / zx_info['ayz_rel']),
                    z80Asm=sha256_file(dest / z80_asm_rel),
                    midi=sha256_file(dest / mid_rel),
                )
                gallery_tracks.append(updated)

    payload = dict(
        format='ai4ay-finalists-gallery',
        chip='AY-3-8910 (1.7734 MHz ZX Spectrum clock, 50 Hz YM6 frame rate, Ayumi ACB stereo renderer)',
        selection='Curated 4-5 star 3-channel AY-3-8910 compositions',
        count=len(gallery_tracks),
        tracks=[{k: v for k, v in t.items() if k != 'notes'} for t in gallery_tracks],
    )
    tracks_json_str = json.dumps(payload, ensure_ascii=False, indent=2)
    (dest / 'tracks.json').write_text(tracks_json_str, encoding='utf8')
    (dest / '.nojekyll').write_text('', encoding='utf8')

    n_five = sum(1 for t in gallery_tracks if int(t.get('rating', 0)) >= 5)
    n_four = len(gallery_tracks) - n_five
    n_keys = len({t.get('key') for t in gallery_tracks})
    n_forms = len({t.get('macrostructure') for t in gallery_tracks})

    embedded_json = json.dumps(dict(count=len(gallery_tracks), tracks=gallery_tracks), ensure_ascii=False, separators=(',', ':'))
    embedded_json = embedded_json.replace('</', '<\\/')
    html_out = (
        HTML_TEMPLATE
        .replace('__GALLERY_JSON__', embedded_json)
        .replace('__FINALIST_COUNT__', str(len(gallery_tracks)))
        .replace('__KEY_COUNT__', str(n_keys))
    )
    (dest / 'index.html').write_text(html_out, encoding='utf8')
    readme_md = (
        '# AI4AY Static Showcase & Finalists Gallery\n\n'
        'Live on GitHub Pages: **https://altsoph.github.io/AI4AY/**\n\n'
        f'English-first (`EN / RU`) project overview and interactive listening room featuring **{len(gallery_tracks)} curated 3-channel AY-3-8910 compositions** (`{n_five} × 5★` and `{n_four} × 4★`, zero duplicate seeds).\n\n'
        f'- Covers **7 AY-3-8910 ensemble modes** (`6` dedicated instrument & octave ensembles — celesta `+1 oct`, baritone cello `−1 oct` + high bells, baroque `8\'+4\'` harpsichord with 20 ms plectrum chiff, bowed fade-in swell & tremolo, phase-locked `R13` analog sawtooth synth bass with octave slap & free-window `R13` lead accents, and singing flute & lute — plus **multi-ensemble chapter rotation**) across **{n_forms} classic ZX Spectrum macrostructures**, **{n_keys} keys**, 4 meters (`4/4`, `3/4`, `6/8`, `2/4`), and `94–150 BPM`.\n'
        '- Open **[index.html](index.html)** directly in any browser (works offline via `file://` or on GitHub Pages, with project architecture notes, live 3-channel piano roll, stereo stage switch, clickable macrostructure sections, and loop).\n'
        '- `media/*.mp3` — cycle-accurate ACB stereo AY-3-8910 renders via Ayumi (1.7734 MHz ZX Spectrum clock).\n'
        '- `media/*.ym` — 50 Hz `YM6` hardware register streams for ZX Spectrum / Atari ST / YM players.\n'
        '- `media/*.vt2` — Vortex Tracker II modules (PT3.7 compatible) with hardware `R13` shapes and loop points.\n'
        '- `media/*.ayz` + `media/ai4ay_z80_player.asm` — bit-exact lossless compact Z80 `AYZ1` register streams (`~75%` smaller than `YM6`) and `sjasmplus` / `pasmo` `IM 1` / `IM 2` Z80 player with beat/bar/chapter sync flags.\n'
        '- `media/*.mid` — 3-channel arranged MIDI scores.\n'
        '- Metadata & SHA-256 checksums: [tracks.json](tracks.json).\n\n'
        'Rebuild from the working library (or refresh directly from `gallery/media/*.ym` with `--from-gallery --reencode`):\n\n'
        '```powershell\n'
        'python tools/build_gallery.py\n'
        '```\n'
    )
    (dest / 'README.md').write_text(readme_md, encoding='utf8')

    # Strict audit: zero franchise mentions and zero blind-test section leaks across text and MP3 ID3 tags
    banned_terms = ('dizzy', 'yolkfolk', 'magicland', 'seymour', 'blind test', 'blind-test', 'blind review', 'blind-review', 'слепые тесты', 'слепого отбора')
    for doc_name, content in [('index.html', html_out), ('tracks.json', tracks_json_str), ('README.md', readme_md)]:
        low = content.lower()
        for banned in banned_terms:
            if banned in low:
                raise AssertionError(f'Found banned term {banned!r} inside gallery/{doc_name}')
    for mp3_file in sorted(media_dir.glob('*.mp3')):
        head_text = mp3_file.read_bytes()[:4096].decode('utf8', errors='ignore').lower()
        for banned in banned_terms:
            if banned in head_text:
                raise AssertionError(f'Found banned ID3 term {banned!r} inside gallery/media/{mp3_file.name} (run with --reencode)')

    total_bytes = sum(p.stat().st_size for p in dest.rglob('*') if p.is_file())
    print(f'Built clean English-default gallery/ with {len(gallery_tracks)} finalists ({total_bytes / (1024 * 1024):.2f} MiB total)', flush=True)


if __name__ == '__main__':
    main()
