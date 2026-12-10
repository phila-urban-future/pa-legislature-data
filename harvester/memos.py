"""Harvest co-sponsorship memos from palegis.us into NDJSON for the memos sheet.

    python3 harvester/memos.py fetch --session 2027 [--refresh-days 14] [--limit N]
    python3 harvester/memos.py parse --session 2027 [--out build/ndjson]

A co-sponsorship memo is how a Pennsylvania legislator announces a bill
before introducing it and asks colleagues to sign on. Memos are public on
palegis.us from the moment they circulate, often weeks before the bill
exists, so they are the earliest record of what is coming.

fetch
    Downloads each chamber's memo search results for the session (the full
    list of memo IDs), then every memo page not already in the cache. Memos
    circulated in the last --refresh-days days are fetched again, because
    joint sponsors get added and "Introduced as" appears once a bill is
    filed. Everything lands in build/cache/memos/<session>/ (git-ignored).
    Requests are spaced --delay seconds apart.

parse
    Reads the cache and writes build/ndjson/memos.ndjson, one record per
    memo, ready for scripts/load.py. It makes no requests.

Standard library only (Python 3.11+).
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import html
import json
import os
import re
import sys
import time
import tomllib
import urllib.request
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

BASE = "https://www.palegis.us"
# palegis refuses requests without a browser-style User-Agent. Say who we are
# after it.
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 "
      "CPUF-pa-legislature-data (+https://github.com/phila-urban-future/pa-legislature-data)")
CHAMBERS = ("house", "senate")
EASTERN = ZoneInfo("America/New_York")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def cache_dir(session: str) -> str:
    return os.path.join(ROOT, "build", "cache", "memos", session)


def get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def index_url(chamber: str, session: str) -> str:
    return (f"{BASE}/{chamber}/co-sponsorship/search-results?sessYr={session}"
            "&sessInd=0&memberID=&keywords=&filter=&dateStart=&dateEnd=")


def memo_url(chamber: str, memo_id: str) -> str:
    return f"{BASE}/{chamber}/co-sponsorship/memo?memoID={memo_id}"


# ---------------------------------------------------------------- html → lines

BLOCK = {"p", "div", "br", "li", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5",
         "h6", "section", "article", "header", "footer", "a", "dt", "dd"}
SKIP = {"script", "style", "noscript", "svg"}


class Lines(HTMLParser):
    """Visible text as trimmed lines, plus every link with the line it sits on."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = []
        self.links: list[tuple[int, str]] = []
        self._buf: list[str] = []
        self._skip = 0

    def _flush(self):
        s = re.sub(r"\s+", " ", "".join(self._buf)).strip()
        if s:
            self.lines.append(s)
        self._buf = []

    def handle_starttag(self, tag, attrs):
        if tag in SKIP:
            self._skip += 1
        if tag in BLOCK:
            self._flush()
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append((len(self.lines), href.strip()))

    def handle_endtag(self, tag):
        if tag in SKIP:
            self._skip = max(0, self._skip - 1)
        if tag in BLOCK:
            self._flush()

    def handle_data(self, data):
        if not self._skip:
            self._buf.append(data)

    def close(self):
        super().close()
        self._flush()


def lines_of(text: str) -> Lines:
    p = Lines()
    p.feed(text)
    p.close()
    return p


# ---------------------------------------------------------------------- fetch

def index_ids(page: str, chamber: str) -> list[str]:
    ids = re.findall(rf"/{chamber}/co-sponsorship/memo\?memoID=(\d+)", page, re.I)
    return list(dict.fromkeys(ids))


def fetch(args):
    d = cache_dir(args.session)
    os.makedirs(os.path.join(d, "memo"), exist_ok=True)
    meta_path = os.path.join(d, "fetched.json")
    meta = json.load(open(meta_path)) if os.path.exists(meta_path) else {}
    now = dt.datetime.now(dt.timezone.utc)
    fetched = 0
    for chamber in CHAMBERS:
        page = get(index_url(chamber, args.session))
        time.sleep(args.delay)
        with open(os.path.join(d, f"index-{chamber}.html"), "w", encoding="utf-8") as fh:
            fh.write(page)
        ids = index_ids(page, chamber)
        total = re.search(r"Showing (\d+) results", page)
        print(f"{chamber}: {len(ids)} memos listed"
              f"{' (page says ' + total.group(1) + ')' if total else ''}", file=sys.stderr)
        if total and int(total.group(1)) != len(ids):
            sys.exit(f"{chamber}: index lists {len(ids)} memo links but says "
                     f"{total.group(1)} results; the page format may have changed")
        for memo_id in ids:
            path = os.path.join(d, "memo", f"{memo_id}.html")
            m = meta.get(memo_id)
            stale = (m is None or not os.path.exists(path)
                     or (m.get("circulated_date") and
                         (now.date() - dt.date.fromisoformat(m["circulated_date"])).days
                         <= args.refresh_days
                         and now - dt.datetime.fromisoformat(m["fetched_utc"])
                         > dt.timedelta(minutes=args.min_age_minutes)))
            if not stale:
                continue
            if args.limit and fetched >= args.limit:
                continue
            body = get(memo_url(chamber, memo_id))
            time.sleep(args.delay)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(body)
            rec = parse_memo(body, memo_id, chamber, args.session)
            meta[memo_id] = {"chamber": chamber,
                             "fetched_utc": now.isoformat(timespec="seconds"),
                             "circulated_date": rec.get("circulated_date")}
            fetched += 1
    with open(meta_path, "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=1, sort_keys=True)
    print(f"fetched {fetched} memo pages; {len(meta)} in cache", file=sys.stderr)


# ---------------------------------------------------------------------- parse

CIRC = re.compile(r"^([A-Z][a-z]+ \d{1,2}, \d{4} \d{1,2}:\d{2} [AP]M) to (.+)$")
SEAT = re.compile(r"^([DRI]) (House|Senate) District (\d+)$")
BIO = re.compile(r"/(house|senate)/members/bio/(\d+)")
INTRO = re.compile(r"^Introduced as ((?:HB|SB|HR|SR) ?\d+)$")
STOP = {"Legislation", "Document", "Last Updated"}


def to_utc(stamp: str) -> str:
    local = dt.datetime.strptime(stamp, "%B %d, %Y %I:%M %p").replace(tzinfo=EASTERN)
    return local.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def bill_id(label: str) -> str:
    return label.replace(" ", "").lower()


def parse_memo(page: str, memo_id: str, chamber: str, session: str) -> dict:
    p = lines_of(page)
    L = p.lines
    # The page repeats its content (screen and print layouts). Use the first
    # copy: from the first "<date> to All ... Members" line.
    ci = next((i for i, s in enumerate(L) if CIRC.match(s)), None)
    if ci is None:
        raise ValueError(f"memo {memo_id}: no circulation line")
    when, to = CIRC.match(L[ci]).groups()
    rec: dict = {
        "memo_id": memo_id,
        "session_year": session,
        "chamber": chamber,
        "title": L[ci - 1],
        "circulated_utc": to_utc(when),
        "circulated_date": dt.datetime.strptime(when, "%B %d, %Y %I:%M %p").date().isoformat(),
        "circulated_to": to,
    }
    mi = L.index("Memo", ci)
    sponsors = []
    used_links: set = set()
    for i in range(ci + 1, mi):
        m = SEAT.match(L[i])
        if not m:
            continue
        bio = next((BIO.search(h) for at, h in p.links
                    if BIO.search(h) and at <= i and at >= i - 3 and BIO.search(h).group(2) not in used_links), None)
        if bio:
            used_links.add(bio.group(2))
        sponsors.append({
            "seq": len(sponsors),
            "role": "prime",
            "palegis_name": re.sub(r"^(Senator|Representative|Sen\.|Rep\.) ", "", L[i - 1]),
            "palegis_bio_id": bio.group(2) if bio else None,
            "party": m.group(1),
            "district": m.group(3),
        })
    if not sponsors:
        raise ValueError(f"memo {memo_id}: no sponsors found")
    end = next((j for j in range(mi + 1, len(L))
                if L[j] in STOP or L[j].startswith("Last updated on")
                or CIRC.match(L[j])), len(L))
    rec["sponsors"] = [{k: v for k, v in s.items() if v is not None} for s in sponsors]
    rec["text"] = "\n\n".join(L[mi + 1:end])
    intro = next((INTRO.match(s) for s in L[mi:] if INTRO.match(s)), None)
    if intro:
        rec["introduced_as"] = bill_id(intro.group(1))
    upd = next((L[j + 1] for j in range(mi, len(L) - 1) if L[j] == "Last Updated"), None)
    if upd and re.match(r"^[A-Z][a-z]+ \d{1,2}, \d{4} \d{1,2}:\d{2} [AP]M$", upd):
        rec["last_updated_utc"] = to_utc(upd)
    rec["url"] = memo_url(chamber, memo_id)
    return rec


def member_ids_by_bio(members_ndjson: str | None = None) -> dict[str, str]:
    """palegis bio ID -> member_id, from the importer's output or the committed members/."""
    out = {}
    if members_ndjson:
        recs = [json.loads(line) for line in open(members_ndjson, encoding="utf-8")]
    else:
        recs = [tomllib.load(open(f, "rb")) for f in glob.glob(os.path.join(ROOT, "members", "*.toml"))]
    for m in recs:
        if m.get("palegis_bio_id"):
            out[m["palegis_bio_id"]] = m["member_id"]
    return out


def _last(name: str) -> str:
    return re.sub(r"[^a-z]", "", (name or "").split()[-1].lower()) if (name or "").split() else ""


def member_index(members_ndjson: str | None = None) -> dict[str, dict]:
    """member_id -> {"lasts": surnames it goes by, "seats": {(chamber, district)}}, for checking sponsor matches."""
    if members_ndjson:
        recs = [json.loads(line) for line in open(members_ndjson, encoding="utf-8")]
    else:
        recs = [tomllib.load(open(f, "rb")) for f in glob.glob(os.path.join(ROOT, "members", "*.toml"))]
    out = {}
    for m in recs:
        lasts = {_last(m.get("full_name", ""))} | {_last(n) for n in m.get("palegis_names", [])}
        seats = {(t["chamber"], str(t["district"])) for t in m.get("terms", []) if t.get("district")}
        out[m["member_id"]] = {"lasts": lasts - {""}, "seats": seats}
    return out


def resolve_sponsor(s: dict, chamber: str, by_bio: dict, index: dict) -> str | None:
    """member_id for one sponsor row, or None. A bio ID is only trusted when the member's surname
    matches the name palegis printed; a row whose link was missing used to pick up the previous
    sponsor's link, which put the wrong person on the memo. Falls back to surname plus seat."""
    last = _last(s.get("palegis_name", ""))
    mid = by_bio.get(s.get("palegis_bio_id", ""))
    if mid and last in index.get(mid, {}).get("lasts", ()):
        return mid
    seat = (chamber, str(s.get("district", "")))
    hits = [k for k, v in index.items() if last in v["lasts"] and seat in v["seats"]]
    if len(hits) == 1:
        return hits[0]
    hits = [k for k, v in index.items() if last in v["lasts"]]
    return hits[0] if len(hits) == 1 and hits[0] not in by_bio.values() else None


def committed_records(session: str) -> dict[str, dict]:
    """The memos already in the sheet, memo_id -> record."""
    out = {}
    for f in glob.glob(os.path.join(ROOT, "memos", session, "*.toml")):
        with open(f, "rb") as fh:
            r = tomllib.load(fh)
        out[r["memo_id"]] = r
    return out


def parse(args):
    """Every memo in the sheet, refreshed from the cache where a page was fetched.

    A memo with no cached page keeps its committed record. That covers memos that
    have fallen off palegis's search (it lists at most 250 per chamber, newest
    first) and a runner whose cache is empty, so a run never drops memos.
    """
    d = cache_dir(args.session)
    meta_path = os.path.join(d, "fetched.json")
    meta = json.load(open(meta_path)) if os.path.exists(meta_path) else {}
    by_bio = member_ids_by_bio(args.members)
    index = member_index(args.members)
    recs = committed_records(args.session)
    kept = len(recs)
    unresolved = set()
    for memo_id, m in meta.items():
        path = os.path.join(d, "memo", f"{memo_id}.html")
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as fh:
            recs[memo_id] = parse_memo(fh.read(), memo_id, m["chamber"], args.session)
    for rec in recs.values():
        for s in rec["sponsors"]:
            mid = resolve_sponsor(s, rec["chamber"], by_bio, index)
            if mid:
                s["member_id"] = mid
                s["palegis_bio_id"] = next((b for b, m in by_bio.items() if m == mid), s.get("palegis_bio_id"))
            else:
                s.pop("member_id", None); s.pop("palegis_bio_id", None)
                unresolved.add((s.get("palegis_bio_id"), s["palegis_name"]))
        if rec["sponsors"][0].get("member_id"):
            rec["prime_sponsor"] = rec["sponsors"][0]["member_id"]
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "memos.ndjson"), "w", encoding="utf-8") as fh:
        for k in sorted(recs, key=int):
            fh.write(json.dumps(recs[k], ensure_ascii=False, sort_keys=True) + "\n")
    print(f"memos: {len(recs)} records ({kept} already committed, {len(meta)} in cache); "
          f"{len(unresolved)} sponsors without a member_id (not yet in members/)", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--session", required=True, help="year the session began, e.g. 2027")
    f.add_argument("--refresh-days", type=int, default=14)
    f.add_argument("--min-age-minutes", type=int, default=60,
                   help="don't re-fetch a recent memo fetched less than this long ago")
    f.add_argument("--delay", type=float, default=1.0)
    f.add_argument("--limit", type=int, default=0, help="fetch at most N memo pages")
    p = sub.add_parser("parse")
    p.add_argument("--session", required=True)
    p.add_argument("--out", default=os.path.join(ROOT, "build", "ndjson"))
    p.add_argument("--members", help="importer members.ndjson; default: committed members/")
    a = ap.parse_args()
    {"fetch": fetch, "parse": parse}[a.cmd](a)


if __name__ == "__main__":
    main()
