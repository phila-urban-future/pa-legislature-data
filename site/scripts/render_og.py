#!/usr/bin/env python3
"""Render the link-preview images (public/og/*.png, 1200x630) shown when a page is shared.

    python3 scripts/render_og.py

Needs playwright (`pip install playwright && playwright install chromium`) and a network connection for the
Unbounded heading font. Layout.astro picks the image by section; edit CARDS here and re-run to change one.
"""
import pathlib, base64
from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent.parent
CARDS = {
    "default": ("Pennsylvania General Assembly record", "Bills, votes, co-sponsorship memos and lawmakers, searchable. From the Center for Philadelphia's Urban Future."),
    "memos": ("Co-sponsorship memos", "The earliest public sign of a bill. Search every memo by topic, lawmaker and chamber."),
    "bills": ("Bills and issues", "Every Pennsylvania bill by subject: sponsors, status and the votes behind it."),
    "votes": ("How lawmakers voted", "Search roll calls by topic, bill title or lawmaker, with a seat chart for every vote."),
    "legislators": ("Pennsylvania legislators", "Members, districts and leadership, with the bills and votes behind each name."),
    "data": ("Open data", "Pennsylvania General Assembly records, free to download and reuse."),
}
logo = "data:image/svg+xml;base64," + base64.b64encode((HERE / "public/cpuf-logo-horizontal-white.svg").read_bytes()).decode()
PAGE = """<!doctype html><meta charset=utf-8>
<link rel=stylesheet href="https://fonts.googleapis.com/css2?family=Unbounded:wght@600&display=swap">
<style>*{{box-sizing:border-box}}body{{margin:0}}
.c{{width:1200px;height:630px;background:#6a1a49;color:#fff;font-family:system-ui,-apple-system,"Segoe UI",sans-serif;padding:60px 72px;display:flex;flex-direction:column;justify-content:space-between}}
.c img{{height:92px;width:auto;align-self:flex-start}}
h1{{font-family:Unbounded,system-ui,sans-serif;font-weight:600;font-size:{size}px;line-height:1.12;margin:0 0 22px;letter-spacing:0}}
p{{font-size:33px;line-height:1.35;margin:0;max-width:980px;opacity:.92}}
.bar{{height:10px;background:linear-gradient(90deg,#9fd3a8,#f6e27f,#f0a05a,#c9622e);width:220px;margin-top:30px;border-radius:5px}}</style>
<div class=c><img src="{logo}"><div><h1>{title}</h1><p>{sub}</p><div class=bar></div></div></div>"""

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1200, "height": 630})
    for name, (title, sub) in CARDS.items():
        pg.set_content(PAGE.format(logo=logo, title=title, sub=sub, size=64 if len(title) < 28 else 54), wait_until="networkidle")
        pg.evaluate("document.fonts.ready")
        dest = HERE / f"public/og/{name}.png"
        pg.screenshot(path=str(dest)); print(dest)
    b.close()
