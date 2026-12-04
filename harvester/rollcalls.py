"""Harvest floor and committee roll calls from palegis.us into the bills sheet.

    python3 harvester/rollcalls.py fetch --session 2025 [--max-minutes 300] [--limit N]
    python3 harvester/rollcalls.py parse --session 2025 [--out build/ndjson]

Every bill record already carries the tally of each vote in its action history.
This adds the member-by-member roll calls behind those tallies, in the bill's
roll_calls field.

fetch
    Floor roll calls are numbered from 1 in each chamber and session ("RCS No."):
    the chamber's roll-call page gives the latest number, and every number up to
    it is fetched. Committee roll calls are found from the chamber's committee
    roll-call index, then each committee's vote list. Pages land in
    build/cache/rollcalls/<session>/ (git-ignored, gzipped) and a cached page is never
    fetched again: a roll call doesn't change once taken. Index pages are fetched
    every run. --max-minutes stops cleanly with the cache intact, so a long
    backfill continues on the next run. Requests are spaced --delay seconds apart.

parse
    Reads the cache, matches each voter to a member_id, and writes
    build/ndjson/bills.ndjson: every committed bill of the session, with the
    harvested roll calls in place of any already stored under the same chamber,
    kind, committee and number. Roll calls on anything that isn't a bill or
    resolution in the sheet (procedural motions, for example) are counted and
    skipped. Members matched by district or name rather than palegis bio ID get
    that bio ID in build/ndjson/members.ndjson, so the next match is exact.
    It makes no requests.

Load with: python scripts/load.py build/ndjson --partitions <session>

Standard library only (Python 3.11+).
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import glob
import gzip
import html
import json
import os
import re
import sys
import time
import tomllib
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from memos import UA, lines_of  # noqa: E402  (same User-Agent and text extraction as the memo harvester)

BASE = "https://www.palegis.us"
CHAMBERS = ("house", "senate")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# palegis's vote words -> the sheet's (Philly's words, plus "Not voting")
VOTE = {"Yea": "Ayes", "Nay": "Nays", "No Vote": "Not voting", "Not Voting": "Not voting",
        "Leave": "Excused", "Excused": "Excused", "Absent": "Not voting"}


def cache_dir(session: str) -> str:
    return os.path.join(ROOT, "build", "cache", "rollcalls", session)


def get(url: str) -> str | None:
    """The page, or None if palegis says it doesn't exist."""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if attempt == 3:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == 3:
                raise
        time.sleep(10 * (attempt + 1))


def floor_url(chamber: str, session: str, n: int) -> str:
    return f"{BASE}/{chamber}/roll-calls/summary?sessYr={session}&sessInd=0&rcNum={n}"


def committee_url(chamber: str, session: str, code: int, rc: int) -> str:
    return (f"{BASE}/{chamber}/committees/roll-call-votes/vote-list/vote-summary"
            f"?committeecode={code}&rollcallid={rc}&sessYr={session}&sessInd=0")


# ---------------------------------------------------------------------- fetch

def floor_max(page: str, chamber: str) -> int:
    nums = [int(n) for n in re.findall(rf"/{chamber}/roll-calls/summary\?[^\"']*rcNum=(\d+)", page)]
    if not nums:
        raise SystemExit(f"{chamber}: no roll-call numbers on the roll-call page; the format may have changed")
    return max(nums)


def committee_codes(page: str, chamber: str) -> list[int]:
    codes = re.findall(rf"/{chamber}/committees/roll-call-votes/vote-list\?committeecode=(\d+)", page, re.I)
    return sorted({int(c) for c in codes})


def committee_rc_ids(page: str) -> list[int]:
    return sorted({int(x) for x in re.findall(r"vote-summary\?[^\"']*rollcallid=(\d+)", page, re.I)})


def fetch(args):
    d = cache_dir(args.session)
    os.makedirs(d, exist_ok=True)
    stop_at = time.monotonic() + args.max_minutes * 60
    fetched, missing = 0, 0
    todo: list[tuple[str, str]] = []   # (cache file, url)
    for chamber in CHAMBERS:
        page = get(f"{BASE}/{chamber}/roll-calls?sessYr={args.session}&sessInd=0")
        time.sleep(args.delay)
        top = floor_max(page, chamber)
        print(f"{chamber}: floor roll calls 1-{top}", file=sys.stderr)
        todo += [(f"{chamber}-floor-{n}.html.gz", floor_url(chamber, args.session, n)) for n in range(1, top + 1)]
        page = get(f"{BASE}/{chamber}/committees/roll-call-votes?sessYr={args.session}&sessInd=0")
        time.sleep(args.delay)
        codes = committee_codes(page, chamber)
        n_cmte = 0
        for code in codes:
            lst = get(f"{BASE}/{chamber}/committees/roll-call-votes/vote-list"
                      f"?committeecode={code}&sessyr={args.session}&sessind=0") or ""
            time.sleep(args.delay)
            ids = committee_rc_ids(lst)
            n_cmte += len(ids)
            todo += [(f"{chamber}-cmte{code}-{rc}.html.gz", committee_url(chamber, args.session, code, rc)) for rc in ids]
        print(f"{chamber}: {len(codes)} committees, {n_cmte} committee roll calls", file=sys.stderr)
    gone_path = os.path.join(d, "missing.json")
    gone = set(json.load(open(gone_path))) if os.path.exists(gone_path) else set()
    pending = [(f, u) for f, u in todo if f not in gone and not os.path.exists(os.path.join(d, f))]
    print(f"{len(todo)} roll calls listed, {len(pending)} not yet cached", file=sys.stderr)
    for f, u in pending:
        if (args.limit and fetched + missing >= args.limit) or time.monotonic() > stop_at:
            break
        body = get(u)
        time.sleep(args.delay)
        if body is None or "rc-member" not in body and "voteRow" not in body:
            gone.add(f)
            missing += 1
            continue
        with gzip.open(os.path.join(d, f), "wt", encoding="utf-8") as fh:
            fh.write(body)
        fetched += 1
    with open(gone_path, "w") as fh:
        json.dump(sorted(gone), fh, indent=0)
    left = len(pending) - fetched - missing
    print(f"fetched {fetched} roll calls ({missing} without a vote list); {left} left for the next run",
          file=sys.stderr)
    if args.github_output:
        with open(args.github_output, "a") as fh:
            fh.write(f"left={left}\n")


# ---------------------------------------------------------------------- parse

BIO = re.compile(r"/(house|senate)/members/bio/(\d+)")
BILL = re.compile(r"/legislation/bills/(\d{4})/([a-z]+\d+)(?:\?[^\"']*sessInd=(\d+))?", re.I)
DATE_LONG = re.compile(r"^(?:[A-Z][a-z]+ )?([A-Z][a-z]+) (\d{1,2}), (\d{4})$")
SEAT = re.compile(r"([DRI])\s*(?:House|Senate) District\s*(\d+)")
TITLE = re.compile(r"^(?:Rep\.|Sen\.|Representative|Senator)\s+")


def date_of(s: str) -> str | None:
    m = DATE_LONG.match(s.strip())
    if not m:
        return None
    for fmt in ("%B %d %Y", "%b %d %Y"):
        try:
            return dt.datetime.strptime(" ".join(m.groups()), fmt).date().isoformat()
        except ValueError:
            pass
    return None


def bill_of(page: str, session: str) -> str | None:
    """The bill or resolution the vote is on, as a bill_id, or None."""
    for year, bid, ind in BILL.findall(page):
        if year == session:
            bid = bid.lower()
            return bid if not ind or ind == "0" else f"{bid}-ss{ind}"
    return None


def after(L: list[str], label: str, start: int = 0) -> str | None:
    try:
        i = L.index(label, start)
    except ValueError:
        return None
    return L[i + 1] if i + 1 < len(L) else None


def parse_floor(page: str, chamber: str, session: str, n: int) -> dict:
    L = lines_of(page).lines
    k = next((i for i, s in enumerate(L) if s.startswith("Details for RCS No.")), 0)
    rc = {"chamber": chamber, "kind": "floor", "rc_number": n, "url": floor_url(chamber, session, n)}
    when = after(L, "Vote Date", k)
    if when and date_of(when):
        rc["date"] = date_of(when)
    motion = after(L, "Action", k)
    if motion:
        rc["motion"] = motion
    voters = []
    seen = set()
    for block in re.split(r'<div class="rc-member d-flex', page)[1:]:
        bio = BIO.search(block)
        vote = re.search(r'class="badge[^"]*"\s+title="([^"]+)"', block)
        name = re.search(r"<a href=['\"][^'\"]*/members/bio/[^>]*>([^<]+)</a>", block)
        if not (bio and name) or bio.group(2) in seen:
            continue
        seen.add(bio.group(2))
        seat = SEAT.search(re.sub(r"<[^>]+>|&nbsp;", " ", block))
        voters.append({"bio_id": bio.group(2), "name": TITLE.sub("", html.unescape(name.group(1)).strip()),
                       "party": seat and seat.group(1), "district": seat and seat.group(2),
                       "vote": vote and vote.group(1)})
    return {"rc": rc, "bill": bill_of(page, session), "voters": voters}


def parse_committee(page: str, chamber: str, session: str, code: int, n: int) -> dict:
    p = lines_of(page)
    L = p.lines
    rc = {"chamber": chamber, "kind": "committee", "committee_code": code, "rc_number": n,
          "url": committee_url(chamber, session, code, n)}
    k = L.index("Vote Details") if "Vote Details" in L else 0
    when = after(L, "Date", k)
    if when and date_of(when):
        rc["date"] = date_of(when)
    motion = after(L, "Type of Motion", k)
    result = next((s[len("Motion: "):] for s in L[k:] if s.startswith("Motion: ")), None)
    if motion:
        rc["motion"] = motion + (f" ({result.lower()})" if result else "")
    bio_at = {}
    for at, h in p.links:
        m = BIO.search(h)
        if m:
            bio_at.setdefault(at, m.group(2))
    voters, party, seen = [], None, set()
    start = L.index("Member Votes", k) if "Member Votes" in L[k:] else k
    for i in range(start, len(L)):
        hm = re.match(r"^([DRI]) (?:Majority|Minority) Members$", L[i])
        if hm:
            party = hm.group(1)
            continue
        if i in bio_at and TITLE.match(L[i]) and bio_at[i] not in seen:
            vote = next((L[j] for j in range(i + 1, min(i + 4, len(L))) if L[j] in VOTE), None)
            seen.add(bio_at[i])
            voters.append({"bio_id": bio_at[i], "name": TITLE.sub("", L[i]), "party": party,
                           "district": None, "vote": vote})
    return {"rc": rc, "bill": bill_of(page, session), "voters": voters}


def surname(name: str) -> str:
    parts = [x for x in re.sub(r",", "", name).split() if x.rstrip(".") not in {"Jr", "Sr", "II", "III", "IV"}]
    return re.sub(r"[^a-z]", "", parts[-1].lower()) if parts else ""


class Members:
    """Matches a voter to a committed member: by palegis bio ID; then by chamber, session and district with
    the surname agreeing; then by chamber, session and surname (and party) if that is unique."""

    def __init__(self, session: str):
        self.recs = {}
        for f in glob.glob(os.path.join(ROOT, "members", "*.toml")):
            with open(f, "rb") as fh:
                r = tomllib.load(fh)
            self.recs[r["member_id"]] = r
        self.by_bio = {r["palegis_bio_id"]: mid for mid, r in self.recs.items() if r.get("palegis_bio_id")}
        self.session = session
        self.learned: dict[str, str] = {}   # member_id -> bio ID learned this run

    def _names(self, r) -> set[str]:
        return {surname(n) for n in [r["full_name"], *r.get("palegis_names", [])]} | {r["member_id"].split("_")[0]}

    def resolve(self, chamber: str, v: dict) -> str | None:
        if v["bio_id"] in self.by_bio:
            return self.by_bio[v["bio_id"]]
        last = surname(v["name"])
        cands = []
        for mid, r in self.recs.items():
            terms = [t for t in r.get("terms", []) if t["chamber"] == chamber and t["session_year"] == self.session]
            if not terms or last not in self._names(r):
                continue
            if v["district"] and not any(t.get("district") == v["district"] for t in terms):
                continue
            if v["party"] and not any(t.get("party") in (None, v["party"]) for t in terms):
                continue
            if r.get("palegis_bio_id") and r["palegis_bio_id"] != v["bio_id"]:
                continue
            cands.append(mid)
        if len(cands) != 1:
            return None
        mid = cands[0]
        self.by_bio[v["bio_id"]] = mid
        self.learned[mid] = v["bio_id"]
        return mid


def bill_records(session: str) -> dict[str, dict]:
    out = {}
    for f in glob.glob(os.path.join(ROOT, "bills", session, "*.toml")):
        with open(f, "rb") as fh:
            r = tomllib.load(fh)
        out[r["bill_id"]] = r
    return out


def rc_key(rc: dict) -> tuple:
    return (rc["chamber"], rc["kind"], rc.get("committee_code"), rc.get("rc_number"))


def parse(args):
    d = cache_dir(args.session)
    members = Members(args.session)
    bills = bill_records(args.session)
    harvested = collections.defaultdict(list)
    stats = collections.Counter()
    unresolved = collections.Counter()
    for f in sorted(glob.glob(os.path.join(d, "*.html.gz"))):
        base = os.path.basename(f)[:-len(".html.gz")]
        with gzip.open(f, "rt", encoding="utf-8") as fh:
            page = fh.read()
        fm = re.match(r"^(house|senate)-floor-(\d+)$", base)
        cm = re.match(r"^(house|senate)-cmte(\d+)-(\d+)$", base)
        if fm:
            chamber = fm.group(1)
            got = parse_floor(page, chamber, args.session, int(fm.group(2)))
        elif cm:
            chamber = cm.group(1)
            got = parse_committee(page, chamber, args.session, int(cm.group(2)), int(cm.group(3)))
        else:
            continue
        kind = got["rc"]["kind"]
        if not got["bill"] or got["bill"] not in bills:
            stats[f"{kind}: not on a bill in the sheet"] += 1
            continue
        votes, blank = {}, []
        yea = nay = 0
        for v in got["voters"]:
            if v["vote"] not in VOTE:
                blank.append(v["name"])
                continue
            mid = members.resolve(chamber, v)
            if not mid:
                unresolved[(chamber, v["bio_id"], v["name"], v["district"])] += 1
                blank.append(v["name"])
                continue
            votes[mid] = VOTE[v["vote"]]
            yea += v["vote"] == "Yea"
            nay += v["vote"] == "Nay"
        if not votes:
            stats[f"{kind}: no member votes on the page"] += 1
            continue
        rc = {**got["rc"], "tally": f"{yea}-{nay}", "votes": dict(sorted(votes.items()))}
        if blank:
            rc["note"] = f"No vote recorded for: {', '.join(blank)}."
        harvested[got["bill"]].append(rc)
        stats[f"{kind}: on a bill"] += 1
    changed = 0
    for bid, rcs in harvested.items():
        b = bills[bid]
        new = {rc_key(rc): rc for rc in rcs}
        kept = [rc for rc in b.get("roll_calls", []) if rc_key(rc) not in new]
        b["roll_calls"] = sorted(kept + list(new.values()),
                                 key=lambda r: (r.get("date", "9999"), r["kind"] != "committee",
                                                r["chamber"], r.get("committee_code") or 0, r.get("rc_number") or 0))
        changed += 1
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "bills.ndjson"), "w", encoding="utf-8") as fh:
        for bid in sorted(bills):
            fh.write(json.dumps(bills[bid], ensure_ascii=False, sort_keys=True) + "\n")
    if members.learned:
        with open(os.path.join(args.out, "members.ndjson"), "w", encoding="utf-8") as fh:
            for mid, bio in sorted(members.learned.items()):
                fh.write(json.dumps({**members.recs[mid], "palegis_bio_id": bio}, ensure_ascii=False,
                                    sort_keys=True) + "\n")
    for k, v in sorted(stats.items()):
        print(f"{k}: {v}", file=sys.stderr)
    print(f"roll calls attached to {changed} bills; {len(members.learned)} members newly matched to a bio ID; "
          f"{len(unresolved)} voters unmatched", file=sys.stderr)
    for (ch, bio, name, dist), n in unresolved.most_common(25):
        print(f"  unmatched: {ch} {name} (bio {bio}, district {dist}) on {n} roll calls", file=sys.stderr)
    if unresolved and args.strict:
        sys.exit("unmatched voters; add them to members/ first")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--session", required=True, help="year the session began, e.g. 2025")
    f.add_argument("--delay", type=float, default=1.0)
    f.add_argument("--limit", type=int, default=0, help="fetch at most N roll-call pages")
    f.add_argument("--max-minutes", type=float, default=300, help="stop fetching after this long")
    f.add_argument("--github-output", default=os.environ.get("GITHUB_OUTPUT"))
    p = sub.add_parser("parse")
    p.add_argument("--session", required=True)
    p.add_argument("--out", default=os.path.join(ROOT, "build", "ndjson"))
    p.add_argument("--strict", action="store_true", help="fail if any voter can't be matched to a member")
    a = ap.parse_args()
    {"fetch": fetch, "parse": parse}[a.cmd](a)


if __name__ == "__main__":
    main()
