"""Build a self-contained, git-friendly gallery of blind-selected AY-3-8910 finalists in gallery/."""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai4ay.storage import Library, read_json

EXCLUDED_CAVEATS = {
    # Early Round 101 / ablation tracks where blind review comments noted specific caveats
    'r101-heritage-wonderful-caprice-1',
    'r101-heritage-yolkfolk-ballad-1',
    'r101-sky-clockwork-minuet-1',
    'r105-heritage-harmony-tapestry-lute-air-1',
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


def select_finalists(manifest, feedback):
    fb_tracks = feedback.get('tracks', {})
    picked = []
    for t in manifest.get('tracks', []):
        tid = t['id']
        rnd_str = str(t.get('round', ''))
        if not rnd_str.isdigit() or int(rnd_str) < 101:
            continue
        if tid in EXCLUDED_CAVEATS:
            continue
        rev = fb_tracks.get(tid, {})
        rating = int(rev.get('rating') or 0)
        decision = rev.get('decision', '')
        if rating >= 4 and decision in ('keep', ''):
            picked.append((rating, decision == 'keep', int(rnd_str), tid, t, rev))
    picked.sort(key=lambda x: (-x[0], -int(x[1]), -x[2], x[3]))
    return picked


HTML_TEMPLATE = """<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI4AY · Finalists Gallery</title>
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
  --rose: #c8acc7;
  font: 14px/1.5 "Segoe UI", system-ui, -apple-system, sans-serif;
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text); }
a { color: var(--gold); text-decoration: none; }
a:hover { text-decoration: underline; text-underline-offset: 3px; }
button, select, input { font: inherit; color: inherit; }
button, select {
  background: var(--surface);
  border: 1px solid var(--line-strong);
  border-radius: 4px;
  padding: 6px 12px;
  cursor: pointer;
  transition: background-color 140ms cubic-bezier(0.22, 1, 0.36, 1), border-color 140ms cubic-bezier(0.22, 1, 0.36, 1);
}
button:hover, select:hover { background: #32353a; border-color: #898e95; }
button:focus-visible, select:focus-visible, input:focus-visible, a:focus-visible {
  outline: 2px solid var(--gold);
  outline-offset: 2px;
}
input[type=range], input[type=checkbox] { accent-color: var(--gold); }

.masthead {
  max-width: 1360px;
  margin: 0 auto;
  padding: 16px 24px;
  min-height: 64px;
  display: flex;
  align-items: center;
  gap: 20px;
  border-bottom: 1px solid var(--line);
}
.brand { font: 600 22px/1.2 "Consolas", ui-monospace, monospace; letter-spacing: -0.02em; }
.subtitle { color: var(--muted); font-size: 13px; }
.head-tools { margin-left: auto; display: flex; align-items: center; gap: 16px; font-size: 13px; }

main {
  max-width: 1360px;
  margin: 0 auto;
  padding: 24px;
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.15fr);
  gap: 32px;
  align-items: start;
}

.list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--line);
}
.filter-bar { display: flex; flex-wrap: wrap; gap: 8px; }
.filter-bar button { font-size: 12px; padding: 4px 10px; }
.filter-bar button[aria-pressed="true"] {
  color: var(--gold);
  border-color: var(--gold);
  background: #2d2a24;
}
.count-label { font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }

.track-list { list-style: none; margin: 0; padding: 0; }
.track-row {
  width: 100%;
  display: grid;
  grid-template-columns: 28px minmax(0, 1fr) auto;
  gap: 12px;
  align-items: baseline;
  text-align: left;
  background: transparent;
  border: 0;
  border-bottom: 1px solid var(--line);
  border-radius: 0;
  padding: 14px 8px;
}
.track-row:hover { background: #202226; }
.track-row[aria-current="true"] {
  background: #2b2822;
  border-bottom-color: var(--gold);
}
.row-idx { font: 12px "Consolas", ui-monospace, monospace; color: var(--muted); font-variant-numeric: tabular-nums; }
.track-row[aria-current="true"] .row-idx { color: var(--gold); }
.row-title { font-size: 14px; font-weight: 500; color: var(--text); display: block; }
.row-sub { font-size: 12px; color: var(--muted); display: block; margin-top: 2px; }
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
.stage h2 { margin: 6px 0 8px; font-size: 20px; font-weight: 600; line-height: 1.3; }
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
  height: 148px;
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
  top: 22px;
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
  margin: 8px 0 16px;
  color: var(--muted);
}
.dot { display: inline-block; width: 8px; height: 8px; border-radius: 2px; margin-right: 6px; vertical-align: middle; }

.transport { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.primary {
  background: #e2e0db;
  color: #18191b;
  border-color: #e2e0db;
  font-weight: 600;
  min-width: 108px;
}
.primary:hover { background: #f3f1ec; border-color: #f3f1ec; }
.loop-toggle { margin-left: auto; display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--ink-2); cursor: pointer; }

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

.form-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin: 12px 0 16px;
}
.sec-btn {
  font: 12px "Consolas", ui-monospace, monospace;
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

.downloads {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  padding-top: 12px;
  border-top: 1px solid var(--line);
  font-size: 12px;
}

footer {
  max-width: 1360px;
  margin: 0 auto;
  padding: 16px 24px 32px;
  border-top: 1px solid var(--line);
  color: var(--muted);
  font-size: 12px;
  display: flex;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
}

@media (max-width: 920px) {
  main { grid-template-columns: 1fr; gap: 20px; padding: 16px; }
  .stage { position: static; order: -1; }
  .masthead { padding: 12px 16px; flex-wrap: wrap; }
}
@media (prefers-reduced-motion: reduce) {
  * { transition: none !important; }
}
</style>
</head>
<body>
<header class="masthead">
  <span class="brand">AI4AY</span>
  <span class="subtitle" data-en="Blind-tested 3-channel AY-3-8910 finalists (ZX Spectrum 1.7734 MHz · 50 Hz YM6)" data-ru="Финалисты слепого отбора для 3-канального чипа AY-3-8910 (ZX Spectrum 1.7734 МГц · 50 Гц YM6)">Финалисты слепого отбора для 3-канального чипа AY-3-8910 (ZX Spectrum 1.7734 МГц · 50 Гц YM6)</span>
  <div class="head-tools">
    <label for="lang" class="subtitle" data-en="Language" data-ru="Язык">Язык</label>
    <select id="lang" aria-label="Language">
      <option value="ru">Русский</option>
      <option value="en">English</option>
    </select>
  </div>
</header>

<main>
  <section aria-label="Track list">
    <div class="list-head">
      <div class="filter-bar" role="group" aria-label="Source filter">
        <button type="button" data-filter="all" aria-pressed="true" data-en="All finalists" data-ru="Все финалисты">Все финалисты</button>
        <button type="button" data-filter="skytnt">SkyTNT</button>
        <button type="button" data-filter="dizzy-heritage">Dizzy DNA</button>
      </div>
      <span class="count-label" id="count-label"></span>
    </div>
    <div id="track-list" class="track-list" role="list"></div>
  </section>

  <section class="stage" aria-label="Player">
    <div class="stage-top">
      <span class="stage-kicker" id="stage-kicker"></span>
      <span class="stage-kicker" id="stage-rating"></span>
    </div>
    <h2 id="stage-title"></h2>
    <p class="stage-brief" id="stage-brief"></p>

    <div class="spec-line" id="stage-specs"></div>

    <div class="roll-box" id="roll-box" title="Click to seek">
      <canvas id="roll"></canvas>
      <div class="playhead" id="playhead"></div>
    </div>
    <div class="legend">
      <span><i class="dot" style="background:var(--gold)"></i><span data-en="Ch A · Lead melody" data-ru="Канал A · Ведущая мелодия">Канал A · Ведущая мелодия</span></span>
      <span><i class="dot" style="background:var(--mint)"></i><span data-en="Ch B · Counterpoint / 3rds duet" data-ru="Канал B · Контрапункт / терцовый дуэт">Канал B · Контрапункт / терцовый дуэт</span></span>
      <span><i class="dot" style="background:var(--rose)"></i><span data-en="Ch C · Bass" data-ru="Канал C · Бас">Канал C · Бас</span></span>
    </div>

    <div class="form-strip" id="form-strip" aria-label="Macrostructure sections"></div>

    <div class="transport">
      <button type="button" id="prev-btn" data-en="Prev" data-ru="Пред.">Пред.</button>
      <button type="button" id="play-btn" class="primary" data-en="Play" data-ru="Слушать">Слушать</button>
      <button type="button" id="next-btn" data-en="Next" data-ru="След.">След.</button>
      <label class="loop-toggle">
        <input type="checkbox" id="loop-chk" checked>
        <span data-en="Seamless loop" data-ru="Бесшовная петля">Бесшовная петля</span>
      </label>
    </div>

    <div class="seek-row">
      <span id="cur-time">0:00</span>
      <input type="range" id="seek" min="0" max="1000" value="0" aria-label="Seek">
      <span id="tot-time">0:00</span>
    </div>

    <audio id="audio" preload="metadata"></audio>

    <div class="downloads" id="downloads"></div>
  </section>
</main>

<footer>
  <span data-en="Offline-ready static gallery · Rendered via Ayumi (AY-3-8910) from 50 Hz YM6 register streams" data-ru="Автономная галерея · Рендер через точный эмулятор Ayumi (AY-3-8910) из 50 Гц потока регистров YM6">Автономная галерея · Рендер через точный эмулятор Ayumi (AY-3-8910) из 50 Гц потока регистров YM6</span>
  <a href="tracks.json">tracks.json</a>
</footer>

<script id="gallery-data" type="application/json">__GALLERY_JSON__</script>
<script>
(() => {
  const DATA = JSON.parse(document.getElementById('gallery-data').textContent);
  const tracks = DATA.tracks;
  let lang = localStorage.getItem('ai4ay-gallery-lang') || 'ru';
  let filter = 'all';
  let currentId = (location.hash.slice(1)) || tracks[0].id;
  if (!tracks.some(t => t.id === currentId)) currentId = tracks[0].id;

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

  function fmtTime(sec) {
    if (!Number.isFinite(sec) || sec < 0) return '0:00';
    const m = Math.floor(sec / 60);
    const s = Math.floor(sec % 60);
    return m + ':' + String(s).padStart(2, '0');
  }

  function visibleTracks() {
    return tracks.filter(t => filter === 'all' || t.source === filter);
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
      el.textContent = el.dataset[lang];
    });
    updatePlayLabel();
    renderList();
    renderStage(false);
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
      const srcLabel = t.source === 'dizzy-heritage' ? 'Dizzy DNA' : 'SkyTNT';
      const stars = '★'.repeat(t.rating);
      btn.innerHTML = `
        <span class="row-idx">${String(i + 1).padStart(2, '0')}</span>
        <span>
          <span class="row-title">${escapeHtml(t.cleanTitle)}</span>
          <span class="row-sub">${escapeHtml(srcLabel)} · ${escapeHtml(t.key)} · ${t.bpm} BPM · ${escapeHtml(t.meter)}</span>
        </span>
        <span class="row-meta"><span class="row-score">${stars}</span> · ${fmtTime(t.duration)}</span>
      `;
      btn.onclick = () => selectTrack(t.id, true);
      listEl.appendChild(btn);
    });
  }

  function escapeHtml(s) {
    return String(s || '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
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
    const srcLabel = t.source === 'dizzy-heritage' ? 'Dizzy DNA' : 'SkyTNT';
    document.getElementById('stage-kicker').textContent = `${srcLabel} · Round ${t.round} · ${t.id}`;
    document.getElementById('stage-rating').textContent = `${t.rating} / 5 ★` + (t.decision === 'keep' ? ' · keep' : '');
    document.getElementById('stage-title').textContent = t.cleanTitle;
    document.getElementById('stage-brief').textContent = t.brief || '';

    const specs = [
      [lang === 'ru' ? 'Тональность' : 'Key', t.key],
      [lang === 'ru' ? 'Темп' : 'Tempo', `${t.bpm} BPM (${t.meter})`],
      [lang === 'ru' ? 'Длительность' : 'Duration', fmtTime(t.duration)],
    ];
    if (t.lineage) specs.push([lang === 'ru' ? 'Наследие' : 'Lineage', t.lineage]);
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
    dl.innerHTML = `
      <a href="${t.files.mp3}" download>${lang === 'ru' ? 'Скачать MP3 (AY-3-8910)' : 'Download MP3 (AY-3-8910)'}</a>
      <a href="${t.files.ym}" download>${lang === 'ru' ? 'Скачать YM6 (регистры 50 Гц)' : 'Download YM6 (50 Hz registers)'}</a>
      <a href="${t.files.midi}" download>${lang === 'ru' ? 'Скачать MIDI (3 канала)' : 'Download MIDI (3 channels)'}</a>
    `;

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
    const h = rollBox.clientHeight || 148;
    rollCanvas.width = Math.round(w * dpr);
    rollCanvas.height = Math.round(h * dpr);
    const ctx = rollCanvas.getContext('2d');
    ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, w, h);

    const topBar = 22;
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
    const colors = ['#e4ba79', '#97c8bb', '#c8acc7'];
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

  langSel.onchange = () => {
    lang = langSel.value;
    localStorage.setItem('ai4ay-gallery-lang', lang);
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=ROOT / 'data')
    parser.add_argument('--dest', type=Path, default=ROOT / 'gallery')
    parser.add_argument('--bitrate', default='96k')
    args = parser.parse_args()

    ffmpeg = find_ffmpeg()
    library = Library(args.data)
    manifest = library.manifest()
    feedback = library.feedback()
    picked = select_finalists(manifest, feedback)
    if not picked:
        raise SystemExit('No blind-selected finalists found.')

    dest = args.dest
    media_dir = dest / 'media'
    if dest.exists():
        shutil.rmtree(dest)
    media_dir.mkdir(parents=True, exist_ok=True)

    gallery_tracks = []
    for rating, _, rnd, tid, track, rev in picked:
        gen = find_generated_record(args.data, track)
        style = gen.get('style', {})
        clean_title = track['title'].split('·')[0].strip()

        wav_src = args.data / 'public' / track['files']['ayumi']
        ym_src = args.data / 'public' / track['files']['ym']
        mid_src = args.data / 'public' / track['files']['midi']

        mp3_rel = f'media/{tid}.mp3'
        ym_rel = f'media/{tid}.ym'
        mid_rel = f'media/{tid}.mid'

        subprocess.run([
            ffmpeg, '-y', '-loglevel', 'error',
            '-i', str(wav_src),
            '-ac', '1', '-ar', '44100', '-b:a', args.bitrate,
            '-metadata', f'title={track["title"]}',
            '-metadata', 'artist=AI4AY (AY-3-8910 / Ayumi)',
            '-metadata', 'album=AI4AY Blind-Tested Finalists',
            str(dest / mp3_rel),
        ], check=True)
        shutil.copy2(ym_src, dest / ym_rel)
        shutil.copy2(mid_src, dest / mid_rel)

        meter_arr = style.get('meter') or track.get('meter') or [4, 4]
        meter_str = f'{meter_arr[0]}/{meter_arr[1]}'
        bpm_val = round(float(style.get('exactBpm') or style.get('bpm') or track.get('bpm') or 115), 1)
        if bpm_val.is_integer():
            bpm_val = int(bpm_val)

        gallery_tracks.append(dict(
            id=tid,
            round=str(rnd),
            title=track['title'],
            cleanTitle=clean_title,
            source=track['source'],
            model=gen.get('model', track.get('model', '')),
            rating=rating,
            decision=rev.get('decision', ''),
            key=style.get('key', track.get('key', '')),
            bpm=bpm_val,
            meter=meter_str,
            duration=round(float(track.get('duration', 0)), 2),
            macrostructure=style.get('form', ''),
            formSummary=gen.get('formSummary', track.get('formSummary', '')),
            lineage=gen.get('lineage', style.get('lineage', '')),
            brief=re.sub(r'^\[[^\]]+\]\s*', '', (gen.get('musicalBrief') or style.get('brief') or track.get('brief', ''))).strip(),
            seed=gen.get('seed'),
            files=dict(mp3=mp3_rel, ym=ym_rel, midi=mid_rel),
            sha256=dict(
                mp3=sha256_file(dest / mp3_rel),
                ym=sha256_file(dest / ym_rel),
                midi=sha256_file(dest / mid_rel),
            ),
            notes=compact_notes_for_roll(gen, float(track.get('duration', 0))),
        ))
        print(f'Packed finalist {tid} ({rating}★ {rev.get("decision", "")}) -> {mp3_rel}', flush=True)

    payload = dict(
        format='ai4ay-finalists-gallery',
        chip='AY-3-8910 (1.7734 MHz ZX Spectrum clock, 50 Hz YM6 frame rate, Ayumi renderer)',
        selection='Blind-reviewed finalists rated 4-5 stars (Rounds 101-106)',
        count=len(gallery_tracks),
        tracks=[{k: v for k, v in t.items() if k != 'notes'} for t in gallery_tracks],
    )
    (dest / 'tracks.json').write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf8')

    embedded_json = json.dumps(dict(count=len(gallery_tracks), tracks=gallery_tracks), ensure_ascii=False, separators=(',', ':'))
    # Prevent accidental </script> termination
    embedded_json = embedded_json.replace('</', '<\\/')
    html_out = HTML_TEMPLATE.replace('__GALLERY_JSON__', embedded_json)
    (dest / 'index.html').write_text(html_out, encoding='utf8')

    readme_md = (
        '# AI4AY Finalists Gallery\n\n'
        f'Self-contained gallery of **{len(gallery_tracks)} blind-selected 3-channel AY-3-8910 finalists** (`5★` and `4★` blind ratings from Rounds 101–106: SkyTNT & Dizzy DNA mechanical macrostructure compositions).\n\n'
        '- Open **[index.html](index.html)** directly in any browser (works offline via `file://` or on GitHub Pages, with live 3-channel piano roll, clickable macrostructure sections, seamless loop, and RU/EN switch).\n'
        '- `media/*.mp3` — authentic AY-3-8910 renders via Ayumi (1.7734 MHz ZX Spectrum clock).\n'
        '- `media/*.ym` — 50 Hz `YM6!` hardware register streams for ZX Spectrum / Atari ST / YM players.\n'
        '- `media/*.mid` — 3-channel arranged MIDI scores.\n'
        '- Metadata & SHA-256 checksums: [tracks.json](tracks.json).\n\n'
        'Rebuild from the working library:\n\n'
        '```powershell\n'
        'python tools/build_gallery.py\n'
        '```\n'
    )
    (dest / 'README.md').write_text(readme_md, encoding='utf8')

    total_bytes = sum(p.stat().st_size for p in dest.rglob('*') if p.is_file())
    print(f'Built gallery/ with {len(gallery_tracks)} finalists ({total_bytes / (1024 * 1024):.2f} MiB total)', flush=True)


if __name__ == '__main__':
    main()
