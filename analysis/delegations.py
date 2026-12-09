#!/usr/bin/env python3
"""A Senate district's House delegation: the House members whose districts overlap it, how much, and how often
each breaks with their party. Joins taxonomy/house_in_senate.csv (analysis/nesting.py) to the break rates from
analysis/blocs.py (party-split final-passage votes, one session).

    python3 analysis/delegations.py 2025 site/src/data/coalitions/delegations-2025.json
"""
import collections, csv, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import blocs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
session, out = sys.argv[1], sys.argv[2]
H = blocs.analyse(session, "house", final_only=True, samples=1, min_rate=0.0)
S = blocs.analyse(session, "senate", final_only=True, samples=1, min_rate=0.0)
hm = {p["district"]: p for p in H["people"]}
overlap = collections.defaultdict(list)
for r in csv.DictReader(open(f"{ROOT}/taxonomy/house_in_senate.csv")):
    overlap[r["senate"]].append(r)
rows = {}
for s in S["people"]:
    house = []
    for r in sorted(overlap[s["district"]], key=lambda r: -float(r["of_senate"])):
        p = hm.get(r["house"])
        if not p:
            continue
        house.append(dict(district=r["house"], name=p["name"], party=p["party"], of_senate=float(r["of_senate"]),
                          of_house=float(r["of_house"]), broke=p["broke"], votes=p["votes"]))
    rows[s["district"]] = dict(senator=dict(name=s["name"], party=s["party"], district=s["district"], broke=s["broke"], votes=s["votes"]), house=house)
json.dump(dict(session=session, decisions=dict(house=H["decisions"], senate=S["decisions"]), districts=rows), open(out, "w"), indent=1)
print(f"{len(rows)} Senate districts -> {out}")
