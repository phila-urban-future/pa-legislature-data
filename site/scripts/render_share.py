#!/usr/bin/env python3
"""Render the share cards (src/pages/share/) to PNGs.

  python3 scripts/render_share.py http://localhost:4321/pa-legislature-data  out/        # against `astro dev`
  python3 scripts/render_share.py https://phila-urban-future.github.io/pa-legislature-data out/   # against the live site

Needs playwright (`pip install playwright && playwright install chromium`). Writes one 1080x1350 PNG per card,
named cpuf-pa-memos-<card>-<date>.png. Cards load the Unbounded heading font from Google Fonts, so run online.
"""
import datetime, pathlib, sys
from playwright.sync_api import sync_playwright

CARDS = ["numbers", "issue", "housing", "region", "pace", "circulating", "gop-crossover", "dem-breaks", "senate-crossover"] + [f"delegation-{d}" for d in ("18", "14", "22", "36", "11", "45")]
base, out = sys.argv[1].rstrip("/"), pathlib.Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
stamp = datetime.date.today().isoformat()
with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1080, "height": 1350}, device_scale_factor=2)
    for name in CARDS:
        page.goto(f"{base}/share/{name}/", wait_until="networkidle")
        page.evaluate("document.fonts.ready")
        dest = out / f"cpuf-pa-{name}-{stamp}.png"
        page.locator("#card").screenshot(path=str(dest))
        print(dest)
    browser.close()
