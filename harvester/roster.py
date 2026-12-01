"""Fetch a session's seated House and Senate members from palegis.us.

    python3 harvester/roster.py --session 2027

Reads /{house,senate}/members?sessYr=<session>, which lists every seated
member with palegis's stable bio ID, party and district, and writes
build/rosters/<session>.ndjson, one line per seat:

    {"chamber", "district", "full_name", "party", "palegis_bio_id", "session_year"}

scripts/import_palegis.py takes it as --seated, so every seated member gets
a term for the session, including new members who have not sponsored or
voted on anything yet. Pages are cached in build/cache/rosters/.

Standard library only (Python 3.11+).
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import os
import re
import sys
import time
import urllib.request

BASE = "https://www.palegis.us"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 "
      "CPUF-pa-legislature-data (+https://github.com/phila-urban-future/pa-legislature-data)")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEATS = {"house": 203, "senate": 50}
PARTY = {"Democrat": "D", "Republican": "R", "Independent": "I"}

CARD = re.compile(
    r'href="\s*/(house|senate)/members/bio/(\d+)/[^"]*"[^>]*class="thumb-info-wrapper".*?'
    r'thumb-info-inner">([^<]+)</span>\s*<span class="thumb-info-type[^"]*">\s*'
    r'(\w+)\s*<br>\s*District (\d+)', re.S)


def get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def parse(page: str, chamber: str, session: str) -> list[dict]:
    rows, seen = [], set()
    for ch, bio, name, party, district in CARD.findall(page):
        if ch != chamber or bio in seen:
            continue
        seen.add(bio)
        if party not in PARTY:
            sys.exit(f"{chamber}: unknown party {party!r} for {name}")
        rows.append({"chamber": chamber, "district": district,
                     "full_name": html.unescape(name).strip(), "party": PARTY[party],
                     "palegis_bio_id": bio, "session_year": session})
    return rows


def overrides(session: str) -> dict[tuple[str, str], tuple[str, str]]:
    """(chamber, district) -> (bio id to drop, reason), from harvester/roster_overrides.csv."""
    path = os.path.join(ROOT, "harvester", "roster_overrides.csv")
    with open(path, newline="", encoding="utf-8") as fh:
        return {(r["chamber"], r["district"]): (r["drop_palegis_bio_id"], r["reason"])
                for r in csv.DictReader(fh) if r["session_year"] == session}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--session", required=True, help="year the session began, e.g. 2027")
    ap.add_argument("--delay", type=float, default=1.0)
    a = ap.parse_args()
    cache = os.path.join(ROOT, "build", "cache", "rosters")
    os.makedirs(cache, exist_ok=True)
    out = []
    for chamber, seats in SEATS.items():
        page = get(f"{BASE}/{chamber}/members?sessYr={a.session}&sessInd=0")
        time.sleep(a.delay)
        if f"{a.session}-{int(a.session) + 1} Session" not in page:
            sys.exit(f"{chamber}: palegis did not serve the {a.session} session's roster")
        with open(os.path.join(cache, f"{chamber}-{a.session}.html"), "w", encoding="utf-8") as fh:
            fh.write(page)
        rows = parse(page, chamber, a.session)
        drop = overrides(a.session)
        for (ch, d), (bio, why) in drop.items():
            if ch == chamber and not any(r["palegis_bio_id"] == bio and r["district"] == d for r in rows):
                sys.exit(f"override for {ch} {d} no longer applies: bio {bio} is not listed there; remove it")
        rows = [r for r in rows if drop.get((chamber, r["district"]), (None,))[0] != r["palegis_bio_id"]]
        districts = [r["district"] for r in rows]
        dupes = sorted({d for d in districts if districts.count(d) > 1}, key=int)
        if dupes:
            sys.exit(f"{chamber}: two members listed for district(s) {dupes}")
        vacant = sorted(set(map(str, range(1, seats + 1))) - set(districts), key=int)
        print(f"{chamber}: {len(rows)} seated of {seats}"
              f"{'; vacant: ' + ', '.join(vacant) if vacant else ''}", file=sys.stderr)
        out += rows
    path = os.path.join(ROOT, "build", "rosters", f"{a.session}.ndjson")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        for r in sorted(out, key=lambda r: (r["chamber"], int(r["district"]))):
            fh.write(json.dumps(r, sort_keys=True) + "\n")
    print(f"wrote {path}", file=sys.stderr)


if __name__ == "__main__":
    main()
