#!/usr/bin/env python3
"""Who breaks with their party, and who breaks together.

For one session and chamber: take every contested floor roll call (at least 10% of votes cast on the
losing side, at least 100 votes cast in the House or 25 in the Senate) where the two parties' majorities
voted opposite ways, count a member as BREAKING when they vote against their own party's majority, and
score each pair of members on how often they break on the same votes. The score is compared with a null
that keeps every member's number of breaks and every vote's number of breakers fixed (curveball trades,
Strona et al. 2014, as in phila-urban-future/phl-council-data analysis/nullmodel.py), and a member can
only be moved onto votes they cast. `z` > 0 means the pair breaks together more than their volume and the
votes' own pull would produce.

Roll calls with an identical member-by-member split on the same day are one decision (a package).

    python3 analysis/blocs.py 2025 house            # prints the table
    python3 analysis/blocs.py 2025 house --json out.json --final    # final-passage votes only
"""
import argparse, collections, glob, itertools, json, os, re, sys, tomllib
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(session, chamber):
    members = {}
    for f in glob.glob(f"{ROOT}/members/*.toml"):
        m = tomllib.load(open(f, "rb")); members[m["member_id"]] = m
    calls = []
    for f in sorted(glob.glob(f"{ROOT}/bills/{session}/*.toml")):
        b = tomllib.load(open(f, "rb"))
        for rc in b.get("roll_calls", []):
            if rc.get("kind") == "floor" and rc["chamber"] == chamber:
                calls.append(dict(bill=b["bill_id"], title=b["title"], date=rc.get("date", ""), motion=rc.get("motion", ""), votes=rc["votes"]))
    return members, calls


def party_of(members, mid, session, chamber):
    t = [x for x in members.get(mid, {}).get("terms", []) if x["session_year"] == session and x["chamber"] == chamber]
    return t[-1]["party"] if t else None


def decisions(members, calls, session, chamber, final_only=False):
    floor = 100 if chamber == "house" else 25
    seen, out = set(), []
    for c in calls:
        if final_only and not re.search(r"final passage", c["motion"], re.I):
            continue
        v = {m: x for m, x in c["votes"].items() if x in ("Ayes", "Nays")}
        n, ny = len(v), sum(x == "Nays" for x in v.values())
        if n < floor or min(ny, n - ny) < n * 0.10:
            continue
        key = (c["date"], tuple(sorted(v.items())))
        if key in seen:
            continue
        seen.add(key)
        tally = collections.defaultdict(lambda: [0, 0]); P = {}
        for m, x in v.items():
            p = party_of(members, m, session, chamber); P[m] = p; tally[p][x == "Ayes"] += 1
        if "D" not in tally or "R" not in tally:
            continue
        maj = {p: tally[p][1] > tally[p][0] for p in "DR"}
        if maj["D"] == maj["R"]:
            continue
        out.append((c, v, P, maj))
    return out


def curveball(rows, elig, rng, trades):
    R = len(rows)
    for _ in range(trades):
        i, j = rng.integers(0, R, 2)
        if i == j: continue
        a, b = rows[i], rows[j]
        oa, ob = (a - b) & elig[j], (b - a) & elig[i]
        if not oa or not ob: continue
        pool = sorted(oa | ob); rng.shuffle(pool)
        rows[i] = (a - oa) | set(pool[:len(oa)]); rows[j] = (b - ob) | set(pool[len(oa):])
    return rows


def analyse(session, chamber, final_only=False, samples=300, min_votes=100, min_rate=0.15):
    members, calls = load(session, chamber)
    dec = decisions(members, calls, session, chamber, final_only)
    stat = collections.defaultdict(lambda: [0, 0])
    for _, v, P, maj in dec:
        for m, x in v.items():
            if P[m] in ("D", "R"):
                stat[m][0] += 1; stat[m][1] += ((x == "Ayes") != maj[P[m]])
    floor = min_votes if chamber == "house" else min_votes // 4
    cand = sorted([m for m, (n, b) in stat.items() if n >= floor and b / n >= min_rate], key=lambda m: -stat[m][1] / stat[m][0])
    idx = {m: i for i, m in enumerate(cand)}
    # decisions as events; a mark = the member broke; eligible = cast a vote on it
    marks = [set() for _ in dec]; elig = [set() for _ in dec]
    for e, (_, v, P, maj) in enumerate(dec):
        for m, x in v.items():
            if m in idx and P[m] in ("D", "R"):
                elig[e].add(idx[m])
                if (x == "Ayes") != maj[P[m]]: marks[e].add(idx[m])
    k = len(cand)
    def pairs(rows):
        M = np.zeros((k, k))
        for r in rows:
            r = sorted(r)
            for a, b in itertools.combinations(r, 2): M[a, b] += 1
        return M
    obs = pairs(marks)
    rng = np.random.default_rng(7)
    sums = np.zeros((k, k)); sq = np.zeros((k, k))
    for _ in range(samples):
        M = pairs(curveball([set(r) for r in marks], elig, rng, 6 * len(marks)))
        sums += M; sq += M * M
    mu = sums / samples; sd = np.sqrt(np.maximum(sq / samples - mu * mu, 1e-9))
    both_elig = np.zeros((k, k))
    for r in elig:
        for a, b in itertools.combinations(sorted(r), 2): both_elig[a, b] += 1
    out = []
    for a, b in itertools.combinations(range(k), 2):
        if both_elig[a, b] < 30: continue
        out.append(dict(a=cand[a], b=cand[b], both=int(obs[a, b]), expected=round(float(mu[a, b]), 1), z=round(float((obs[a, b] - mu[a, b]) / sd[a, b]), 1), eligible=int(both_elig[a, b])))
    people = [dict(id=m, name=members[m]["full_name"], party=party_of(members, m, session, chamber),
                   district=next((t["district"] for t in members[m]["terms"] if t["session_year"] == session and t["chamber"] == chamber), ""),
                   votes=stat[m][0], broke=stat[m][1]) for m in cand]
    return dict(session=session, chamber=chamber, final_only=final_only, decisions=len(dec), people=people, pairs=out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("session"); ap.add_argument("chamber", choices=["house", "senate"])
    ap.add_argument("--final", action="store_true"); ap.add_argument("--json"); ap.add_argument("--samples", type=int, default=300)
    ap.add_argument("--min-rate", type=float, default=0.15)
    a = ap.parse_args()
    r = analyse(a.session, a.chamber, a.final, a.samples, min_rate=a.min_rate)
    if a.json:
        os.makedirs(os.path.dirname(os.path.abspath(a.json)), exist_ok=True); json.dump(r, open(a.json, "w"), indent=1)
    print(f"{a.session} {a.chamber}{' final passage' if a.final else ''}: {r['decisions']} party-line decisions")
    for p in r["people"]:
        print(f"  {p['name']:24} {p['party']}-{p['district']:<4} broke {p['broke']}/{p['votes']} = {p['broke']/p['votes']:.0%}")
    top = sorted(r["pairs"], key=lambda x: -x["z"])[:15]
    print("  strongest pairs (z):")
    for x in top: print(f"    {x['a']:14} + {x['b']:14} both {x['both']:>3} expected {x['expected']:>5} z {x['z']}")
