"""Build the example records in examples/ from data CPUF already has.

    python examples/build_examples.py \
        --history PA-Bill-History-2023-RegularSession.xml PA-Bill-History-2025-RegularSession.xml \
        --housing ~/projects/pa-housing-votes/src/data/bills/all-bills.ts \
        --transport ~/projects/tfp-data/pipelines/pa_bill_info/transportation-bills.txt \
        --roster ~/projects/tfp-data/datasets/pennsylvania/legislators-2025-2026/records \
        --rollcalls ~/projects/pa-housing-votes/pipeline/data/rollcalls \
        --tfp-votes ~/projects/tfp-data/datasets/pennsylvania/transportation-votes-2025-26 \
        --boundaries ~/projects/tfp-data/datasets/pennsylvania/boundaries \
        --out examples

The --history files are the per-session Bill History exports from
https://www.palegis.us/data, unzipped. The other inputs are the bill lists and
roll calls collected by PA Housing Votes and Transit Forward Philly, and the
House and Senate district GeoJSON (with Census facts) that PA Housing Votes built.

This is a one-off sketch of docs/ORGANIZATION.md section 4, not the
harvester. It does not use gitsheets, so the TOML it writes is close to, but
not guaranteed to be, gitsheets' canonical form. The parts worth keeping for
the real harvester are bill_record() (Bill History XML to a bill record) and
the member_id rules in Members.
Python 3.11+, standard library only.
"""
import argparse
import ast
import csv
import json
import re
import tomllib
import unicodedata
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime
from pathlib import Path

CHAMBER = {"H": "house", "S": "senate"}
VOTE = {"Yea": "Ayes", "Y": "Ayes", "Nay": "Nays", "N": "Nays", "NV": "Not voting",
        "LVE": "Excused", "E": "Excused"}


def slug(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def iso(mmddyy):
    return datetime.strptime(mmddyy, "%m/%d/%y").date().isoformat() if mmddyy else None


def bill_key(palegis_type, number):
    """('HB', '0017') -> 'hb17', the form palegis uses in its URLs."""
    return f"{palegis_type.lower()}{int(number)}"


# --------------------------------------------------------------------------- members

SUFFIX = {"jr", "sr", "ii", "iii", "iv"}
# Districts were redrawn for the 2022 elections; sessions from 2023-0 on use that map.
# A district number means a different place under each map, so (map, chamber,
# district) is the key that joins a member's term to districts/.
MAP_2022 = "2022"


def name_parts(printed):
    """'M. MACKENZIE' -> ('m', 'mackenzie'); 'John Inglis III' -> ('j', 'inglis')."""
    words = [w for w in re.split(r"[\s,]+", printed.strip()) if slug(w) not in SUFFIX and w]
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
    by name and flagged with a note.
    """

    def __init__(self, roster_dir):
        self.roster = []
        self.outside = []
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

    def resolve(self, chamber, district, printed, party, session, bio_id=None):
        """Return the member_id for a name as palegis printed it."""
        district = str(district or "") or None
        first, last = name_parts(printed)
        p = (self.find(self.roster, chamber, district, first, last, bio_id)
             or self.find(self.outside, chamber, district, first, last, bio_id)
             or self.add_outside(chamber, district, printed, first, last, party, bio_id))
        if p in self.outside:
            full = printed if printed != printed.upper() else printed.title()
            if len(full.split()) > len(p["full_name"].split()):
                p["full_name"] = full     # a roll call's full name beats a sponsor list's surname
            p["district"] = p.get("district") or district
            p["first"] = p.get("first") or first
            p["bio_id"] = p.get("bio_id") or bio_id
        rec = self.people.setdefault(p["member_id"], {"palegis_names": set(), "terms": {}})
        rec["person"] = p
        rec["palegis_names"].add(printed)
        t = rec["terms"].setdefault((chamber, session), {"chamber": chamber, "session": session})
        if session >= "2023":
            t["map"] = MAP_2022
        if district or p.get("district"):
            t["district"] = district or p["district"]
        if party or p.get("party"):
            t["party"] = party or p["party"]
        return p["member_id"]

    def add_outside(self, chamber, district, printed, first, last, party, bio_id):
        full = printed if printed != printed.upper() else printed.title()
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

    def records(self):
        for mid, rec in sorted(self.people.items()):
            p = rec["person"]
            out = {"member_id": mid, "full_name": p["full_name"],
                   "palegis_names": sorted(rec["palegis_names"]),
                   "terms": sorted(rec["terms"].values(), key=lambda t: (t["session"], t["chamber"]))}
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
    session = f"{year}-{sess}"
    t = b.find("type")
    chamber = CHAMBER[b.findtext("body")]
    palegis_type = b.findtext("body") + t.text      # HB, SB, HR, SR
    bid = bill_key(palegis_type, b.findtext("number"))
    rec = {
        "bill_id": bid, "session": session, "palegis_id": b.get("id"),
        "chamber": chamber, "type": t.get("description"),
        "title": " ".join(b.findtext("shortTitle").split()),
        "url": f"https://www.palegis.us/legislation/bills/{year}/{bid}",
    }
    memo = b.find("cosponsorshipMemo")
    if memo is not None and memo.get("memoUrl"):
        rec["cosponsorship_memo_url"] = memo.get("memoUrl")
        rec["cosponsorship_memo_title"] = (memo.text or "").strip()

    sponsors = []
    for i, s in enumerate(sorted(b.iter("sponsor"), key=lambda s: int(s.get("sequenceNumber")))):
        # The 2023-24 export spells the attribute "distictNumber".
        district = s.get("districtNumber") or s.get("distictNumber")
        mid = members.resolve(CHAMBER[s.get("body")], district, s.text.strip(),
                              s.get("party"), session)
        sponsors.append({"member_id": mid, "palegis_name": s.text.strip(),
                         "role": "prime" if i == 0 else "co", "seq": i})
    if sponsors:
        rec["prime_sponsor"] = sponsors[0]["member_id"]
        rec["sponsors"] = sponsors

    rec["printers_numbers"] = [
        {"seq": int(n.get("sequence")), "pn": n.text, "pdf_url": n.get("billTextPdfUrl")}
        for n in b.iter("printersNumberHistory") for n in n.iter("number")]

    actions = []
    for a in b.iter("action"):
        verb = a.findtext("verb").strip()
        x = {"seq": int(a.get("sequence")), "date": iso(a.findtext("date")),
             "chamber": CHAMBER.get(a.get("actionChamber"), a.get("actionChamber")),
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

    amends = [{"number": a.text, "chamber": CHAMBER.get(a.get("chamber")), "date": iso(a.get("date")),
               "amends_pn": a.get("amendsPN"), "url": a.get("amendmentUrl")}
              for a in b.iter("amendment")]
    if amends:
        rec["amendments"] = [{k: v for k, v in a.items() if v} for a in amends]
    return rec


# --------------------------------------------------------------------------- roll calls

def rollcalls_phv(dirpath, members):
    """PA Housing Votes' parsed roll calls -> {(session, bill_id): [roll_call]}."""
    out = defaultdict(list)
    for f in sorted(Path(dirpath).glob("*.json")):
        d = json.loads(f.read_text())
        session, chamber = d["session"], d["chamber"]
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
        out[(session, d["bill"]["id"].lower())].append(rc)
    return out


def rollcalls_tfp(dirpath, members):
    """Transit Forward Philly's transportation votes -> {(session, bill_id): [roll_call]}."""
    out = defaultdict(list)
    rows = defaultdict(list)
    with open(Path(dirpath) / "member-votes.csv", newline="") as fh:
        for r in csv.DictReader(fh):
            rows[r["vote_key"]].append(r)
    for f in sorted((Path(dirpath) / "roll-calls").glob("*.toml")):
        meta = tomllib.loads(f.read_text())
        session = meta["session"][:4] + "-0"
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


# --------------------------------------------------------------------------- toml

def tval(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{tkey(k)} = {tval(x)}" for k, x in sorted(v.items())) + " }"
    if isinstance(v, list):
        return "[" + ", ".join(tval(x) for x in v) + "]"
    return json.dumps(v, ensure_ascii=False)


def tkey(k):
    return k if re.fullmatch(r"[A-Za-z0-9_-]+", k) else json.dumps(k)


def drop_none(v):
    if isinstance(v, dict):
        return {k: drop_none(x) for k, x in v.items() if x is not None}
    if isinstance(v, list):
        return [drop_none(x) for x in v]
    return v


def to_toml(rec):
    rec = drop_none(rec)
    lines = [f"{tkey(k)} = {tval(v)}" for k, v in sorted(rec.items())
             if not (isinstance(v, list) and v and isinstance(v[0], dict)) and not isinstance(v, dict)]
    for k, v in sorted(rec.items()):
        if isinstance(v, dict):
            lines += ["", f"[{k}]"] + [f"{tkey(a)} = {tval(b)}" for a, b in sorted(v.items())]
    for k, v in sorted(rec.items()):
        if isinstance(v, list) and v and isinstance(v[0], dict):
            for item in v:
                lines += ["", f"[[{k}]]"]
                subs = []
                for ik, iv in sorted(item.items()):
                    if isinstance(iv, dict):
                        subs.append((ik, iv))
                    else:
                        lines.append(f"{tkey(ik)} = {tval(iv)}")
                for ik, iv in subs:
                    lines += ["", f"[{k}.{ik}]"] + [f"{tkey(a)} = {tval(b)}" for a, b in sorted(iv.items())]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- main

def wanted(housing_ts, transport_txt):
    """{(session, bill_id): (list, label)} from the two projects' bill lists."""
    want = {}
    ts = Path(housing_ts).read_text()
    for m in re.finditer(r'id: "([A-Z]+\d+)",.*?session: "(\d{4})-\d{4}",.*?shortTitle:\s*"([^"]*)"', ts, re.S):
        want[(f"{m.group(2)}-0", m.group(1).lower())] = ("housing", m.group(3))
    for line in Path(transport_txt).read_text().splitlines():
        line = line.split("#")[0].strip()
        if line:
            bid, _, yr = line.partition(":")
            want[(f"{yr or '2025'}-0", bid.lower())] = ("transportation", "")
    return want


def main():
    ap = argparse.ArgumentParser()
    for a in ("housing", "transport", "roster", "rollcalls", "tfp-votes", "boundaries", "out"):
        ap.add_argument(f"--{a}", required=True)
    ap.add_argument("--history", nargs="+", required=True)
    args = ap.parse_args()

    want = wanted(args.housing, args.transport)
    members = Members(args.roster)
    bills = {}
    for path in args.history:
        for b in ET.parse(path).getroot().iter("bill"):
            key = (f"{b.findtext('sessionYear')}-{b.findtext('session')}",
                   bill_key(b.findtext("body") + b.find("type").text, b.findtext("number")))
            if key in want:
                bills[key] = bill_record(b, members)

    seen = set()
    for source in (rollcalls_phv(args.rollcalls, members), rollcalls_tfp(args.tfp_votes, members)):
        for key, rcs in source.items():
            if key not in bills:
                continue
            for rc in rcs:
                ident = (rc["chamber"], rc["kind"], rc.get("committee_code"), rc.get("rc_number"))
                if ident in seen:
                    continue
                seen.add(ident)
                bills[key].setdefault("roll_calls", []).append(rc)
    for b in bills.values():
        if "roll_calls" in b:
            b["roll_calls"].sort(key=lambda r: (r.get("date") or "", r["kind"], r.get("rc_number") or 0))

    out = Path(args.out)
    for (session, bid), rec in bills.items():
        p = out / "bills" / session / f"{bid}.toml"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(to_toml(rec))
    for mid, rec in members.records():
        p = out / "members" / f"{mid}.toml"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(to_toml(rec))

    nd = 0
    for chamber, rec, geo in district_records(args.boundaries):
        if rec:
            p = out / "districts" / MAP_2022 / chamber / f"{rec['district']}.toml"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(to_toml(rec))
            nd += 1
        else:
            (out / "districts" / MAP_2022 / f"{chamber}.geojson").write_text(json.dumps(geo, separators=(",", ":")))
    print(f"{nd} districts")

    missing = sorted(set(want) - set(bills))
    with open(out / "bills.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["session", "bill_id", "list", "list_label", "title", "outcome", "n_roll_calls", "record"])
        for key in sorted(want):
            lst, label = want[key]
            b = bills.get(key)
            w.writerow([key[0], key[1], lst, label, b and b["title"], b and b["outcome"],
                        b and len(b.get("roll_calls", [])),
                        b and f"bills/{key[0]}/{key[1]}.toml"])
    print(f"{len(bills)} bills, {len(members.people)} members, "
          f"{sum(len(b.get('roll_calls', [])) for b in bills.values())} roll calls; "
          f"not found: {missing}")


if __name__ == "__main__":
    main()
