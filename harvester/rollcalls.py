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
    roll-call index, then each committee's vote list. palegis shows at most 100
    roll calls on a vote list, so a committee at that cap is listed again one
    meeting day at a time, the days taken from the bills' action histories.
    Pages land in
    build/cache/rollcalls/<session>/ (git-ignored, gzipped) and a cached page is never
    fetched again: a roll call doesn't change once taken. Index pages are fetched
    every run. --max-minutes stops cleanly with the cache intact, so a long
    backfill continues on the next run, and so does palegis failing to answer: the
    run keeps what it fetched. A roll call palegis serves without votes is tried
    again a week later, up to three times. A session with no votes yet lists
    nothing. Requests are spaced --delay seconds apart.

    Special sessions (sessInd 1 and up) aren't harvested.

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


class Blocked(Exception):
    """palegis answered with something that isn't its page: an outage or a bot challenge."""


def get(url: str) -> str | None:
    """The page, or None if palegis says it doesn't exist. Raises Blocked if palegis keeps failing."""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read().decode("utf-8", "replace")
            if "palegis" not in body.lower() and "general assembly" not in body.lower():
                raise Blocked(f"{url}: the response isn't a palegis page")
            return body
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            err = e
        except (urllib.error.URLError, TimeoutError, ConnectionError, Blocked) as e:
            err = e
        if attempt < 3:
            time.sleep(15 * (attempt + 1))
    raise Blocked(f"{url}: {err}")


def floor_url(chamber: str, session: str, n: int) -> str:
    return f"{BASE}/{chamber}/roll-calls/summary?sessYr={session}&sessInd=0&rcNum={n}"


def committee_url(chamber: str, session: str, code: int, rc: int) -> str:
    return (f"{BASE}/{chamber}/committees/roll-call-votes/vote-list/vote-summary"
            f"?committeecode={code}&rollcallid={rc}&sessYr={session}&sessInd=0")


def vote_list_url(chamber: str, session: str, code: int, date: str | None = None) -> str:
    day = f"rollcalldate={date}&" if date else ""
    return f"{BASE}/{chamber}/committees/roll-call-votes/vote-list?{day}committeecode={code}&sessyr={session}&sessind=0"


# ---------------------------------------------------------------------- fetch

# palegis lists at most this many roll calls on a committee's vote list, newest first, and ignores every
# paging parameter tried (2026-12-04). A committee at the cap is listed again one meeting day at a time.
LIST_CAP = 100
MISSING_RETRY_DAYS = 7     # a page palegis served without votes is tried again after this many days
MISSING_TRIES = 3          # ... and given up on after this many tries


def floor_max(page: str, chamber: str) -> int:
    """The highest floor roll-call number on the chamber's roll-call page; 0 if the session has no votes yet."""
    nums = [int(n) for n in re.findall(rf"/{chamber}/roll-calls/summary\?[^\"']*rcNum=(\d+)", page)]
    if not nums and "Roll Call" not in page:
        raise SystemExit(f"{chamber}: the roll-call page has no roll calls and doesn't look like one; "
                         "the format may have changed")
    return max(nums, default=0)


def committee_codes(page: str, chamber: str) -> list[int]:
    codes = re.findall(rf"/{chamber}/committees/roll-call-votes/vote-list\?committeecode=(\d+)", page, re.I)
    return sorted({int(c) for c in codes})


def committee_rc_ids(page: str) -> list[int]:
    return sorted({int(x) for x in re.findall(r"vote-summary\?[^\"']*rollcallid=(\d+)", page, re.I)})


def committee_name(page: str) -> str:
    m = re.search(r'"COMMITTEENAME":"([^"]*)"', page)
    return html.unescape(m.group(1)) if m else ""


def norm(name: str) -> str:
    return re.sub(r"[^a-z]", "", name.lower().replace("&", "and"))


def meeting_dates(session: str, chamber: str, name: str) -> list[str]:
    """Days a committee may have voted, from the committed bills' action histories: every action of this
    chamber that names the committee, except referrals, which happen on the floor. If no action names it
    (palegis spells committees differently in places), every day any committee of the chamber acted."""
    mine, any_cmte = set(), set()
    for f in glob.glob(os.path.join(ROOT, "bills", session, "*.toml")):
        with open(f, "rb") as fh:
            r = tomllib.load(fh)
        for a in r.get("actions", []):
            if a.get("chamber") != chamber or not a.get("body") or not a.get("date"):
                continue
            if re.match(r"^(Re-?)?referred", a.get("action", ""), re.I):
                continue
            any_cmte.add(a["date"])
            if norm(a["body"]) == norm(name):
                mine.add(a["date"])
    return sorted(mine or any_cmte)


def fetch(args):
    d = cache_dir(args.session)
    os.makedirs(os.path.join(d, "lists"), exist_ok=True)
    stop_at = time.monotonic() + args.max_minutes * 60
    today = dt.date.today().isoformat()

    def wait():
        time.sleep(args.delay)

    todo: list[tuple[str, str]] = []   # (cache file, url)
    for chamber in CHAMBERS:
        page = get(f"{BASE}/{chamber}/roll-calls?sessYr={args.session}&sessInd=0")
        wait()
        top = floor_max(page or "", chamber)
        print(f"{chamber}: floor roll calls 1-{top}", file=sys.stderr)
        todo += [(f"{chamber}-floor-{n}.html.gz", floor_url(chamber, args.session, n)) for n in range(1, top + 1)]
        page = get(f"{BASE}/{chamber}/committees/roll-call-votes?sessYr={args.session}&sessInd=0") or ""
        wait()
        ids: dict[tuple[int, int], None] = {}
        capped = []
        for code in committee_codes(page, chamber):
            lst = get(vote_list_url(chamber, args.session, code)) or ""
            wait()
            got = committee_rc_ids(lst)
            ids.update(((code, rc), None) for rc in got)
            if len(got) >= LIST_CAP:
                capped.append((code, committee_name(lst)))
        for code, name in capped:
            days = meeting_dates(args.session, chamber, name)
            before = len(ids)
            for day in days:
                # A past day's list can't change, so it's cached; today's and yesterday's are fetched again.
                path = os.path.join(d, "lists", f"{chamber}-cmte{code}-{day}.html.gz")
                recent = day >= (dt.date.today() - dt.timedelta(days=1)).isoformat()
                if os.path.exists(path) and not recent:
                    with gzip.open(path, "rt", encoding="utf-8") as fh:
                        lst = fh.read()
                else:
                    lst = get(vote_list_url(chamber, args.session, code, day)) or ""
                    wait()
                    with gzip.open(path, "wt", encoding="utf-8") as fh:
                        fh.write(lst)
                ids.update(((code, rc), None) for rc in committee_rc_ids(lst))
            print(f"{chamber}: committee {code} ({name}) is at the {LIST_CAP}-row list cap; "
                  f"{len(days)} meeting days added {len(ids) - before} roll calls", file=sys.stderr)
        print(f"{chamber}: {len(ids)} committee roll calls", file=sys.stderr)
        todo += [(f"{chamber}-cmte{code}-{rc}.html.gz", committee_url(chamber, args.session, code, rc))
                 for code, rc in ids]

    gone_path = os.path.join(d, "missing.json")
    gone = json.load(open(gone_path)) if os.path.exists(gone_path) else {}
    if isinstance(gone, list):   # the first format: a plain list, tried once
        gone = {f: {"tries": 1, "last": today} for f in gone}

    def due(f):
        g = gone.get(f)
        return not g or (g["tries"] < MISSING_TRIES and
                         (dt.date.fromisoformat(today) - dt.date.fromisoformat(g["last"])).days >= MISSING_RETRY_DAYS)

    pending = [(f, u) for f, u in todo if not os.path.exists(os.path.join(d, f)) and due(f)]
    print(f"{len(todo)} roll calls listed, {len(pending)} to fetch", file=sys.stderr)
    fetched = missing = 0
    stopped = ""
    for f, u in pending:
        if args.limit and fetched + missing >= args.limit:
            break
        if time.monotonic() > stop_at:
            stopped = "time"
            break
        try:
            body = get(u)
        except Blocked as e:
            # Keep what this run has; the workflow loads it and saves the cache, and doesn't start another run.
            print(f"::warning::palegis stopped answering: {e}", file=sys.stderr)
            stopped = "blocked"
            break
        wait()
        if body is None or ("rc-member" not in body and "voteRow" not in body):
            g = gone.setdefault(f, {"tries": 0, "last": today})
            g["tries"] += 1
            g["last"] = today
            missing += 1
            continue
        gone.pop(f, None)
        with gzip.open(os.path.join(d, f), "wt", encoding="utf-8") as fh:
            fh.write(body)
        fetched += 1
    with open(gone_path, "w") as fh:
        json.dump(gone, fh, indent=0, sort_keys=True)
    left = sum(1 for f, _ in pending if not os.path.exists(os.path.join(d, f)) and f not in gone)
    print(f"fetched {fetched} roll calls ({missing} served without votes, to retry later); "
          f"{left} left for the next run", file=sys.stderr)
    if args.github_output:
        with open(args.github_output, "a") as fh:
            fh.write(f"left={left}\nfetched={fetched}\nstopped={stopped}\n")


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
    # "Action" is blank on a vote on an amendment: the amendment number sits under the bill instead.
    labels = {"Short Title", "Prime Sponsor", "Vote Summary", "Bill"}
    action = after(L, "Action", k)
    action = None if action in labels else action
    end = L.index("Action", k) if "Action" in L[k:] else k
    amendment = next((s for s in L[k:end] if re.match(r"^A\d{3,6}$", s)), None)
    if action and amendment:
        rc["motion"] = f"{action} ({amendment})"
    elif action or amendment:
        rc["motion"] = action or f"Amendment {amendment}"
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

    def _serves(self, mid: str, chamber: str) -> bool:
        return any(t["chamber"] == chamber and t["session_year"] == self.session
                   for t in self.recs[mid].get("terms", []))

    def resolve(self, chamber: str, v: dict) -> str | None:
        # A bio ID names a person, but a sitting member's pre-2023 terms can be a separate record (see
        # docs/ORGANIZATION.md), so the bio ID counts only if that record served in this chamber and session.
        mid = self.by_bio.get(v["bio_id"])
        if mid and self._serves(mid, chamber):
            return mid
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
        # Record the bio ID only if no other record has it: two records with one bio ID is a merge to make by hand.
        if v["bio_id"] not in self.by_bio and not self.recs[mid].get("palegis_bio_id"):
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
    odd_words = collections.Counter()
    cmte_ids = collections.defaultdict(set)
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
            cmte_ids[chamber].add(int(cm.group(3)))
            got = parse_committee(page, chamber, args.session, int(cm.group(2)), int(cm.group(3)))
        else:
            continue
        kind = got["rc"]["kind"]
        if not got["bill"] or got["bill"] not in bills:
            stats[f"{kind}: not on a bill in the sheet"] += 1
            continue
        votes, blank = {}, []
        # The tally is palegis's count of the page, whether or not every voter is matched to a member.
        yea = sum(v["vote"] == "Yea" for v in got["voters"])
        nay = sum(v["vote"] == "Nay" for v in got["voters"])
        for v in got["voters"]:
            if v["vote"] not in VOTE:
                if v["vote"]:
                    odd_words[v["vote"]] += 1
                blank.append(v["name"])
                continue
            mid = members.resolve(chamber, v)
            if not mid:
                unresolved[(chamber, v["bio_id"], v["name"], v["district"])] += 1
                blank.append(v["name"])
                continue
            votes[mid] = VOTE[v["vote"]]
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
    # Committee roll-call ids run in one sequence per chamber and session, so ids missing from the middle of
    # the range are roll calls no vote list showed us: a coverage check on the meeting-day lists.
    for chamber, got in sorted(cmte_ids.items()):
        gaps = (max(got) - min(got) + 1) - len(got)
        print(f"{chamber}: committee roll-call ids {min(got)}-{max(got)}: {len(got)} harvested, "
              f"{gaps} ids in that range not found", file=sys.stderr)
    for word, n in odd_words.most_common():
        print(f"::warning::unknown vote word {word!r} on {n} votes: add it to VOTE", file=sys.stderr)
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
