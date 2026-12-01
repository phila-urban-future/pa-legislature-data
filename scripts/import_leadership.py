"""Build the leadership sheet for a session from Transit Forward Philly's compilation.

    python3 scripts/import_leadership.py --session 2027 \\
        --tfp <tfp-data checkout>/datasets/pennsylvania \\
        --roster build/rosters/2027.ndjson \\
        [--members build/ndjson/members.ndjson]

Transit Forward Philly (github.com/transit-forward-philly/data) compiles the
2027-28 caucus leadership from Spotlight PA, PoliticsPA and other reporting,
in two datasets:

- election-2026-results: leaders who won a seat in 2026, as leadership_*
  fields on their seat record;
- legislature-leadership-2027-28: every other post, including posts with no
  holder yet.

This joins them into one record per post. The holder's seat is matched to
the session's palegis roster (harvester/roster.py) for their bio ID, and
the bio ID to members/ (or --members, the importer's fresh output) for their
member_id. A holder whose seat doesn't match the roster by surname stops the
import.

Writes build/ndjson/leadership.ndjson. Standard library only.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
import tomllib
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TFP = "https://github.com/transit-forward-philly/data/tree/main/datasets/pennsylvania/"
SESSION_DATASETS = {"2027": ("election-2026-results", "legislature-leadership-2027-28")}


def slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def words(s: str) -> set[str]:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return set(re.findall(r"[a-z]+", s)) - {"jr", "sr", "ii", "iii", "iv"}


def caucus_key(caucus: str) -> str:
    party = "dem" if "Democrat" in caucus else "rep" if "Republican" in caucus else slug(caucus)
    m = re.search(r"-\s*(.+?) delegation", caucus)
    return f"{party}-{slug(m.group(1))[:5]}-delegation" if m else party


def post_id(chamber: str, caucus: str, role: str) -> str:
    key, role = caucus_key(caucus), slug(role)
    if key.endswith("-delegation") and role.startswith("delegation-"):
        role = role[len("delegation-"):]
    return f"{chamber}-{key}-{role}"


def member_ids(members_ndjson: str | None) -> dict[str, str]:
    out = {}
    if members_ndjson:
        recs = (json.loads(line) for line in open(members_ndjson, encoding="utf-8"))
    else:
        recs = (tomllib.load(open(f, "rb")) for f in glob.glob(os.path.join(ROOT, "members", "*.toml")))
    for m in recs:
        if m.get("palegis_bio_id"):
            out[m["palegis_bio_id"]] = m["member_id"]
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--session", required=True)
    ap.add_argument("--tfp", required=True, help="tfp-data's datasets/pennsylvania folder")
    ap.add_argument("--roster", required=True, help="harvester/roster.py output for the session")
    ap.add_argument("--members", help="importer members.ndjson; default: committed members/")
    ap.add_argument("--out", default=os.path.join(ROOT, "build", "ndjson"))
    a = ap.parse_args()
    results, posts = SESSION_DATASETS[a.session]
    seats = {(r["chamber"], r["district"]): r
             for r in map(json.loads, open(a.roster, encoding="utf-8"))}
    by_bio = member_ids(a.members)

    def holder(rec: dict, chamber: str, name: str | None, district: str | None) -> None:
        if not name:
            return
        rec["holder_name"] = name
        if not district:
            sys.exit(f"{rec['post_id']}: {name} has no district")
        rec["district"] = district
        seat = seats.get((chamber, district))
        if not seat or not (words(name) & words(seat["full_name"])):
            sys.exit(f"{rec['post_id']}: {name} ({chamber} {district}) doesn't match the roster "
                     f"({seat and seat['full_name']})")
        rec["palegis_bio_id"] = seat["palegis_bio_id"]
        if seat["palegis_bio_id"] in by_bio:
            rec["member_id"] = by_bio[seat["palegis_bio_id"]]

    out = {}
    for f in sorted(glob.glob(os.path.join(a.tfp, results, "records", "*", "*.toml"))):
        t = tomllib.load(open(f, "rb"))
        if "leadership_role" not in t:
            continue
        rec = {"session_year": a.session, "chamber": t["chamber"],
               "post_id": post_id(t["chamber"], t["leadership_caucus"], t["leadership_role"]),
               "caucus": t["leadership_caucus"], "role": t["leadership_role"],
               "status": t["leadership_status"], "source": t["leadership_source"],
               "source_date": t["leadership_source_date"], "as_of": t["as_of"],
               "compiled_from": TFP + results}
        if t.get("leadership_note"):
            rec["note"] = t["leadership_note"]
        holder(rec, t["chamber"], t["winner"], t["district"])
        out[rec["post_id"]] = rec
    for f in sorted(glob.glob(os.path.join(a.tfp, posts, "records", "*", "*.toml"))):
        t = tomllib.load(open(f, "rb"))
        rec = {"session_year": a.session, "chamber": t["chamber"], "post_id": t["post_id"],
               "caucus": t["caucus"], "role": t["role"], "status": t["status"],
               "source": t["source"], "source_date": t["source_date"], "as_of": t["as_of"],
               "compiled_from": TFP + posts}
        if not rec["post_id"].startswith(rec["chamber"] + "-"):
            rec["post_id"] = f'{rec["chamber"]}-{rec["post_id"]}'
        if t.get("note"):
            rec["note"] = t["note"]
        holder(rec, t["chamber"], t.get("holder"), t.get("district"))
        if rec["post_id"] in out:
            sys.exit(f"{rec['post_id']}: in both TFP datasets")
        out[rec["post_id"]] = rec
    # Every record names its original source. Stop rather than publish an unnamed one;
    # fix the compilation, or the committed record, instead.
    unnamed = sorted(k for k, r in out.items()
                     if "no outlet" in r["source"].lower() or "brief" in (r["source"] + r.get("note", "")).lower())
    if unnamed:
        sys.exit(f"leadership: {len(unnamed)} posts cite an unnamed source: {', '.join(unnamed)}")
    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, "leadership.ndjson")
    with open(path, "w", encoding="utf-8") as fh:
        for k in sorted(out):
            fh.write(json.dumps(out[k], ensure_ascii=False, sort_keys=True) + "\n")
    held = sum(1 for r in out.values() if "holder_name" in r)
    no_id = [r["holder_name"] for r in out.values() if "holder_name" in r and "member_id" not in r]
    print(f"leadership: {len(out)} posts, {held} with a holder; "
          f"{len(no_id)} holders not yet in members/: {no_id}", file=sys.stderr)


if __name__ == "__main__":
    main()
