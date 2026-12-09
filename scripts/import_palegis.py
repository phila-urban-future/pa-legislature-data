"""Build CPUF's PA legislative records from palegis.us and earlier collections.

    python scripts/import_palegis.py \
        --history PA-Bill-History-2023-RegularSession.xml PA-Bill-History-2025-RegularSession.xml \
        --roster <tfp-data checkout>/datasets/pennsylvania/legislators-2025-2026/records \
        --rollcalls <pa-housing-votes checkout>/pipeline/data/rollcalls \
        --tfp-votes <tfp-data checkout>/datasets/pennsylvania/transportation-votes-2025-26 \
        --boundaries <tfp-data checkout>/datasets/pennsylvania/boundaries
    python scripts/load.py build/ndjson --message "palegis import 2026-11-12"

Add --all to take every bill in the history files instead of the bill list, and --no-districts to leave the
district sheet as committed (then --boundaries is not needed).

Writes build/ndjson/{bills,members,districts}.ndjson for scripts/load.py,
which loads them into the gitsheets sheets declared in .gitsheets/, and
writes district shapes straight to district_shapes/.

Which bills: every row of scripts/bill_list.csv (session_year, bill_id).
Add a row to import another bill. The full-session harvest will replace the
list. Records hold palegis data only, with no CPUF tags or commentary.

Inputs:
  --history     per-session Bill History exports from https://www.palegis.us/data, unzipped
  --roster      the 2025-26 legislator snapshot in Transit Forward Philly's tfp-data
  --seated      session rosters from harvester/roster.py (build/rosters/<session>.ndjson):
                every seated member gets a term for that session, with palegis's bio ID,
                including new members with no sponsorships or votes yet
  --rollcalls   member-by-member roll calls parsed by PA Housing Votes
  --tfp-votes   Transit Forward Philly's transportation roll calls
  --boundaries  House and Senate district GeoJSON built by PA Housing Votes
                (2026-11-12 build or later; see district_records)

Python 3.11+, standard library only. The roster, roll-call and boundary
inputs are stopgaps until the harvester collects them from palegis itself;
see docs/ORGANIZATION.md.
"""
import argparse
import ast
import csv
import json
import re
import tomllib
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

CHAMBER = {"H": "house", "S": "senate"}
# Actions can also be the Governor's ("Approved by the Governor", "Act No.").
ACTION_CHAMBER = {**CHAMBER, "E": "governor"}
VOTE = {"Yea": "Ayes", "Y": "Ayes", "Nay": "Nays", "N": "Nays", "NV": "Not voting",
        "LVE": "Excused", "E": "Excused"}

ROMAN = {"II", "III", "IV", "VI", "VII", "VIII", "IX"}


def tidy_name(printed):
    """A name as palegis printed it, in normal capitals. Palegis prints surnames in capitals ("SMITH") and
    mixed ("DeLUCA", "McGINNIS"); a word with a run of three or more capitals is lowered and capitalised,
    keeping a Mc/Mac/De/Di/La/Le prefix as printed ("DeLUCA" -> "DeLuca"), except Roman numerals."""
    def fix(word):
        if word in ROMAN or not re.search(r"[A-Z]{3,}", word):
            return word
        m = re.match(r"^(Mc|Mac|De|Di|La|Le)(?=[A-Z]{2})", word)
        head, rest = (m.group(1), word[m.end():]) if m else ("", word)
        return head + re.sub(r"[A-Za-z]+", lambda w: w.group(0).capitalize(), rest)
    return " ".join(fix(w) for w in printed.split(" "))


def slug(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def iso(mmddyy):
    return datetime.strptime(mmddyy, "%m/%d/%y").date().isoformat() if mmddyy else None


def bill_key(palegis_type, number, special="0"):
    """('HB', '0017') -> 'hb17', the form palegis uses in its URLs.

    Bills in a special session are numbered separately, so they get a
    suffix: HB 1 of the first special session is 'hb1-ss1'.
    """
    key = f"{palegis_type.lower()}{int(number)}"
    return key if special == "0" else f"{key}-ss{special}"


# --------------------------------------------------------------------------- members

SUFFIX = {"jr", "sr", "ii", "iii", "iv"}
# Text palegis puts in a sponsor list when a sponsor withdrew: not a legislator, never a member record.
PLACEHOLDER = re.compile(r"^(?:prime\s+)?sponsors?\s+withdr(?:awn|ew)$", re.I)
# Districts were redrawn for the 2022 elections; sessions from 2023-0 on use that map.
# A district number means a different place under each map, so (map, chamber,
# district) is the key that joins a member's term to districts/.
MAP_2022 = "2022"


def spaced(printed):
    """'J.HARRIS' -> 'J. HARRIS': palegis sometimes prints an initial glued to the surname."""
    return re.sub(r"\b([A-Za-z])\.(?=[A-Za-z])", r"\1. ", printed)


def name_parts(printed):
    """'M. MACKENZIE' -> ('m', 'mackenzie'); 'John Inglis III' -> ('j', 'inglis')."""
    words = [w for w in re.split(r"[\s,]+", spaced(printed).strip()) if slug(w) not in SUFFIX and w]
    last = slug(words[-1]) if words else ""
    first = slug(words[0])[:1] if len(words) > 1 else None
    return first, last


class Members:
    """Resolves palegis names to member_ids and collects the member records.

    Rules from docs/ORGANIZATION.md: member_id is the surname, lowercased;
    surnames shared by two people get the first name appended (green_bill,
    green_derek). A name is matched to the 2025-26 roster by, in order:
      1. palegis bio ID, when the source gives one;
      2. chamber and district, if the surname agrees;
      3. chamber and surname (plus first initial, if printed), if that is unique.
    Anyone else, such as members who left before the roster snapshot, is kept
    by name and flagged with a note. That includes a sitting member's earlier
    terms under the pre-2023 district map: the district number no longer
    matches, and matching on surname alone merged two different people
    (found 2026-12-01 with the Mackenzies), so those terms stay a separate
    identity until a verified bridge to the roster exists.
    """

    def __init__(self, roster_dir, committed_dir=None):
        self.roster = []
        self.committed = []  # people outside the roster, as already committed: their ids are permanent
        self.outside = []
        self.conflicts = []  # two districts for one member in one chamber and session: a wrong merge
        self.people = {}     # member_id -> record
        for f in sorted(Path(roster_dir).glob("*/*.toml")):
            r = tomllib.loads(f.read_text())
            m = re.search(r"/bio/(\d+)/", r.get("palegis_bio_url", ""))
            self.roster.append({"full_name": r["full_name"], "last": slug(r["last_name"]),
                                "first": slug(r["full_name"])[:1],
                                "chamber": r["chamber"], "district": r["district"],
                                "party": r["party"], "bio_id": m and m.group(1)})
        by_last = defaultdict(list)
        for p in self.roster:
            by_last[p["last"]].append(p)
        for last, ps in by_last.items():
            for p in ps:
                p["member_id"] = last if len(ps) == 1 else f"{last}_{slug(p['full_name'].split()[0])}"
        # A surname shared by two roster members is never used bare, so a later
        # arrival with that surname also gets a first name.
        self.taken = {p["member_id"] for p in self.roster} | {p["last"] for p in self.roster}
        for f in sorted(Path(committed_dir).glob("*.toml")) if committed_dir and Path(committed_dir).is_dir() else []:
            c = tomllib.loads(f.read_text())
            self.taken.add(c["member_id"])
            if c.get("note"):
                first, last = name_parts((c.get("palegis_names") or [c["full_name"]])[0])
                self.committed.append({"member_id": c["member_id"], "full_name": c["full_name"], "last": last,
                                       "first": first, "bio_id": c.get("palegis_bio_id"), "note": c["note"],
                                       "chambers": {t["chamber"] for t in c.get("terms", [])},
                                       "districts": {t["district"] for t in c.get("terms", []) if t.get("district")},
                                       "party": next((t["party"] for t in c.get("terms", []) if t.get("party")), None)})

    def find(self, pool, chamber, district, first, last, bio_id):
        if bio_id:
            hit = [p for p in pool if p.get("bio_id") == bio_id]
            if hit:
                return hit[0]
        same = [p for p in pool if p["chamber"] == chamber and p["last"] == last
                and (not first or not p.get("first") or p["first"] == first)]
        if district:
            hit = [p for p in same if not p.get("district") or p["district"] == str(district)]
            return hit[0] if len(hit) == 1 else None
        return same[0] if len(same) == 1 else None

    def resolve(self, chamber, district, printed, party, session_year, bio_id=None):
        """Return the member_id for a name as palegis printed it."""
        district = str(district or "") or None
        first, last = name_parts(printed)
        p = (self.find(self.roster, chamber, district, first, last, bio_id)
             or self.find(self.outside, chamber, district, first, last, bio_id)
             or self.add_outside(chamber, district, printed, first, last, party, bio_id))
        if p in self.outside:
            full = tidy_name(printed)
            if len(full.split()) > len(p["full_name"].split()):
                p["full_name"] = full     # a roll call's full name beats a sponsor list's surname
            p["district"] = p.get("district") or district
            p["first"] = p.get("first") or first
            p["bio_id"] = p.get("bio_id") or bio_id
        rec = self.people.setdefault(p["member_id"], {"palegis_names": set(), "terms": {}})
        rec["person"] = p
        rec["palegis_names"].add(printed)
        t = rec["terms"].setdefault((chamber, session_year), {"chamber": chamber, "session_year": session_year})
        if session_year >= "2023":
            t["map"] = MAP_2022
        if district and t.get("district") and t["district"] != district:
            self.conflicts.append((p["member_id"], chamber, session_year, t["district"], district, printed))
        if district or p.get("district"):
            t["district"] = district or p["district"]
        if party or p.get("party"):
            t["party"] = party or p["party"]
        return p["member_id"]

    def committed_id(self, chamber, district, first, last, bio_id):
        """The id this person already has in the committed members sheet, or None. Ids are permanent and are
        never remade from the order files happen to be read in. Two possible people is an error, not a guess."""
        hit = [c for c in self.committed if c["last"] == last and chamber in c["chambers"]
               and (not bio_id or not c["bio_id"] or c["bio_id"] == bio_id)
               and (not first or not c["first"] or c["first"] == first)
               and (not district or not c["districts"] or district in c["districts"])]
        if len(hit) > 1:
            raise SystemExit(f"{last} ({chamber} {district}): more than one committed member could be this "
                             f"person: {sorted(c['member_id'] for c in hit)}")
        return hit[0] if hit else None

    def add_outside(self, chamber, district, printed, first, last, party, bio_id):
        full = tidy_name(printed)
        known = self.committed_id(chamber, district, first, last, bio_id)
        if known:
            p = {"member_id": known["member_id"], "full_name": known["full_name"], "last": last, "first": first,
                 "chamber": chamber, "district": district, "party": party, "bio_id": bio_id or known["bio_id"],
                 "note": known["note"]}
            self.outside.append(p)
            return p
        mid = last
        if mid in self.taken:
            mid = f"{last}_{slug(full.split()[0])}" if len(full.split()) > 1 and len(full.split()[0]) > 2 \
                else f"{last}_{chamber[0]}{district or ''}"
        self.taken.add(mid)
        p = {"member_id": mid, "full_name": full, "last": last, "first": first, "chamber": chamber,
             "district": district, "party": party, "bio_id": bio_id,
             "note": "Not in the 2025-26 roster snapshot. full_name is as palegis printed it."}
        self.outside.append(p)
        return p

    def suspects(self):
        """Members whose terms show two districts in one chamber under one district map. A person can move,
        but far more often this is two people merged because they share a surname. Review, do not ignore."""
        out = []
        for mid, rec in sorted(self.people.items()):
            seen = defaultdict(set)
            for (chamber, year), t in rec["terms"].items():
                if t.get("district"):
                    seen[(chamber, MAP_2022 if year >= "2023" else "2011")].add(t["district"])
            for (chamber, era), ds in seen.items():
                if len(ds) > 1:
                    out.append((mid, chamber, era, sorted(ds)))
        return out

    def records(self):
        for mid, rec in sorted(self.people.items()):
            p = rec["person"]
            out = {"member_id": mid, "full_name": p["full_name"],
                   "palegis_names": sorted(rec["palegis_names"]),
                   "terms": sorted(rec["terms"].values(), key=lambda t: (t["session_year"], t["chamber"]))}
            if p.get("bio_id"):
                out["palegis_bio_id"] = p["bio_id"]
            if p.get("note"):
                out["note"] = p["note"]
            yield mid, out


# --------------------------------------------------------------------------- bills

def outcome(session, actions, type_code):
    verbs = [a["action"] for a in actions]
    if any(v.startswith("Approved by the Governor") or v.startswith("Act No") for v in verbs):
        return "passed"
    if type_code == "R" and any(v.startswith(("Adopted", "Introduced and adopted")) for v in verbs):
        return "passed"
    if any("Vetoed" in v for v in verbs):
        return "vetoed"
    return "died" if session < "2025" else "pending"


def bill_record(b, members):
    year, sess = b.findtext("sessionYear"), b.findtext("session")
    t = b.find("type")
    chamber = CHAMBER[b.findtext("body")]
    palegis_type = b.findtext("body") + t.text      # HB, SB, HR, SR
    bid = bill_key(palegis_type, b.findtext("number"), sess)
    rec = {
        "bill_id": bid, "session_year": year, "palegis_id": b.get("id"),
        "chamber": chamber, "type": t.get("description"),
        "title": " ".join(b.findtext("shortTitle").split()),
        "url": f"https://www.palegis.us/legislation/bills/{year}/{bid}",
    }
    memo = b.find("cosponsorshipMemo")
    if memo is not None and memo.get("memoUrl"):
        rec["cosponsorship_memo_url"] = memo.get("memoUrl")
        rec["cosponsorship_memo_title"] = (memo.text or "").strip()

    sponsors = []
    listed = sorted(b.iter("sponsor"), key=lambda s: int(s.get("sequenceNumber")))
    prime_withdrew = bool(listed) and bool(PLACEHOLDER.match(listed[0].text.strip()))
    for i, s in enumerate(listed):
        if PLACEHOLDER.match(s.text.strip()):
            continue
        # The 2023-24 export spells the attribute "distictNumber".
        district = s.get("districtNumber") or s.get("distictNumber")
        mid = members.resolve(CHAMBER[s.get("body")], district, s.text.strip(),
                              s.get("party"), year)
        sponsors.append({"member_id": mid, "palegis_name": s.text.strip(),
                         "role": "prime" if i == 0 else "co", "seq": i})
    if sponsors:
        if sponsors[0]["role"] == "prime":
            rec["prime_sponsor"] = sponsors[0]["member_id"]
        rec["sponsors"] = sponsors

    rec["printers_numbers"] = [
        {"seq": int(n.get("sequence")), "pn": n.text, "pdf_url": n.get("billTextPdfUrl")}
        for n in b.iter("printersNumberHistory") for n in n.iter("number")]

    actions = []
    for a in b.iter("action"):
        verb = a.findtext("verb").strip()
        x = {"seq": int(a.get("sequence")), "date": iso(a.findtext("date")),
             "chamber": ACTION_CHAMBER[a.get("actionChamber")],
             "action": verb.rstrip(","),
             "full_action": " ".join(a.findtext("fullAction").split())}
        if a.findtext("committee"):
            x["body"] = a.findtext("committee")
        if a.findtext("printersNumber"):
            x["pn"] = a.findtext("printersNumber")
        if a.findtext("rollCallVote"):
            x["tally"] = a.findtext("rollCallVote").strip("() ")
        actions.append({k: v for k, v in x.items() if v is not None})
    rec["actions"] = actions
    if actions:
        last = actions[-1]["full_action"]
        rec["status"] = re.sub(r",?\s+[A-Z][a-z]{2,4}\.? \d{1,2}, \d{4}\s*$", "", last).strip()
        m = next((re.search(r"Act No\.\s*(\d+)", a["full_action"]) for a in actions
                  if a["action"].startswith("Act No")), None)
        if m:
            rec["act_number"] = int(m.group(1))
    rec["outcome"] = outcome(year, actions, t.text)
    if sess != "0":
        rec["special_session"] = int(sess)

    amends = [{"number": a.text, "chamber": CHAMBER.get(a.get("chamber")), "date": iso(a.get("date")),
               "amends_pn": a.get("amendsPN"), "url": a.get("amendmentUrl")}
              for a in b.iter("amendment")]
    if amends:
        rec["amendments"] = [{k: v for k, v in a.items() if v} for a in amends]
    return rec


# --------------------------------------------------------------------------- roll calls

def rollcalls_phv(dirpath, members):
    """PA Housing Votes' parsed roll calls -> {(session_year, bill_id): [roll_call]}."""
    out = defaultdict(list)
    for f in sorted(Path(dirpath).glob("*.json")):
        d = json.loads(f.read_text())
        year, sess = d["session"].split("-")
        session, chamber = year, d["chamber"]
        votes, names, skipped = {}, {}, []
        for m in d["members"]:
            if m.get("vote") not in VOTE:
                skipped.append(m.get("displayName"))
                continue
            mid = members.resolve(chamber, m.get("district") or "", m["displayName"], m.get("party"),
                                  session, m.get("bioId"))
            votes[mid], names[mid] = VOTE[m["vote"]], m["displayName"]
        t = d["tallies"]
        rc = {"chamber": chamber, "kind": d.get("kind", "floor"),
              "tally": f"{t['yea']}-{t['nay']}", "url": d["sourceUrl"],
              "votes": votes, "palegis_names": names}
        if d.get("voteDate"):
            rc["date"] = d["voteDate"]
        if "rcNum" in d:
            rc["rc_number"] = d["rcNum"]
        if "committeeCode" in d:
            rc["committee_code"], rc["rc_number"] = d["committeeCode"], d["rollCallId"]
        if skipped:
            rc["note"] = f"No vote recorded on the page for: {', '.join(skipped)}."
        bid = d["bill"]["id"].lower()
        out[(year, bid if sess == "0" else f"{bid}-ss{sess}")].append(rc)
    return out


def rollcalls_tfp(dirpath, members):
    """Transit Forward Philly's transportation votes -> {(session_year, bill_id): [roll_call]}."""
    out = defaultdict(list)
    rows = defaultdict(list)
    with open(Path(dirpath) / "member-votes.csv", newline="") as fh:
        for r in csv.DictReader(fh):
            rows[r["vote_key"]].append(r)
    for f in sorted((Path(dirpath) / "roll-calls").glob("*.toml")):
        meta = tomllib.loads(f.read_text())
        session = meta["session"][:4]    # "2025-26" -> "2025"; all regular session
        votes, names = {}, {}
        for r in rows[meta["vote_key"]]:
            name, v = r["member"], r["vote"]
            if v == "NA" and r["prior_vote"]:
                # The seat changed hands; the person who actually voted is in prior_vote.
                prior = ast.literal_eval(r["prior_vote"])
                name, v = prior["n"], prior["v"]
            if v not in VOTE:
                continue
            mid = members.resolve(meta["chamber"], r["district"], name, r["party"], session)
            votes[mid], names[mid] = VOTE[v], name
        rc = {"chamber": meta["chamber"], "kind": "floor" if "approps" not in meta["vote_key"] else "committee",
              "date": meta["date"], "motion": meta["motion"], "tally": meta["tally"],
              "url": meta["source_url"], "votes": votes, "palegis_names": names}
        m = re.search(r"rcNum=(\d+)", meta["source_url"])
        if m:
            rc["rc_number"] = int(m.group(1))
        out[(session, slug(meta["bill"]).replace("_", ""))].append(rc)
    return out


# --------------------------------------------------------------------------- districts

def r4(x):
    return round(x, 4) if isinstance(x, float) else x


def district_records(boundaries_dir):
    """PA Housing Votes' enriched district GeoJSON -> district records + bare geometry.

    Facts are attached as they were built: ACS 2023 5-year, Census permits,
    TIGER 2024 shapes, rebuilt 2026-11-12. See the boundaries README in
    tfp-data for method and caveats.

    Needs the 2026-11-12 build (pa-housing-votes 6180614 or later). Earlier
    builds split each municipality's population among districts by land
    area, which puts Philadelphia's House districts between 18k and 168k
    people. This script refuses such a file instead of publishing it.
    """
    for chamber in ("house", "senate"):
        gj = json.loads((Path(boundaries_dir) / f"pa_{chamber}_districts.geojson").read_text())
        geo = {"type": "FeatureCollection", "features": []}
        pops = [f["properties"]["population"] for f in gj["features"]]
        if max(pops) > 1.25 * min(pops):
            raise SystemExit(f"{chamber} district populations run {min(pops)}-{max(pops)}; "
                             "this looks like the old land-area build. Use 6180614 or later.")
        for f in gj["features"]:
            p = f["properties"]
            other = p.get("parentSenateDistricts") or p.get("nestedHouseDistricts") or []
            rec = {
                "district_id": f"{chamber}-{p['district']}",
                "map": MAP_2022, "chamber": chamber, "district": p["district"],
                "population": p["population"], "land_area_sq_mi": p["landAreaSqMi"],
                "top_counties": [{"name": c["name"], "geoid": c["geoid"],
                                  "population_share": r4(c["populationShare"])} for c in p["topCounties"]],
                "top_municipalities": [{"name": m["name"], "class": m["classCode"],
                                        "population_share": r4(m["populationShare"])}
                                       for m in p["topMunicipalities"]],
                "overlapping_districts": [{"chamber": "senate" if chamber == "house" else "house",
                                           "district": o["district"],
                                           "share_of_house_district": r4(o["overlapShareOfHD"]),
                                           "share_of_senate_district": r4(o["areaShareOfSD"])}
                                          for o in other],
                "facts": {k2: r4(p[k1]) for k1, k2 in [
                    ("medianIncome", "median_household_income"), ("medianHomeValue", "median_home_value"),
                    ("rentBurdenedPct", "rent_burdened_pct"), ("ownerBurdenedPct", "owner_burdened_pct"),
                    ("permitsPer1kPerYear", "permits_per_1k_per_year"), ("permits5yrTotal", "permits_5yr_total"),
                    ("popChange2020to2024Pct", "pop_change_2020_to_2024_pct")]
                    if p.get(k1) is not None},
                "facts_source": "Population: ACS 2023 5-year by municipality, split among districts by "
                                "2020 Census block population. Income, home value and cost burden: ACS "
                                "2023 5-year by census tract. Permits: Census Building Permits Survey, "
                                "except Philadelphia (L&I) and Pittsburgh (PLI) permits placed by address. "
                                "Population change: Census estimates, municipality level, so every "
                                "district inside one city shows that city's rate. Built 2026-11-12 by "
                                "PA Housing Votes build_districts.py.",
            }
            if p.get("classShares"):
                rec["municipal_class_shares"] = {k: r4(v) for k, v in p["classShares"].items()}
            geo["features"].append({"type": "Feature", "geometry": f["geometry"],
                                    "properties": {"map": MAP_2022, "chamber": chamber,
                                                   "district": p["district"]}})
            yield chamber, rec, None
        yield chamber, None, geo


# --------------------------------------------------------------------------- output

def drop_none(v):
    if isinstance(v, dict):
        return {k: drop_none(x) for k, x in v.items() if x is not None}
    if isinstance(v, list):
        return [drop_none(x) for x in v]
    return v


def write_ndjson(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(drop_none(r), ensure_ascii=False, sort_keys=True) + "\n")


# --------------------------------------------------------------------------- main

def attach_roll_calls(bills, sources):
    """Attach each source's roll calls to the loaded bills, once per vote.

    Two keys catch a repeat: the numbered identity (bill, chamber, kind, committee code, roll-call number), or,
    when a source has no number, its url, date and motion. The same vote also reaches us from two sources with
    different keys, so identical chamber, tally and member-by-member votes on one bill is also a repeat."""
    seen = set()
    for source in sources:
        for key, rcs in source.items():
            if key not in bills:
                continue
            for rc in rcs:
                ident = (key, rc["chamber"], rc["kind"], rc.get("committee_code"), rc.get("rc_number")) \
                    if rc.get("rc_number") is not None else \
                    (key, rc["chamber"], rc["kind"], rc.get("url"), rc.get("date"), rc.get("motion"))
                if ident in seen:
                    continue
                if any(x["chamber"] == rc["chamber"] and x["tally"] == rc["tally"] and x["votes"] == rc["votes"]
                       for x in bills[key].get("roll_calls", [])):
                    continue
                seen.add(ident)
                bills[key].setdefault("roll_calls", []).append(rc)


# The store holds bills and resolutions. A Bill History export also lists a few administrative documents per
# session (discharge resolutions, regulatory-review resolutions, an annex report, a higher-education property
# request): no title, no actions, and outside the schema. They are skipped, counted and printed, never silent.
LOADED_TYPES = {"HB", "SB", "HR", "SR"}


def load_history(paths, want, members, skipped=None):
    """{(session_year, bill_id): record} from Bill History exports. `want` is a set of keys, or None for every bill.
    `skipped`, if given, is a Counter filled with {palegis type description: count} for documents left out.

    Each export names how many documents it holds (`totalDocuments`); a different count means a truncated or
    partly parsed file, and the load stops. A bill appearing twice stops it too."""
    bills = {}
    for path in paths:
        root = ET.parse(path).getroot()
        n = 0
        for b in root.iter("bill"):
            n += 1
            if b.findtext("body") + b.find("type").text not in LOADED_TYPES:
                if skipped is not None:
                    skipped[b.find("type").get("description")] += 1
                continue
            key = (b.findtext("sessionYear"),
                   bill_key(b.findtext("body") + b.find("type").text, b.findtext("number"),
                            b.findtext("session")))
            if want is not None and key not in want:
                continue
            if key in bills:
                raise SystemExit(f"{path}: {key} appears twice")
            bills[key] = bill_record(b, members)
        total = root.get("totalDocuments")
        if total is None:
            raise SystemExit(f"{path}: no totalDocuments attribute, so the file cannot be checked for truncation")
        if int(total) != n:
            raise SystemExit(f"{path}: the file says {total} documents and {n} were read")
    return bills


def wanted(bill_list):
    """{(session_year, bill_id)} from scripts/bill_list.csv."""
    with open(bill_list, newline="") as fh:
        return {(r["session_year"], r["bill_id"].lower()) for r in csv.DictReader(fh)}


def main():
    root = Path(__file__).resolve().parent.parent
    ap = argparse.ArgumentParser()
    for a in ("roster", "rollcalls", "tfp-votes"):
        ap.add_argument(f"--{a}", required=True)
    ap.add_argument("--seated", nargs="*", default=[],
                    help="harvester/roster.py output, one file per session")
    ap.add_argument("--boundaries", help="needed unless --no-districts")
    ap.add_argument("--committed-members", default=root / "members",
                    help="the committed members sheet: ids already there are permanent and win")
    ap.add_argument("--no-districts", action="store_true",
                    help="write bills and members only; districts are left as committed (loaders skip the sheet)")
    ap.add_argument("--history", nargs="+", required=True)
    ap.add_argument("--bill-list", default=root / "scripts" / "bill_list.csv")
    ap.add_argument("--all", action="store_true",
                    help="every bill in the history files; the bill list is ignored")
    ap.add_argument("--out", default=root / "build" / "ndjson")
    args = ap.parse_args()

    want = None if args.all else wanted(args.bill_list)
    members = Members(args.roster, args.committed_members)
    # Seated rosters go first: they carry palegis's bio ID and full name, so a new member's id is made from
    # their full name rather than from a sponsor list's "D. MILLER".
    for path in args.seated:
        for line in Path(path).read_text().splitlines():
            r = json.loads(line)
            mid = members.resolve(r["chamber"], r["district"], r["full_name"], r["party"],
                                  r["session_year"], bio_id=r["palegis_bio_id"])
            p = members.people[mid]["person"]
            if p.get("note", "").startswith("Not in the 2025-26 roster snapshot"):
                p["note"] = f"Not in the 2025-26 roster snapshot; seated in {r['session_year']} per palegis."
    # Roll calls print full names and bio ids, sponsor lists print "D. MILLER". A member's id is made from the first
    # name seen and is permanent, so roll calls go first: Dan Miller must be miller_dan, not miller_h42.
    rc_sources = (rollcalls_phv(args.rollcalls, members), rollcalls_tfp(args.tfp_votes, members))
    skipped = Counter()
    # Canonical order (the file names carry the session), so the same inputs always mint the same ids.
    bills = load_history(sorted(args.history, key=lambda p: Path(p).name), want, members, skipped)

    attach_roll_calls(bills, rc_sources)

    out = Path(args.out)
    write_ndjson(out / "bills.ndjson", (bills[k] for k in sorted(bills)))
    write_ndjson(out / "members.ndjson", (rec for _, rec in members.records()))

    districts = []
    if args.no_districts:
        (out / "districts.ndjson").unlink(missing_ok=True)   # a stale file would be loaded as if it were new
    else:
        if not args.boundaries:
            raise SystemExit("--boundaries is required unless --no-districts is given")
        for chamber, rec, geo in district_records(args.boundaries):
            if rec:
                districts.append(rec)
            else:
                p = root / "district_shapes" / MAP_2022 / f"{chamber}.geojson"
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(json.dumps(geo, separators=(",", ":")) + "\n")
        write_ndjson(out / "districts.ndjson", districts)

    missing = [] if want is None else sorted(want - set(bills))
    print(f"{len(bills)} bills, {len(members.people)} members, "
          f"{sum(len(b.get('roll_calls', [])) for b in bills.values())} roll calls, "
          f"{len(districts)} districts -> {out}")
    if skipped:
        print(f"Skipped {sum(skipped.values())} administrative documents outside the schema: {dict(skipped)}")
    if members.conflicts:
        print(f"WARNING {len(members.conflicts)} member/session pairs with two districts, first 5: "
              f"{members.conflicts[:5]}")
    sus = members.suspects()
    if sus:
        print(f"WARNING {len(sus)} members with two districts under one map (possible merged people), "
              f"first 8: {sus[:8]}")
    if missing:
        raise SystemExit(f"not in the Bill History exports given: {missing}")


if __name__ == "__main__":
    main()
