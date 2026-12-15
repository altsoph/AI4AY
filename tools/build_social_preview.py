"""Render the 1280x640 Open Graph / GitHub social preview card (assets/brand/social-preview.png) via headless Chrome."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BRAND_DIR = ROOT / 'assets/brand'
OUT_PNG = BRAND_DIR / 'social-preview.png'


def load_showcase_notes():
    """Load real 3-channel notes from the opening 5-star track in gallery/index.html (or fallback synthetic notes)."""
    idx_html = ROOT / 'gallery/index.html'
    if idx_html.exists():
        text = idx_html.read_text(encoding='utf8')
        marker = '<script id="gallery-data" type="application/json">'
        if marker in text:
            raw = text.split(marker, 1)[1].split('</script>', 1)[0].replace('<\\/', '</')
            data = json.loads(raw)
            if data.get('tracks'):
                t = data['tracks'][0]
                return dict(
                    duration=t['duration'],
                    formSummary=t['formSummary'],
                    notes=t['notes'],
                )
    return dict(duration=90.0, formSummary="AA' → BB' → AA'(full drop) → CC'(+5st) → A(+2)→A'(+4) → BB'(modal) → AA'(home)↺", notes=[])


CARD_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<style>
* { box-sizing: border-box; }
html, body {
  margin: 0;
  width: 1280px;
  height: 640px;
  overflow: hidden;
  background: #18191b;
  color: #eeeff0;
  font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
}
.card {
  width: 1280px;
  height: 640px;
  padding: 52px 64px 48px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  border: 1px solid #2b2e33;
  background: #18191b;
}
.top-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.brand-lockup {
  display: flex;
  align-items: center;
  gap: 20px;
}
.logo-wrap {
  width: 64px;
  height: 64px;
  display: block;
  flex-shrink: 0;
}
.logo-wrap svg {
  width: 64px;
  height: 64px;
  display: block;
  shape-rendering: crispEdges;
}
.wordmark {
  font: 600 40px/1 "Consolas", ui-monospace, monospace;
  letter-spacing: -0.02em;
  color: #eeeff0;
}
.chip-spec {
  font: 16px/1.3 "Consolas", ui-monospace, monospace;
  color: #b0b4ba;
  font-variant-numeric: tabular-nums;
}
.headline-block {
  margin-top: 20px;
  margin-bottom: 20px;
}
.headline-block h1 {
  margin: 0 0 12px;
  font-size: 38px;
  font-weight: 600;
  line-height: 1.22;
  letter-spacing: -0.015em;
  color: #eeeff0;
  max-width: 1080px;
}
.headline-block p {
  margin: 0;
  font-size: 20px;
  line-height: 1.45;
  color: #c2c6cc;
}
.roll-panel {
  background: #141517;
  border: 1px solid #393c40;
  border-radius: 6px;
  height: 216px;
  position: relative;
  overflow: hidden;
}
#roll {
  width: 1150px;
  height: 214px;
  display: block;
}
.playhead {
  position: absolute;
  top: 32px;
  bottom: 0;
  left: 38.2%;
  width: 2px;
  background: rgba(238, 239, 240, 0.82);
}
.footer-bar {
  margin-top: 20px;
  padding-top: 16px;
  border-top: 1px solid #393c40;
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 16px;
  color: #b0b4ba;
}
.legend {
  display: flex;
  align-items: center;
  gap: 28px;
}
.dot {
  display: inline-block;
  width: 10px;
  height: 10px;
  border-radius: 2px;
  margin-right: 8px;
  vertical-align: middle;
}
.site-url {
  font: 600 18px/1 "Consolas", ui-monospace, monospace;
  color: #e4ba79;
}
</style>
</head>
<body>
<div class="card">
  <div>
    <div class="top-row">
      <div class="brand-lockup">
        <span class="logo-wrap">__INLINE_SVG__</span>
        <span class="wordmark">AI4AY</span>
      </div>
      <span class="chip-spec">AY-3-8910 / YM2149 · 1.7734 MHz · 50 Hz YM6</span>
    </div>

    <div class="headline-block">
      <h1>Neural + algorithmic 3-channel ZX Spectrum chiptune workstation</h1>
      <p>4-bar GPU symbolic hooks · 10 game macrostructures · 6 AY instrument &amp; octave ensembles · Ayumi emulation</p>
    </div>

    <div class="roll-panel">
      <canvas id="roll" width="1150" height="214"></canvas>
      <div class="playhead"></div>
    </div>
  </div>

  <div class="footer-bar">
    <div class="legend">
      <span><i class="dot" style="background:#e4ba79"></i>Ch A · Lead + 1-ch echo</span>
      <span><i class="dot" style="background:#97c8bb"></i>Ch B · Counterpoint / bells / 8'+4'</span>
      <span><i class="dot" style="background:#d49a89"></i>Ch C · R13 sawtooth &amp; groove bass</span>
    </div>
    <span class="site-url">altsoph.github.io/AI4AY</span>
  </div>
</div>

<script>
const TRACK = __TRACK_JSON__;
(() => {
  const canvas = document.getElementById('roll');
  const dpr = 2;
  const w = 1150, h = 214;
  canvas.width = w * dpr;
  canvas.height = h * dpr;
  const ctx = canvas.getContext('2d');
  ctx.scale(dpr, dpr);

  const topBar = 32;
  ctx.fillStyle = '#1d1f23';
  ctx.fillRect(0, 0, w, topBar);
  ctx.strokeStyle = '#32353b';
  ctx.beginPath();
  ctx.moveTo(0, topBar + 0.5);
  ctx.lineTo(w, topBar + 0.5);
  ctx.stroke();

  const parts = (TRACK.formSummary || '').split(' → ').filter(Boolean);
  const dur = TRACK.duration || 90;
  const step = dur / Math.max(1, parts.length);
  ctx.font = '13px Consolas, ui-monospace, monospace';
  ctx.textBaseline = 'middle';
  parts.forEach((lbl, idx) => {
    const x = Math.round(((idx * step) / dur) * w);
    if (idx > 0) {
      ctx.strokeStyle = '#2b2e33';
      ctx.beginPath();
      ctx.moveTo(x + 0.5, 0);
      ctx.lineTo(x + 0.5, h);
      ctx.stroke();
    }
    ctx.fillStyle = idx === 2 ? '#e4ba79' : '#a9aeb6';
    ctx.fillText(lbl, x + 8, topBar / 2);
  });

  const notes = TRACK.notes || [];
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
  const bodyH = h - topBar - 14;

  for (const ch of [2, 1, 0]) {
    ctx.fillStyle = colors[ch];
    ctx.globalAlpha = ch === 0 ? 0.98 : 0.78;
    for (const n of notes) {
      if (n[3] !== ch) continue;
      const x = (n[0] / dur) * w;
      const nw = Math.max(2.0, (n[1] / dur) * w - 0.6);
      const y = topBar + 6 + (1 - (n[2] - minP) / span) * bodyH;
      ctx.fillRect(x, y, nw, ch === 0 ? 4.2 : 3.2);
    }
  }
  ctx.globalAlpha = 1;
})();
</script>
</body>
</html>
"""


def main():
    svg = (BRAND_DIR / 'favicon.svg').read_text(encoding='utf8').strip()
    track = load_showcase_notes()
    html = (
        CARD_HTML
        .replace('__INLINE_SVG__', svg)
        .replace('__TRACK_JSON__', json.dumps(track, ensure_ascii=False))
    )
    tmp_html = ROOT / 'build/social-preview-card.html'
    tmp_html.parent.mkdir(parents=True, exist_ok=True)
    tmp_html.write_text(html, encoding='utf8')

    with sync_playwright() as p:
        browser = p.chromium.launch(channel='chrome', headless=True)
        page = browser.new_page(viewport={'width': 1280, 'height': 640}, device_scale_factor=1)
        page.goto(tmp_html.as_uri())
        page.wait_for_selector('#roll')
        page.screenshot(path=str(OUT_PNG), clip={'x': 0, 'y': 0, 'width': 1280, 'height': 640})
        browser.close()

    size_kb = OUT_PNG.stat().st_size / 1024.0
    print(f'Rendered {OUT_PNG} (1280x640, {size_kb:.1f} KiB)', flush=True)


if __name__ == '__main__':
    main()
