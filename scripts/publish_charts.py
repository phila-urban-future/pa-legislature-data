#!/usr/bin/env python3
"""Publish chart-ready tables built from the bill records.

    python3 scripts/publish_charts.py            # write charts/*.csv
    python3 scripts/publish_charts.py --check    # exit 1 if charts/ is stale

The records in bills/ are one file per bill. A chart needs a table, so this
counts them and writes plain CSVs that the CPUF chart maker
(https://phila-urban-future.github.io/brand/chart.html) and anyone else can load.
The output has no timestamps, so a commit changes it only when the counts change.

charts/bills_by_year.csv: one row per combination of year, session, chamber,
kind and outcome, with the number of bills.

  year     calendar year of the bill's first action (when it was introduced or
           first referred). Bills with no dated action are left out.
  session  the session the bill belongs to, e.g. "2025-26"; the 2023-24
           special session is "2023-24 special".
  chamber  chamber of origin: house or senate.
  kind     bill or resolution.
  outcome  where the bill stands: passed, vetoed, died or pending. This is the
           final outcome, counted in the year the bill was introduced, not the
           year it passed.
  bills    how many.
"""
import argparse
import collections
import csv
import io
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "charts"
HEADER = ["year", "session", "chamber", "kind", "outcome", "bills"]


def session_label(session_year, special_session):
    start = int(session_year)
    label = f"{start}-{(start + 1) % 100:02d}"
    return f"{label} special" if special_session else label


def row_key(record):
    """The (year, session, chamber, kind, outcome) cell a bill record counts in, or None if it has no dated action."""
    dates = [a["date"] for a in record.get("actions", []) if a.get("date")]
    if not dates:
        return None
    kind = "resolution" if "Resolution" in record["type"] else "bill"
    return (str(min(dates))[:4], session_label(record["session_year"], record.get("special_session")),
            record["chamber"], kind, record["outcome"])


def count(records):
    counts, undated = collections.Counter(), 0
    for r in records:
        k = row_key(r)
        if k is None:
            undated += 1
        else:
            counts[k] += 1
    return counts, undated


def bills_by_year_csv(counts):
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(HEADER)
    for k in sorted(counts):
        w.writerow(list(k) + [counts[k]])
    return out.getvalue()


def read_records(root=ROOT):
    for p in sorted((root / "bills").glob("*/*.toml")):
        with open(p, "rb") as f:
            yield tomllib.load(f)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="exit 1 if the files in charts/ are out of date")
    args = ap.parse_args(argv)
    counts, undated = count(read_records())
    text = bills_by_year_csv(counts)
    target = OUT / "bills_by_year.csv"
    total = sum(counts.values())
    if args.check:
        if not target.exists() or target.read_text() != text:
            print("charts/bills_by_year.csv is out of date; run scripts/publish_charts.py", file=sys.stderr)
            return 1
        print(f"charts/ is current ({total} bills counted, {undated} undated left out)")
        return 0
    OUT.mkdir(exist_ok=True)
    target.write_text(text)
    print(f"wrote {target.relative_to(ROOT)}: {len(counts)} rows, {total} bills counted, {undated} with no dated action left out")
    return 0


if __name__ == "__main__":
    sys.exit(main())
