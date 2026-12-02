"""Load import_palegis.py's NDJSON into the gitsheets sheets.

    python scripts/load.py build/ndjson [--message "palegis import 2026-12-01"] [--partitions 2025]

Uses the gitsheets Python binding (the same Rust engine as gitsheets-axi, so
the files it writes are byte-identical). Copied from phl-council-data's loader
and adapted: this repository's sheets, loading one session at a time, and
member records that a load never deletes.

Two passes:

1. Plan, writing nothing. Every record is validated and compared with what
   is committed, and records the export no longer has are listed for
   deletion. The load stops here if any record is invalid, if two records
   render to the same path, or if a sheet would lose more than --max-deletes
   records (default 25): a short export is far likelier to be a broken
   harvest than a real mass deletion.
2. Write. One commit per sheet that changed, with its upserts and deletions
   together, on the branch that is checked out. Sheets with no changes get no
   commit.

gitsheets commits to the branch ref, not the working tree, so the sheets'
folders are then restored from the new HEAD. Nothing outside them is touched.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import time
import tomllib

import gitsheets

SHEETS = ["members", "bills", "districts", "committees", "memos", "leadership"]
# Sheets partitioned by session_year; --partitions scopes these and leaves the rest whole.
SESSIONED = {"bills", "memos", "leadership"}
# A member_id is permanent, so a load never deletes a member record. These sheets are add-and-update only: a
# record the import does not have (a refresh that covers one session sees only that session's members) is
# kept, not deleted and not an error.
NEVER_DELETE = {"members"}


def deletions(sheet: str, delete: list[str], max_deletes: int):
    """(paths to delete, problem or None). An add-only sheet deletes nothing; others stop past the limit."""
    if sheet in NEVER_DELETE:
        return [], None
    if len(delete) > max_deletes:
        return delete, f"would remove {len(delete)} records (> {max_deletes})"
    return delete, None
MAX_ISSUES = 20


class _Discard(Exception):
    """Raised inside a transaction to throw it away."""


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def sheet_root(sheet: str) -> str:
    with open(f".gitsheets/{sheet}.toml", "rb") as fh:
        return tomllib.load(fh)["gitsheet"]["root"]


def committed(root: str) -> dict[str, str]:
    """Record path (no extension) -> blob hash, for every record in HEAD."""
    out = {}
    for line in git("ls-tree", "-r", "HEAD", "--", root + "/").splitlines():
        meta, path = line.split("\t", 1)
        out[os.path.splitext(path[len(root) + 1:])[0]] = meta.split()[2]
    return out


def read(src: str, sheet: str) -> list[dict]:
    with open(os.path.join(src, f"{sheet}.ndjson"), encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def scope(sheet: str, records: list[dict], have: dict, partitions: set[str]):
    """Restrict a sessioned sheet to the given partitions (session years). Records of other sessions are neither
    loaded nor candidates for deletion, so sessions can be loaded one at a time. Other sheets pass through."""
    if not partitions or sheet not in SESSIONED:
        return records, have
    return ([r for r in records if r["session_year"] in partitions],
            {path: h for path, h in have.items() if path.split("/")[0] in partitions})


def plan(repo, sheet: str, records: list[dict], have: dict) -> dict:
    """Validate and diff one sheet without writing. Returns the plan. `have` is what HEAD holds."""
    seen: dict[str, int] = {}
    added = changed = 0
    issues = []
    try:
        with gitsheets.transact(repo, "plan", int(time.time())) as tx:
            tx.open_sheet(sheet, f".gitsheets/{sheet}.toml")
            for i, rec in enumerate(records):
                try:
                    w = tx.will_change(sheet, rec)
                except gitsheets.GitsheetsError as e:
                    for issue in getattr(e, "issues", None) or [{"path": [], "message": str(e)}]:
                        where = ".".join(map(str, issue["path"])) or "(record)"
                        issues.append(f"line {i + 1}: {where}: {issue['message']}")
                    continue
                path = w["path"]
                if path in seen:
                    issues.append(f"line {i + 1}: renders to {path}, same as line {seen[path] + 1}")
                    continue
                seen[path] = i
                if w["current_blob_hash"] is None:
                    added += 1
                elif w["changed"]:
                    changed += 1
            raise _Discard
    except _Discard:
        pass
    return {"added": added, "changed": changed,
            "delete": sorted(set(have) - set(seen)), "issues": issues}


def write(repo, sheet: str, records: list[dict], p: dict, message: str) -> str | None:
    body = f"{p['added']} added, {p['changed']} updated, {len(p['delete'])} removed"
    with gitsheets.transact(repo, f"{sheet}: {message}\n\n{body}", int(time.time())) as tx:
        tx.open_sheet(sheet, f".gitsheets/{sheet}.toml")
        for rec in records:
            tx.upsert(sheet, rec)
        for path in p["delete"]:
            tx.delete(sheet, path)
    return tx.result["commit_hash"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("src", help="directory of <sheet>.ndjson files")
    ap.add_argument("--message", default=f"palegis import {dt.date.today().isoformat()}")
    ap.add_argument("--max-deletes", type=int, default=int(os.environ.get("MAX_DELETES", 25)))
    ap.add_argument("--dry-run", action="store_true", help="plan and report, write nothing")
    ap.add_argument("--partitions", default=os.environ.get("PARTITIONS", ""),
                    help='comma-separated session years to load, e.g. "2025"; the others are left alone')
    args = ap.parse_args()

    os.chdir(git("rev-parse", "--show-toplevel").strip())
    # Commit to the checked-out branch, not a configured default branch.
    repo = gitsheets.resolve_binding(".", branch=False)

    parts = {x.strip() for x in args.partitions.split(",") if x.strip()}
    # Only the sheets this import produced; the rest stay as committed.
    sheets = [s for s in SHEETS if os.path.exists(os.path.join(args.src, f"{s}.ndjson"))]
    data, plans, ok = {}, {}, True
    for sheet in sheets:
        data[sheet], have = scope(sheet, read(args.src, sheet), committed(sheet_root(sheet)), parts)
        p = plans[sheet] = plan(repo, sheet, data[sheet], have)
        print(f"{sheet:20s} {len(data[sheet]):>6,} records: {p['added']} added, "
              f"{p['changed']} updated, {len(p['delete'])} to remove")
        if p["issues"]:
            ok = False
            print(f"{sheet}: {len(p['issues'])} problem(s)", file=sys.stderr)
            for line in p["issues"][:MAX_ISSUES]:
                print(f"  {line}", file=sys.stderr)
        gone, problem = deletions(sheet, p["delete"], args.max_deletes)
        if sheet in NEVER_DELETE and p["delete"]:
            print(f"{sheet}: {len(p['delete'])} committed records are not in this import; kept", file=sys.stderr)
        if problem:
            ok = False
            print(f"{sheet}: {problem}:", file=sys.stderr)
            for path in p["delete"][:30]:
                print(f"  {path}", file=sys.stderr)
        p["delete"] = gone
        if parts and sheet == "bills" and not data[sheet]:
            ok = False
            print(f"bills: --partitions {sorted(parts)} matches no record in the import", file=sys.stderr)
    if not ok:
        print("stopping before any write", file=sys.stderr)
        return 1
    if args.dry_run:
        return 0

    touched = []
    for sheet in sheets:
        p = plans[sheet]
        if not (p["added"] or p["changed"] or p["delete"]):
            continue
        commit = write(repo, sheet, data[sheet], p, args.message)
        if commit:
            touched.append(sheet_root(sheet))
            print(f"{sheet}: committed {commit[:10]}")
    if touched:
        git("restore", "--source=HEAD", "--staged", "--worktree", "--", *touched)
    else:
        print("no changes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
