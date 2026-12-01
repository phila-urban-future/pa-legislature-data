"""Split import NDJSON into per-partition batches and list records to delete.

    python scripts/plan_load.py build/ndjson build/plan

gitsheets upserts get slower than linearly with batch size (in phl-council-data,
27K bills in one batch took ~10 min; a year at a time, ~3 min), so each sheet is
loaded one partition at a time. That rules out `upsert --delete-missing`,
which would treat every other partition as missing, so this script works out
deletions itself: record paths in HEAD's tree that the input no longer has.

Writes, per sheet:
    build/plan/<sheet>/<partition>.ndjson   one upsert batch each
    build/plan/<sheet>.delete               record paths to delete, one per line
"""
from __future__ import annotations

import collections
import json
import os
import subprocess
import sys

# sheet -> (root, extension, record -> (partition, record path))
SHEETS = {
    "members": ("members", "toml", lambda r: ("all", r["member_id"])),
    "bills": ("bills", "toml",
              lambda r: (r["session_year"], f'{r["session_year"]}/{r["bill_id"]}')),
    "districts": ("districts", "toml",
                  lambda r: (r["map"], f'{r["map"]}/{r["district_id"]}')),
    "committees": ("committees", "toml",
                   lambda r: (r["chamber"], f'{r["chamber"]}/{r["code"]}')),
    "memos": ("memos", "toml",
              lambda r: (r["session_year"], f'{r["session_year"]}/{r["memo_id"]}')),
    "leadership": ("leadership", "toml",
                   lambda r: (r["session_year"], f'{r["session_year"]}/{r["chamber"]}/{r["post_id"]}')),
}
# Sheets partitioned by session_year, which a `partitions` scope applies to.
SESSIONED = {"bills", "memos", "leadership"}


def committed_paths(root: str, ext: str) -> set[str]:
    out = subprocess.run(["git", "ls-tree", "-r", "--name-only", "HEAD", "--", root + "/"],
                         capture_output=True, text=True, check=True).stdout
    return {p[len(root) + 1:-len(ext) - 1] for p in out.split() if p.endswith("." + ext)}


def main(src: str, out: str, partitions: str = ""):
    """`partitions` (comma-separated, e.g. "2025") scopes the plan to those bill partitions: other sessions'
    records are neither loaded nor treated as deletions. It applies to the sheets in SESSIONED."""
    only = {x for x in partitions.split(",") if x}
    done = []
    for sheet, (root, ext, key) in SHEETS.items():
        if not os.path.exists(os.path.join(src, f"{sheet}.ndjson")):
            print(f"{sheet:20s} no input file, left as committed", file=sys.stderr)
            continue
        parts, seen = collections.defaultdict(list), set()
        with open(os.path.join(src, f"{sheet}.ndjson"), encoding="utf-8") as fh:
            for line in fh:
                rec = json.loads(line)
                part, path = key(rec)
                if only and sheet in SESSIONED and part not in only:
                    continue
                if path in seen:
                    sys.exit(f"{sheet}: two input records render to {path}")
                seen.add(path)
                parts[part].append(line)
        d = os.path.join(out, sheet)
        os.makedirs(d, exist_ok=True)
        for f in os.listdir(d):
            os.remove(os.path.join(d, f))
        for part, lines in parts.items():
            with open(os.path.join(d, f"{part}.ndjson"), "w", encoding="utf-8") as fh:
                fh.writelines(lines)
        committed = committed_paths(root, ext)
        if only and sheet in SESSIONED:
            committed = {c for c in committed if c.split("/")[0] in only}
        stale = sorted(committed - seen)
        with open(os.path.join(out, f"{sheet}.delete"), "w", encoding="utf-8") as fh:
            fh.writelines(p + "\n" for p in stale)
        print(f"{sheet:20s} {len(seen):>6,} records in {len(parts):>2} batches, "
              f"{len(stale):>4} to delete", file=sys.stderr)
        done.append(sheet)
    # Which sheets this plan covers. A stale plan directory from an earlier run must never be loaded.
    with open(os.path.join(out, "sheets.txt"), "w", encoding="utf-8") as fh:
        fh.write(" ".join(done) + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:4])
