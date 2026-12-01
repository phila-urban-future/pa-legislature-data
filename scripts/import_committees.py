"""Build the committees sheet's NDJSON from palegis's committee list pages.

    python scripts/import_committees.py --sessions 2023 2025
    python scripts/load.py build/ndjson --message "committees import 2026-11-14"

For each session year and chamber this reads one page,
https://www.palegis.us/<chamber>/committees/committee-list?sessyr=<year>,
which links every committee as /<chamber>/committees/<code>/<slug>. A
committee keeps its code across sessions, so the pages are merged into one
record per (chamber, code) with one sessions[] entry per year it appears in.

A new session (every odd year) is one more year on the command line. List
every year the sheet should hold, not only the new one: load.py deletes
records the NDJSON no longer has, and a committee's sessions[] is rebuilt
from the years given.

Pages are cached under build/cache/committees, so a re-run does not hit
palegis again; pass --refresh to fetch fresh copies. If palegis changes the
page layout, the script stops with an error instead of writing a short or
empty sheet.

Standard library only, Python 3.11+.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

BASE = "https://www.palegis.us"
CHAMBERS = ("house", "senate")
# palegis serves a 404 page to clients without a browser-style User-Agent.
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; pa-legislature-data committees import)"}
PAUSE = 2  # seconds between fetches, to go easy on palegis


def link_pattern(chamber: str) -> re.Pattern:
    # One committee link per committee carries class "committee h4" (a second
    # copy with class "committee h6" is the mobile menu, so it is skipped).
    # Captures: the href, the code inside it, and the link text (the name).
    return re.compile(
        r"""<a[^>]*href=['"](/%s/committees/(\d+)/[^'"]*)['"][^>]*class=['"]committee h4['"][^>]*>([^<]+)</a>"""
        % chamber)


def fetch(url: str, cache: Path, refresh: bool) -> str:
    if cache.exists() and not refresh:
        return cache.read_text(encoding="utf-8")
    time.sleep(PAUSE)
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=120) as r:
        body = r.read().decode("utf-8")
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(body, encoding="utf-8")
    return body


def read_list(chamber: str, year: int, cache_dir: Path, refresh: bool) -> list[dict]:
    url = f"{BASE}/{chamber}/committees/committee-list?sessyr={year}"
    page = fetch(url, cache_dir / f"{chamber}-{year}.html", refresh)
    # palegis falls back to another session for a year it doesn't have, so
    # confirm the page is the session that was asked for.
    if f"{year}-{year + 1} Session" not in page:
        sys.exit(f"{url}: page does not say {year}-{year + 1} Session")
    rows, seen = [], set()
    for href, code, name in link_pattern(chamber).findall(page):
        if code in seen:
            continue
        seen.add(code)
        rows.append({"code": int(code),
                     "name": " ".join(html.unescape(name).split()),
                     "url": BASE + html.unescape(href)})
    if not rows:
        sys.exit(f"{url}: found no committee links; has the page layout changed?")
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--sessions", nargs="+", type=int, required=True,
                    help="session years to include (the year each session began), e.g. 2023 2025")
    ap.add_argument("--out", default="build/ndjson", help="folder for committees.ndjson")
    ap.add_argument("--cache", default="build/cache/committees", help="folder for fetched pages")
    ap.add_argument("--refresh", action="store_true", help="fetch pages again instead of using the cache")
    args = ap.parse_args()

    for year in args.sessions:
        if year % 2 == 0:
            sys.exit(f"{year}: PA sessions begin in odd years")

    records: dict[tuple[str, int], dict] = {}
    for year in sorted(set(args.sessions)):
        for chamber in CHAMBERS:
            rows = read_list(chamber, year, Path(args.cache), args.refresh)
            print(f"{chamber:6s} {year}: {len(rows):3d} committees", file=sys.stderr)
            for row in rows:
                rec = records.setdefault((chamber, row["code"]),
                                         {"chamber": chamber, "code": row["code"], "sessions": []})
                rec["sessions"].append({"name": row["name"], "session_year": str(year), "url": row["url"]})

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "committees.ndjson", "w", encoding="utf-8", newline="\n") as fh:
        for key in sorted(records):
            fh.write(json.dumps(records[key], ensure_ascii=False) + "\n")
    print(f"committees: {len(records)} records -> {out / 'committees.ndjson'}", file=sys.stderr)


if __name__ == "__main__":
    main()
