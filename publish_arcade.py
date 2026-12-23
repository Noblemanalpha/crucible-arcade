#!/usr/bin/env python3
"""
Crucible Playable Arcade — Static Site Generator & Publisher
Stages ONLY public built Three.js game dist/ bundles, compressed JPEG covers,
games.json, and a mobile-first index.html into public/.
Zero private data, zero secrets, zero HQ OS files.

Usage:
  python publish_arcade.py          # Build public/ locally
  python publish_arcade.py --push   # Build, commit, and git push to trigger instant Vercel deploy
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from PIL import Image

CATALOG_PATH = Path(
    r"C:\Users\matth\.gemini\antigravity\brain\af04e9f3-e08e-4fe3-9f2e-d7ae60f2a9eb\CRUCIBLE_50_GAMES.json"
)
CATALOG_PHASE2_PATH = Path(
    r"C:\Users\matth\.gemini\antigravity\brain\af04e9f3-e08e-4fe3-9f2e-d7ae60f2a9eb\CRUCIBLE_51_TO_100_GAMES.json"
)
SCRATCH_DIR = Path(r"C:\Users\matth\.gemini\antigravity\scratch")
SITE_DIR = Path(__file__).resolve().parent
PUBLIC_DIR = SITE_DIR / "public"
GAMES_OUT_DIR = PUBLIC_DIR / "games"
COVERS_OUT_DIR = PUBLIC_DIR / "covers"

BACK_PILL_MARKER = "<!-- crucible-arcade-back-pill -->"
BACK_PILL_SNIPPET = """
<!-- crucible-arcade-back-pill -->
<script>
(function(){
  if (window.self !== window.top) return;
  function mountBackPill() {
    if (document.getElementById('crucible-arcade-back')) return;
    var a = document.createElement('a');
    a.id = 'crucible-arcade-back';
    a.href = '../../';
    a.setAttribute('aria-label', 'Back to Crucible Arcade');
    a.innerHTML = '<span style="font-size:13px;line-height:1;">&#9664;</span><span>Arcade</span>';
    a.style.cssText = [
      'position:fixed',
      'left:0',
      'top:50%',
      'transform:translateY(-50%)',
      'z-index:2147483647',
      'display:inline-flex',
      'align-items:center',
      'gap:5px',
      'padding:8px 11px 8px 8px',
      'background:rgba(13,18,30,0.78)',
      'color:#f1f5f9',
      'border:1px solid rgba(255,255,255,0.18)',
      'border-left:none',
      'border-radius:0 12px 12px 0',
      'font:700 12px/1 system-ui,-apple-system,Segoe UI,Roboto,sans-serif',
      'text-decoration:none',
      'letter-spacing:0.02em',
      'backdrop-filter:blur(8px)',
      '-webkit-backdrop-filter:blur(8px)',
      'box-shadow:0 4px 16px rgba(0,0,0,0.35)',
      'opacity:0.78',
      'touch-action:manipulation',
      '-webkit-tap-highlight-color:transparent'
    ].join(';');
    document.body.appendChild(a);
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', mountBackPill, { once: true });
  } else {
    mountBackPill();
  }
})();
</script>
"""


def _ensure_relative_paths(html: str) -> str:
    # Normalize root-relative Vite paths ("/assets/...") -> "./assets/..."
    html = re.sub(r'(\b(?:src|href)=["\'])/(assets/)', r'\1./\2', html)
    if BACK_PILL_MARKER not in html:
        if "</body>" in html:
            html = html.replace("</body>", BACK_PILL_SNIPPET + "\n</body>", 1)
        else:
            html += BACK_PILL_SNIPPET
    return html


def _find_cover_source(game_dir: Path) -> Path | None:
    store_dir = game_dir / "dist_portals" / "store_assets"
    preferred = store_dir / "cover-1920x1080.png"
    if preferred.exists():
        return preferred
    if store_dir.exists():
        for cand in sorted(store_dir.glob("cover*.png")):
            return cand
        for cand in sorted(store_dir.glob("*.png")):
            return cand
    return None


def _convert_cover(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as img:
        rgb = img.convert("RGB")
        resized = rgb.resize((960, 540), Image.Resampling.LANCZOS)
        resized.save(dst, format="JPEG", quality=84, optimize=True, progressive=True)


def _measure_portal_zips(game_dir: Path) -> tuple[int, int]:
    portals_dir = game_dir / "dist_portals"
    if not portals_dir.exists():
        return 0, 0
    zips = sorted(portals_dir.glob("*.zip"))
    web_zips = [z for z in zips if z.name.endswith("-web.zip")]
    ref_zip = web_zips[0] if web_zips else (zips[0] if zips else None)
    web_kb = round(ref_zip.stat().st_size / 1024) if ref_zip else 0
    return len(zips), web_kb


def _copy_dist(src_dist: Path, dst_game: Path) -> None:
    if dst_game.exists():
        shutil.rmtree(dst_game)
    shutil.copytree(src_dist, dst_game)
    index_path = dst_game / "index.html"
    raw_html = index_path.read_text(encoding="utf-8")
    index_path.write_text(_ensure_relative_paths(raw_html), encoding="utf-8")


def _write_headers_and_vercel_json() -> None:
    headers_txt = """/games.json
  Cache-Control: public, max-age=0, must-revalidate

/index.html
  Cache-Control: public, max-age=0, must-revalidate

/games/*/assets/*
  Cache-Control: public, max-age=31536000, immutable

/covers/*
  Cache-Control: public, max-age=86400, stale-while-revalidate=604800
"""
    (PUBLIC_DIR / "_headers").write_text(headers_txt, encoding="utf-8")

    cfg = {
        "cleanUrls": True,
        "outputDirectory": "public",
        "headers": [
            {
                "source": "/games.json",
                "headers": [
                    {"key": "Cache-Control", "value": "public, max-age=0, must-revalidate"}
                ],
            },
            {
                "source": "/games/(.*)/assets/(.*)",
                "headers": [
                    {"key": "Cache-Control", "value": "public, max-age=31536000, immutable"}
                ],
            },
            {
                "source": "/covers/(.*)",
                "headers": [
                    {"key": "Cache-Control", "value": "public, max-age=86400, stale-while-revalidate=604800"}
                ],
            },
        ],
    }
    (SITE_DIR / "vercel.json").write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")


def _build_index_html(payload: dict[str, Any]) -> str:
    built = payload["builtCount"]
    total = payload["totalCatalog"]
    zips = payload["totalPortalZips"]
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />
  <meta name="theme-color" content="#0b0f19" />
  <meta name="apple-mobile-web-app-capable" content="yes" />
  <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />
  <title>Crucible Playable Arcade ({built}/{total})</title>
  <meta name="description" content="Play {built} finished Crucible Three.js HTML5 games right on your phone or desktop." />
  <link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='16' fill='%230b0f19'/%3E%3Cpath d='M22 18l26 14-26 14V18z' fill='%2322c55e'/%3E%3C/svg%3E" />
  <style>
    :root {{
      --bg: #0b0f19;
      --bg-elev: #121827;
      --bg-card: #151c2e;
      --border: rgba(255, 255, 255, 0.08);
      --border-strong: rgba(255, 255, 255, 0.16);
      --text: #f3f6fc;
      --muted: #94a3b8;
      --dim: #64748b;
      --accent: #22c55e;
      --accent-hover: #16a34a;
      --accent-glow: rgba(34, 197, 94, 0.28);
      --gold: #facc15;
      --blue: #38bdf8;
      --radius: 16px;
    }}
    * {{ box-sizing: border-box; -webkit-tap-highlight-color: transparent; }}
    html, body {{
      margin: 0;
      padding: 0;
      background: var(--bg);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, Helvetica, Arial, sans-serif;
      -webkit-font-smoothing: antialiased;
      min-height: 100dvh;
    }}
    body {{
      background-image:
        radial-gradient(900px 420px at 50% -120px, rgba(34, 197, 94, 0.12), transparent 65%),
        radial-gradient(600px 360px at 100% 0%, rgba(56, 189, 248, 0.09), transparent 60%);
      padding-bottom: max(36px, env(safe-area-inset-bottom));
    }}
    .wrap {{
      max-width: 1220px;
      margin: 0 auto;
      padding: max(14px, env(safe-area-inset-top)) 14px 24px;
    }}
    .topbar {{
      display: flex;
      flex-direction: column;
      gap: 12px;
      padding: 16px;
      background: linear-gradient(180deg, rgba(21, 28, 46, 0.92), rgba(18, 24, 39, 0.86));
      border: 1px solid var(--border);
      border-radius: 20px;
      box-shadow: 0 12px 32px rgba(0, 0, 0, 0.35);
      margin-bottom: 14px;
    }}
    .brand-row {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
    }}
    .brand {{
      display: flex;
      align-items: center;
      gap: 11px;
    }}
    .logo-badge {{
      width: 40px;
      height: 40px;
      border-radius: 12px;
      background: linear-gradient(135deg, #22c55e, #0ea5e9);
      display: grid;
      place-items: center;
      font-size: 20px;
      font-weight: 900;
      color: #06110a;
      box-shadow: 0 6px 20px var(--accent-glow);
      flex-shrink: 0;
    }}
    h1 {{
      margin: 0;
      font-size: clamp(19px, 4.6vw, 26px);
      font-weight: 800;
      letter-spacing: -0.02em;
      line-height: 1.15;
    }}
    .subtitle {{
      margin: 2px 0 0;
      color: var(--muted);
      font-size: 13px;
    }}
    .stats-row {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }}
    .stat-pill {{
      display: inline-flex;
      align-items: center;
      gap: 7px;
      padding: 7px 12px;
      border-radius: 999px;
      background: rgba(255, 255, 255, 0.05);
      border: 1px solid var(--border);
      font-size: 13px;
      font-weight: 700;
      color: var(--text);
    }}
    .stat-pill.live {{
      background: rgba(34, 197, 94, 0.14);
      border-color: rgba(34, 197, 94, 0.36);
      color: #86efac;
    }}
    .dot {{
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: var(--accent);
      box-shadow: 0 0 10px var(--accent);
    }}
    .controls-bar {{
      display: flex;
      flex-direction: column;
      gap: 10px;
      margin-bottom: 16px;
      position: sticky;
      top: 0;
      z-index: 30;
      background: rgba(11, 15, 25, 0.88);
      backdrop-filter: blur(12px);
      -webkit-backdrop-filter: blur(12px);
      padding: 10px 0 8px;
    }}
    .search-wrap {{
      position: relative;
      display: flex;
      align-items: center;
    }}
    .search-icon {{
      position: absolute;
      left: 14px;
      color: var(--dim);
      font-size: 15px;
      pointer-events: none;
    }}
    #search-input {{
      width: 100%;
      height: 46px;
      padding: 0 42px 0 40px;
      border-radius: 13px;
      border: 1px solid var(--border-strong);
      background: var(--bg-elev);
      color: var(--text);
      font-size: 16px;
      outline: none;
      transition: border-color 0.15s ease, box-shadow 0.15s ease;
    }}
    #search-input:focus {{
      border-color: var(--accent);
      box-shadow: 0 0 0 3px rgba(34, 197, 94, 0.18);
    }}
    #clear-search {{
      position: absolute;
      right: 10px;
      width: 30px;
      height: 30px;
      border-radius: 8px;
      border: none;
      background: rgba(255, 255, 255, 0.08);
      color: var(--muted);
      font-size: 16px;
      cursor: pointer;
      display: none;
    }}
    .chips {{
      display: flex;
      gap: 8px;
      overflow-x: auto;
      padding-bottom: 4px;
      scrollbar-width: none;
      -webkit-overflow-scrolling: touch;
    }}
    .chips::-webkit-scrollbar {{ display: none; }}
    .chip {{
      flex: 0 0 auto;
      height: 36px;
      padding: 0 13px;
      border-radius: 999px;
      border: 1px solid var(--border);
      background: var(--bg-elev);
      color: var(--muted);
      font-size: 13px;
      font-weight: 600;
      cursor: pointer;
      white-space: nowrap;
      transition: all 0.15s ease;
    }}
    .chip.active {{
      background: var(--text);
      color: #0b0f19;
      border-color: var(--text);
      font-weight: 700;
    }}
    .grid {{
      display: grid;
      grid-template-columns: 1fr;
      gap: 16px;
    }}
    @media (min-width: 640px) {{
      .grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
    }}
    @media (min-width: 1020px) {{
      .grid {{ grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 18px; }}
      .wrap {{ padding: 20px 22px 40px; }}
    }}
    .card {{
      display: flex;
      flex-direction: column;
      background: var(--bg-card);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      overflow: hidden;
      box-shadow: 0 10px 28px rgba(0, 0, 0, 0.32);
      transition: transform 0.18s ease, border-color 0.18s ease;
    }}
    @media (hover: hover) {{
      .card:hover {{
        transform: translateY(-2px);
        border-color: rgba(255, 255, 255, 0.2);
      }}
    }}
    .cover-box {{
      position: relative;
      aspect-ratio: 16 / 9;
      background: #0d1322;
      overflow: hidden;
      display: block;
    }}
    .cover-box img {{
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
    }}
    .badge-tl {{
      position: absolute;
      top: 10px;
      left: 10px;
      padding: 5px 9px;
      border-radius: 999px;
      background: rgba(11, 15, 25, 0.84);
      border: 1px solid rgba(255, 255, 255, 0.16);
      backdrop-filter: blur(6px);
      font-size: 11px;
      font-weight: 800;
      color: #e2e8f0;
      letter-spacing: 0.03em;
    }}
    .badge-tr {{
      position: absolute;
      top: 10px;
      right: 10px;
      padding: 5px 9px;
      border-radius: 999px;
      background: rgba(11, 15, 25, 0.88);
      border: 1px solid rgba(250, 204, 21, 0.45);
      backdrop-filter: blur(6px);
      font-size: 12px;
      font-weight: 800;
      color: var(--gold);
    }}
    .badge-br {{
      position: absolute;
      bottom: 8px;
      right: 10px;
      padding: 3px 8px;
      border-radius: 8px;
      background: rgba(11, 15, 25, 0.82);
      color: #bae6fd;
      font-size: 11px;
      font-weight: 700;
    }}
    .card-body {{
      padding: 14px;
      display: flex;
      flex-direction: column;
      gap: 9px;
      flex: 1;
    }}
    .meta-line {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      font-size: 11px;
      font-weight: 700;
      color: var(--blue);
      text-transform: uppercase;
      letter-spacing: 0.04em;
    }}
    .wave-tag {{
      color: var(--muted);
      font-weight: 600;
      text-transform: none;
      letter-spacing: 0;
    }}
    .card-title {{
      margin: 0;
      font-size: 18px;
      font-weight: 800;
      line-height: 1.2;
      letter-spacing: -0.015em;
    }}
    .twist {{
      margin: 0;
      color: #cbd5e1;
      font-size: 13.5px;
      line-height: 1.42;
      display: -webkit-box;
      -webkit-line-clamp: 2;
      -webkit-box-orient: vertical;
      overflow: hidden;
    }}
    .qa-line {{
      font-size: 12px;
      color: var(--muted);
      background: rgba(255, 255, 255, 0.035);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 7px 10px;
      line-height: 1.35;
    }}
    .controls-hint {{
      font-size: 11.5px;
      color: var(--dim);
      line-height: 1.35;
    }}
    .actions {{
      margin-top: auto;
      padding-top: 6px;
      display: flex;
      gap: 8px;
    }}
    .btn-play {{
      flex: 1;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 8px;
      min-height: 48px;
      padding: 11px 14px;
      border-radius: 12px;
      background: linear-gradient(180deg, #22c55e, #16a34a);
      color: #052e16;
      font-size: 14.5px;
      font-weight: 900;
      letter-spacing: 0.02em;
      text-decoration: none;
      box-shadow: 0 6px 18px var(--accent-glow);
      transition: transform 0.12s ease, filter 0.12s ease;
    }}
    .btn-play:active {{ transform: scale(0.98); }}
    @media (hover: hover) {{
      .btn-play:hover {{ filter: brightness(1.06); }}
    }}
    .btn-inline {{
      display: none;
      align-items: center;
      justify-content: center;
      gap: 6px;
      min-height: 48px;
      padding: 0 13px;
      border-radius: 12px;
      border: 1px solid var(--border-strong);
      background: rgba(255, 255, 255, 0.06);
      color: var(--text);
      font-size: 13px;
      font-weight: 700;
      cursor: pointer;
      white-space: nowrap;
    }}
    .btn-inline:hover {{ background: rgba(255, 255, 255, 0.12); }}
    @media (min-width: 768px) {{
      .btn-inline {{ display: inline-flex; }}
    }}
    .empty {{
      text-align: center;
      padding: 48px 16px;
      color: var(--muted);
      font-size: 15px;
    }}
    footer {{
      margin-top: 28px;
      text-align: center;
      font-size: 12px;
      color: var(--dim);
    }}
    /* Desktop Inline Play Modal */
    .modal-backdrop {{
      position: fixed;
      inset: 0;
      z-index: 1000;
      background: rgba(5, 8, 16, 0.88);
      backdrop-filter: blur(8px);
      display: none;
      flex-direction: column;
      padding: 14px;
    }}
    .modal-backdrop.open {{ display: flex; }}
    .modal-bar {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 10px 14px;
      background: var(--bg-elev);
      border: 1px solid var(--border-strong);
      border-bottom: none;
      border-radius: 14px 14px 0 0;
    }}
    .modal-title {{
      font-size: 15px;
      font-weight: 800;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }}
    .modal-btns {{
      display: flex;
      gap: 8px;
      flex-shrink: 0;
    }}
    .modal-btn {{
      padding: 7px 12px;
      border-radius: 9px;
      border: 1px solid var(--border-strong);
      background: rgba(255, 255, 255, 0.07);
      color: var(--text);
      font-size: 12.5px;
      font-weight: 700;
      cursor: pointer;
      text-decoration: none;
    }}
    .modal-btn.close {{
      background: rgba(239, 68, 68, 0.18);
      border-color: rgba(239, 68, 68, 0.4);
      color: #fca5a5;
    }}
    .modal-frame {{
      flex: 1;
      width: 100%;
      border: 1px solid var(--border-strong);
      border-radius: 0 0 14px 14px;
      background: #000;
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <header class="topbar">
      <div class="brand-row">
        <div class="brand">
          <div class="logo-badge">&#9654;</div>
          <div>
            <h1>Crucible Playable Arcade</h1>
            <p class="subtitle">Mobile-first Three.js HTML5 vault &bull; Tap any game to play full-screen</p>
          </div>
        </div>
        <div class="stats-row">
          <span class="stat-pill live"><span class="dot"></span><span id="stat-built">{built} / {total} Finished &amp; Playable</span></span>
          <span class="stat-pill" id="stat-zips">&#128230; {zips} Portal ZIPs</span>
        </div>
      </div>
    </header>

    <section class="controls-bar" aria-label="Search and filter games">
      <div class="search-wrap">
        <span class="search-icon">&#128269;</span>
        <input id="search-input" type="search" placeholder="Search games, mechanics, or tags..." autocomplete="off" />
        <button id="clear-search" type="button" aria-label="Clear search">&times;</button>
      </div>
      <div class="chips" id="bucket-chips" role="tablist" aria-label="Game categories"></div>
    </section>

    <main id="game-grid" class="grid" aria-live="polite"></main>
    <div id="empty-state" class="empty" style="display:none;">No matching games found. Try clearing your search or category filter.</div>

    <footer id="footer-meta">Crucible Solutions LLC &bull; Updated <span id="updated-at"></span></footer>
  </div>

  <div id="play-modal" class="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="modal-game-title">
    <div class="modal-bar">
      <span id="modal-game-title" class="modal-title">Loading...</span>
      <div class="modal-btns">
        <button id="modal-reload" class="modal-btn" type="button">&#8635; Reload</button>
        <a id="modal-fullscreen" class="modal-btn" href="#" target="_self">&#8599; Full Screen</a>
        <button id="modal-close" class="modal-btn close" type="button">&times; Close</button>
      </div>
    </div>
    <iframe id="modal-iframe" class="modal-frame" allow="fullscreen; autoplay; gamepad" allowfullscreen></iframe>
  </div>

  <script>
    const state = {{
      data: null,
      bucket: 'ALL',
      query: ''
    }};

    const els = {{
      grid: document.getElementById('game-grid'),
      chips: document.getElementById('bucket-chips'),
      search: document.getElementById('search-input'),
      clear: document.getElementById('clear-search'),
      empty: document.getElementById('empty-state'),
      statBuilt: document.getElementById('stat-built'),
      statZips: document.getElementById('stat-zips'),
      updatedAt: document.getElementById('updated-at'),
      modal: document.getElementById('play-modal'),
      modalTitle: document.getElementById('modal-game-title'),
      modalFrame: document.getElementById('modal-iframe'),
      modalReload: document.getElementById('modal-reload'),
      modalFull: document.getElementById('modal-fullscreen'),
      modalClose: document.getElementById('modal-close')
    }};

    function esc(s) {{
      return String(s ?? '').replace(/[&<>"']/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c]));
    }}

    function shortBucket(b) {{
      if (!b) return 'Arcade';
      if (b.includes('.io')) return '.io & 2P';
      if (b.includes('Driving')) return 'Drift & Stunt';
      if (b.includes('Merge')) return 'Merge & TD';
      if (b.includes('Stickman')) return '1-Button Reflex';
      if (b.includes('Puzzles')) return 'Viral Puzzles';
      if (b.includes('Idle')) return 'Idle & Tycoon';
      if (b.includes('Obby') || b.includes('Obbies')) return 'Obby & Escape';
      if (b.includes('Sports')) return 'Sports & Survival';
      return b;
    }}

    function renderChips() {{
      const games = state.data.games;
      const counts = new Map();
      for (const g of games) {{
        counts.set(g.bucket, (counts.get(g.bucket) || 0) + 1);
      }}
      const items = [['ALL', `All (${{games.length}})`]];
      for (const [b, c] of counts.entries()) {{
        items.push([b, `${{shortBucket(b)}} (${{c}})`]);
      }}
      els.chips.innerHTML = items.map(([val, label]) => `
        <button class="chip ${{state.bucket === val ? 'active' : ''}}" type="button" data-bucket="${{esc(val)}}">${{esc(label)}}</button>
      `).join('');
    }}

    function renderGrid() {{
      const q = state.query.trim().toLowerCase();
      const filtered = state.data.games.filter(g => {{
        if (state.bucket !== 'ALL' && g.bucket !== state.bucket) return false;
        if (!q) return true;
        const hay = `${{g.title}} ${{g.bucket}} ${{g.viralTwist20}} ${{g.qaSummary}} ${{g.controls}} ${{g.buildWave}}`.toLowerCase();
        return hay.includes(q);
      }});

      els.empty.style.display = filtered.length ? 'none' : 'block';
      els.grid.innerHTML = filtered.map(g => {{
        const idPad = String(g.id).padStart(2, '0');
        const zipLabel = g.webZipKb ? `${{g.webZipKb}} KB` : 'WebGL';
        return `
          <article class="card">
            <a class="cover-box" href="${{esc(g.playUrl)}}" aria-label="Play ${{esc(g.title)}}">
              <img src="${{esc(g.coverUrl)}}" alt="${{esc(g.title)}} cover" width="960" height="540" loading="lazy" decoding="async" />
              <span class="badge-tl">#${{idPad}}</span>
              <span class="badge-tr">&#9733; ${{esc(g.qaScore || 'PASS')}} PASS</span>
              <span class="badge-br">${{esc(zipLabel)}}</span>
            </a>
            <div class="card-body">
              <div class="meta-line">
                <span>${{esc(shortBucket(g.bucket))}}</span>
                <span class="wave-tag">${{esc(g.buildWave)}}</span>
              </div>
              <h2 class="card-title">${{esc(g.title)}}</h2>
              <p class="twist">${{esc(g.viralTwist20)}}</p>
              <div class="qa-line">${{esc(g.qaSummary)}}</div>
              <div class="controls-hint">${{esc(g.controls)}}</div>
              <div class="actions">
                <a class="btn-play" href="${{esc(g.playUrl)}}">&#9654; TAP TO PLAY ON PHONE</a>
                <button class="btn-inline" type="button" data-inline-url="${{esc(g.playUrl)}}" data-inline-title="${{esc(g.title)}}">&#9974; Inline</button>
              </div>
            </div>
          </article>
        `;
      }}).join('');
    }}

    function openInline(url, title) {{
      els.modalTitle.textContent = title;
      els.modalFull.href = url;
      els.modalFrame.src = url;
      els.modal.classList.add('open');
      document.body.style.overflow = 'hidden';
    }}

    function closeInline() {{
      els.modal.classList.remove('open');
      els.modalFrame.src = 'about:blank';
      document.body.style.overflow = '';
    }}

    els.chips.addEventListener('click', (e) => {{
      const btn = e.target.closest('.chip');
      if (!btn) return;
      state.bucket = btn.dataset.bucket;
      renderChips();
      renderGrid();
    }});

    els.grid.addEventListener('click', (e) => {{
      const btn = e.target.closest('.btn-inline');
      if (!btn) return;
      openInline(btn.dataset.inlineUrl, btn.dataset.inlineTitle);
    }});

    els.search.addEventListener('input', () => {{
      state.query = els.search.value;
      els.clear.style.display = state.query ? 'block' : 'none';
      renderGrid();
    }});

    els.clear.addEventListener('click', () => {{
      els.search.value = '';
      state.query = '';
      els.clear.style.display = 'none';
      renderGrid();
      els.search.focus();
    }});

    els.modalClose.addEventListener('click', closeInline);
    els.modalReload.addEventListener('click', () => {{
      const src = els.modalFrame.src;
      els.modalFrame.src = 'about:blank';
      requestAnimationFrame(() => {{ els.modalFrame.src = src; }});
    }});
    els.modal.addEventListener('click', (e) => {{
      if (e.target === els.modal) closeInline();
    }});
    window.addEventListener('keydown', (e) => {{
      if (e.key === 'Escape' && els.modal.classList.contains('open')) closeInline();
    }});

    fetch('./games.json', {{ cache: 'no-cache' }})
      .then(r => r.json())
      .then(data => {{
        state.data = data;
        els.statBuilt.textContent = `${{data.builtCount}} / ${{data.totalCatalog}} Finished & Playable`;
        els.statZips.innerHTML = `&#128230; ${{data.totalPortalZips}} Portal ZIPs`;
        try {{
          const dt = new Date(data.updatedAt);
          els.updatedAt.textContent = dt.toLocaleString(undefined, {{ dateStyle: 'medium', timeStyle: 'short' }});
        }} catch {{
          els.updatedAt.textContent = data.updatedAt;
        }}
        renderChips();
        renderGrid();
      }})
      .catch(err => {{
        els.grid.innerHTML = `<div class="empty">Could not load games.json: ${{esc(err.message)}}</div>`;
      }});
  </script>
</body>
</html>
"""


def build_arcade() -> dict[str, Any]:
    if not CATALOG_PATH.exists():
        raise FileNotFoundError(f"Catalog not found: {CATALOG_PATH}")

    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    if CATALOG_PHASE2_PATH.exists():
        catalog = catalog + json.loads(CATALOG_PHASE2_PATH.read_text(encoding="utf-8"))
    built_entries = [g for g in catalog if g.get("status") == "BUILT"]

    PUBLIC_DIR.mkdir(parents=True, exist_ok=True)
    GAMES_OUT_DIR.mkdir(parents=True, exist_ok=True)
    COVERS_OUT_DIR.mkdir(parents=True, exist_ok=True)

    staged_folders: set[str] = set()
    staged_covers: set[str] = set()
    games_out: list[dict[str, Any]] = []
    total_portal_zips = 0

    for g in built_entries:
        folder = g.get("folder")
        if not folder:
            print(f"[SKIP] #{g.get('id')} {g.get('title')}: no folder")
            continue
        game_dir = SCRATCH_DIR / folder
        src_dist = game_dir / "dist"
        if not (src_dist / "index.html").exists():
            print(f"[SKIP] #{g.get('id')} {g.get('title')}: missing {src_dist / 'index.html'}")
            continue

        _copy_dist(src_dist, GAMES_OUT_DIR / folder)
        staged_folders.add(folder)

        cover_name = f"{g['id']}.jpg"
        cover_src = _find_cover_source(game_dir)
        if not cover_src:
            raise FileNotFoundError(f"Missing cover PNG for #{g['id']} ({folder})")
        _convert_cover(cover_src, COVERS_OUT_DIR / cover_name)
        staged_covers.add(cover_name)

        zip_count, web_zip_kb = _measure_portal_zips(game_dir)
        total_portal_zips += zip_count

        games_out.append(
            {
                "id": g["id"],
                "title": g["title"],
                "bucket": g.get("bucket", ""),
                "buildWave": g.get("buildWave", ""),
                "folder": folder,
                "qaScore": g.get("qaScore", ""),
                "qaSummary": g.get("qaSummary", ""),
                "viralTwist20": g.get("viralTwist20", ""),
                "controls": g.get("controls", ""),
                "playUrl": f"./games/{folder}/index.html",
                "coverUrl": f"./covers/{cover_name}",
                "webZipKb": web_zip_kb,
            }
        )

    # Prune any stale folders/covers not in current built list
    for item in GAMES_OUT_DIR.iterdir():
        if item.is_dir() and item.name not in staged_folders:
            shutil.rmtree(item)
    for item in COVERS_OUT_DIR.iterdir():
        if item.is_file() and item.name not in staged_covers:
            item.unlink()

    payload = {
        "totalCatalog": len(catalog),
        "builtCount": len(games_out),
        "totalPortalZips": total_portal_zips,
        "updatedAt": datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z"),
        "games": games_out,
    }

    (PUBLIC_DIR / "games.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    (PUBLIC_DIR / "index.html").write_text(_build_index_html(payload), encoding="utf-8")
    _write_headers_and_vercel_json()

    # Verify every staged index.html and cover exists
    for entry in games_out:
        idx = PUBLIC_DIR / entry["playUrl"].removeprefix("./")
        cov = PUBLIC_DIR / entry["coverUrl"].removeprefix("./")
        if not idx.exists():
            raise RuntimeError(f"Verification failed: missing {idx}")
        if not cov.exists():
            raise RuntimeError(f"Verification failed: missing {cov}")

    print(
        f"[OK] Staged {payload['builtCount']}/{payload['totalCatalog']} playable games "
        f"({payload['totalPortalZips']} portal ZIPs tracked) into {PUBLIC_DIR}"
    )
    return payload


def _run_hidden(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    kwargs: dict[str, Any] = {
        "cwd": str(SITE_DIR),
        "capture_output": True,
        "text": True,
        "check": False,
    }
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    return subprocess.run(cmd, **kwargs)


def git_push(built_count: int, total_catalog: int) -> None:
    add_res = _run_hidden(["git", "add", "-A"])
    if add_res.returncode != 0:
        raise RuntimeError(f"git add failed: {add_res.stderr}")

    status_res = _run_hidden(["git", "status", "--porcelain"])
    if not status_res.stdout.strip():
        print("[GIT] No changes to commit; already up to date.")
        return

    msg = f"chore: publish Crucible Arcade ({built_count}/{total_catalog} playable games)"
    commit_res = _run_hidden(["git", "commit", "-m", msg])
    if commit_res.returncode != 0:
        raise RuntimeError(f"git commit failed: {commit_res.stderr}\n{commit_res.stdout}")

    push_res = _run_hidden(["git", "push", "origin", "HEAD"])
    if push_res.returncode != 0:
        raise RuntimeError(f"git push failed: {push_res.stderr}\n{push_res.stdout}")

    print(f"[GIT] Committed & pushed -> {msg}")


def deploy_cloudflare_pages() -> None:
    npx_bin = "npx.cmd" if os.name == "nt" else "npx"
    res = _run_hidden(
        [
            npx_bin,
            "--no-install",
            "wrangler",
            "pages",
            "deploy",
            "public",
            "--project-name",
            "crucible-arcade",
            "--branch",
            "main",
            "--commit-dirty=true",
        ]
    )
    if res.returncode != 0:
        raise RuntimeError(f"wrangler pages deploy failed:\n{res.stderr}\n{res.stdout}")
    print("[CF PAGES] Deployed live to https://arcade.cruciblesolutions.net & https://crucible-arcade.pages.dev")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build & publish Crucible Playable Arcade")
    parser.add_argument(
        "--push",
        action="store_true",
        help="Commit, push to GitHub, and deploy live to Cloudflare Pages (arcade.cruciblesolutions.net)",
    )
    args = parser.parse_args()

    payload = build_arcade()
    if args.push:
        git_push(payload["builtCount"], payload["totalCatalog"])
        deploy_cloudflare_pages()
    return 0


if __name__ == "__main__":
    sys.exit(main())
