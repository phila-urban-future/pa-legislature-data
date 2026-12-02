"""Add a new session's seats to the members sheet from a seated roster, without re-importing bills.

    python3 harvester/roster.py --session 2027
    python3 scripts/seat_session.py build/rosters/2027.ndjson
    python3 scripts/load.py build/ndjson --message "members: seat the 2027-28 session"

Reads the committed members/ records and one roster from harvester/roster.py, and writes
build/ndjson/members.ndjson: every committed member, unchanged, plus a term for each seat in
the roster. It only adds. No member is removed or renamed, and no existing term changes.

Each seat is matched to a member in this order:
  1. palegis bio ID;
  2. the member who held the same seat in the previous session, if the surname agrees
     (palegis sometimes gives a re-elected member a new bio ID);
  3. exactly one member with the same full name (someone moving between chambers);
otherwise the seat holder is a new member. A new member_id is the surname, lowercased; if that
is taken, the surname plus first name. Existing ids are never changed to make room.

Standard library only (Python 3.11+).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAP = "2022"


def ascii_words(name: str) -> list[str]:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z]+", s)


SUFFIXES = {"jr", "sr", "ii", "iii", "iv"}


def surname(full: str) -> str:
    """The last name, hyphenated parts joined with "_" as in existing ids (phillips_hill)."""
    tokens = [t for t in full.split() if ascii_words(t) and ascii_words(t)[0] not in SUFFIXES]
    return slug(ascii_words(tokens[-1])) if tokens else ""


def slug(words: list[str]) -> str:
    return "_".join(words)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("roster", help="harvester/roster.py output for one session")
    ap.add_argument("--out", default=ROOT / "build" / "ndjson")
    a = ap.parse_args()

    members = {}
    for f in sorted((ROOT / "members").glob("*.toml")):
        m = tomllib.loads(f.read_text())
        members[m["member_id"]] = m
    seats = [json.loads(line) for line in Path(a.roster).read_text().splitlines() if line.strip()]
    sessions = {s["session_year"] for s in seats}
    if len(sessions) != 1:
        sys.exit(f"one session per roster, got {sorted(sessions)}")
    session = sessions.pop()
    prev = str(int(session) - 2)
    if any(t["session_year"] == session for m in members.values() for t in m["terms"]):
        sys.exit(f"members/ already has {session} terms; this script only seats a session once")

    by_bio = {m["palegis_bio_id"]: mid for mid, m in members.items() if m.get("palegis_bio_id")}
    by_prev_seat = {(t["chamber"], t.get("district")): mid
                    for mid, m in members.items() for t in m["terms"] if t["session_year"] == prev}
    by_name: dict[str, list[str]] = {}
    for mid, m in members.items():
        by_name.setdefault(" ".join(ascii_words(m["full_name"])), []).append(mid)

    how = {"bio id": 0, "same seat": 0, "same name": 0, "new": 0}
    new_ids, bio_changed = [], []
    for s in sorted(seats, key=lambda s: (s["chamber"], int(s["district"]))):
        mid, rule = by_bio.get(s["palegis_bio_id"]), "bio id"
        if not mid:
            held = by_prev_seat.get((s["chamber"], s["district"]))
            if held and surname(members[held]["full_name"]) == surname(s["full_name"]):
                mid, rule = held, "same seat"
        if not mid:
            same = by_name.get(" ".join(ascii_words(s["full_name"])), [])
            if len(same) == 1:
                mid, rule = same[0], "same name"
        if not mid:
            words = ascii_words(s["full_name"])
            last = surname(s["full_name"])
            mid = last if last not in members else slug([last, words[0]])
            if mid in members:
                sys.exit(f"{s['full_name']} ({s['chamber']} {s['district']}): no free id ({mid} is taken)")
            members[mid] = {"member_id": mid, "full_name": s["full_name"],
                            "palegis_bio_id": s["palegis_bio_id"], "palegis_names": [s["full_name"]],
                            "terms": [], "note": f"First seated in {session} per palegis."}
            rule = "new"
            new_ids.append(mid)
        m = members[mid]
        if rule != "bio id" and m.get("palegis_bio_id") and m["palegis_bio_id"] != s["palegis_bio_id"]:
            bio_changed.append(f"{mid}: {m['palegis_bio_id']} -> {s['palegis_bio_id']}")
        if s["full_name"] not in m["palegis_names"]:
            m["palegis_names"] = sorted(set(m["palegis_names"]) | {s["full_name"]})
        m["terms"].append({"chamber": s["chamber"], "district": s["district"], "map": MAP,
                           "party": s["party"], "session_year": session})
        how[rule] += 1

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "members.ndjson", "w", encoding="utf-8") as fh:
        for mid in sorted(members):
            fh.write(json.dumps(members[mid], ensure_ascii=False, sort_keys=True) + "\n")
    print(f"{session}: {len(seats)} seats -> {how}; {len(members)} members", file=sys.stderr)
    if new_ids:
        print(f"new members ({len(new_ids)}): {', '.join(new_ids)}", file=sys.stderr)
    if bio_changed:
        print(f"bio id differs from the committed one, kept the committed id ({len(bio_changed)}): "
              f"{'; '.join(bio_changed)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
