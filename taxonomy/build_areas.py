"""One subject area per Pennsylvania bill: taxonomy/bill_areas.csv.

    python taxonomy/build_areas.py [--bills bills] [--out taxonomy/bill_areas.csv]

Reads the bill records and applies the tables in rules.py. The records stay raw: this writes a separate file.

Each signal votes for an area. The statute title and the named act carry three votes (one for a catch-all), a title
pattern two, a committee one. The area with the most votes wins; a tie goes to the area listed first in
shared_areas.csv, so the result never depends on dict order. `area2_id` is the runner-up when it has at least two votes,
for a bill with a second subject. A bill nothing votes for is `other`.

Rows are keyed on (session_year, bill_id): the same bill number recurs in later sessions.

A statute title number that rules.py does not know, or whose printed name does not match, STOPS the build: a new title
number or a reused one must not be classified by default.
"""
import argparse
import collections
import csv
import glob
import os
import re
import sys
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rules as R  # noqa: E402

TITLE_CLAUSE = re.compile(r"(?<!\d)(\d{1,2})\s*\(([A-Za-z][^()]*)\)")
ACT_NAME = re.compile(r"known as (?:the )?([^,;]+?)(?:,| in | further| providing|$)", re.I)
REFERRAL = re.compile(r"^(?:re-)?referred to", re.I)


def statute_titles(title):
    """[(number, printed name)] for 'Title 53 (Municipalities Generally)' and 'Titles 53 (...) and 75 (...)'."""
    if not re.search(r"\bTitles? \d", title):
        return []
    return [(int(n), name.strip()) for n, name in TITLE_CLAUSE.findall(title)]


def strip_boilerplate(title):
    """The title with the statute names and act name removed, so the title patterns see only what the bill does."""
    t = TITLE_CLAUSE.sub(" ", title)
    t = ACT_NAME.sub(" ", t)
    t = R.ACTORS.sub(" ", t)
    return re.sub(r"Pennsylvania Consolidated Statutes", " ", t, flags=re.I)


def votes_for(bill):
    title = bill["title"]
    votes = collections.Counter()
    basis = []
    for num, name in statute_titles(title):
        if num not in R.TITLE_AREA:
            raise SystemExit(f"{bill['bill_id']}: Title {num} ({name}) is not in rules.TITLE_AREA; add it")
        if not re.match(R.TITLE_NAMES[num], name.strip(), re.I) and (num, name.lower()) not in R.TITLE_NAME_ERRORS:
            raise SystemExit(f"{bill['bill_id']}: Title {num} is printed as {name!r}, expected {R.TITLE_NAMES[num]!r}")
        area, w = R.TITLE_AREA[num]
        votes[area] += w
        basis.append(f"title{num}")
    m = ACT_NAME.search(title)
    if m:
        for rx, area, w in R.ACT_RULES:
            if re.search(rx, m.group(1), re.I):
                votes[area] += w
                basis.append("act")
                break
    if R.HONOR.search(title):
        votes["ceremonial"] += R.HONOR_VOTES
        basis.append("honor")
    if R.CONSTITUTION.search(title):
        votes["govt_ethics"] += R.WEAK
        basis.append("constitution")
    body = strip_boilerplate(title)
    seen = []
    for rx, area in R.TITLE_RULES:
        if re.search(rx, body, re.I) and area not in seen:
            seen.append(area)
    for area in seen[:2]:
        votes[area] += 2
        basis.append("words")
    bodies = {a.get("body", "") for a in bill.get("actions", []) if REFERRAL.search(a.get("action", ""))}
    voted = set()
    for body_name in sorted(bodies):
        if not body_name or R.POOLED.match(body_name):
            continue
        for rx, area in R.COMMITTEE_RULES:
            if re.search(rx, body_name, re.I):
                if area not in voted:        # HEALTH and HUMAN SERVICES are one vote for health_human, not two
                    voted.add(area)
                    votes[area] += 1
                    basis.append("committee")
                break
    return votes, basis


def pick(votes, order):
    if not votes:
        return "other", "", 0
    ranked = sorted(votes, key=lambda a: (-votes[a], order.index(a)))
    second = ranked[1] if len(ranked) > 1 and votes[ranked[1]] >= 2 else ""
    return ranked[0], second, votes[ranked[0]]


FIELDS = ["session_year", "bill_id", "area_id", "area2_id", "score", "basis"]


def area_order():
    with open(os.path.join(HERE, "shared_areas.csv"), newline="", encoding="utf-8") as fh:
        order = [r["area_id"] for r in csv.DictReader(fh)]
    used = {area for area, _ in R.TITLE_AREA.values()} | {x[1] for x in R.ACT_RULES} | {x[1] for x in R.TITLE_RULES} \
        | {x[1] for x in R.COMMITTEE_RULES} | {"ceremonial", "govt_ethics"}
    if used - set(order):
        raise SystemExit(f"rules.py uses areas missing from shared_areas.csv: {sorted(used - set(order))}")
    return order


def classify(bills_dir, order):
    """One row per bill record under bills_dir/<session_year>/, values as strings, in path order."""
    rows = []
    for path in sorted(glob.glob(os.path.join(bills_dir, "*", "*.toml"))):
        with open(path, "rb") as fh:
            b = tomllib.load(fh)
        votes, basis = votes_for(b)
        area, area2, score = pick(votes, order)
        rows.append({"session_year": str(b["session_year"]), "bill_id": b["bill_id"], "area_id": area,
                     "area2_id": area2, "score": str(score), "basis": ";".join(basis)})
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--bills", default=os.path.join(HERE, "..", "bills"))
    ap.add_argument("--out", default=os.path.join(HERE, "bill_areas.csv"))
    a = ap.parse_args(argv)
    order = area_order()
    rows = classify(a.bills, order)
    if not rows:
        raise SystemExit(f"no bill records found under {a.bills}")
    with open(a.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    c = collections.Counter(r["area_id"] for r in rows)
    print(f"{len(rows)} bills -> {a.out}")
    for k in order:
        if c.get(k):
            print(f"  {k:<15}{c[k]:>6}")


if __name__ == "__main__":
    main()
