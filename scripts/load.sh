#!/usr/bin/env bash
# Load import_palegis.py's NDJSON into gitsheets.
#
#   scripts/load.sh build/ndjson ["palegis import 2026-11-12"]
#
# Each sheet loads one partition (year) per upsert: a commit for each year
# whose records changed and nothing for the rest. Records the export no
# longer has are then deleted in one commit per sheet. If a sheet would lose
# more than MAX_DELETES records (default 25) the load stops before touching
# anything: a short export is far likelier to be a broken harvest than a
# real mass deletion.
#
# An invalid record aborts its own batch (no commit) and stops the load.
# Batches already committed stay, and each of them is valid on its own. Fix
# the record and re-run: unchanged batches are no-ops.
set -euo pipefail
src=${1:?usage: load.sh <ndjson-dir> [message]}
msg=${2:-"palegis import $(date -u +%Y-%m-%d)"}
max=${MAX_DELETES:-25}
axi="npx -y gitsheets-axi@2.11.0"
plan=build/plan
sheets="members bills districts committees memos leadership"

# PARTITIONS="2025" loads only that session's bills (and leaves the others, and their deletes, alone).
python3 "$(dirname "$0")/plan_load.py" "$src" "$plan" "${PARTITIONS:-}"
sheets=$(cat "$plan/sheets.txt")   # only the sheets this import produced; the rest stay as committed
for sheet in $sheets; do
  n=$(wc -l < "$plan/$sheet.delete" | tr -d ' ')
  lim=$max
  [ "$sheet" = members ] && lim=0   # a member_id is permanent: a member record is never deleted by a load
  if [ "$n" -gt "$lim" ]; then
    head -30 "$plan/$sheet.delete"
    echo "$sheet: would delete $n records (> $lim), stopping before any write" >&2
    exit 1
  fi
done

for sheet in $sheets; do
  for batch in "$plan/$sheet"/*.ndjson; do
    part=$(basename "$batch" .ndjson)
    label=$sheet; [ "$part" = all ] || label="$sheet $part"
    # `|| true`: an invalid record makes axi exit non-zero, and set -e would
    # then stop the load without printing why.
    out=$($axi upsert "$sheet" --message "$label: $msg" < "$batch" 2>&1) || true
    if ! grep -qE '^result: (committed|no-op)' <<<"$out"; then
      echo "$out" | head -30; echo "$label: upsert failed, stopping" >&2; exit 1
    fi
    if grep -q '^result: committed' <<<"$out"; then
      echo "$label: $(grep -E '^upserted:' <<<"$out")"
    fi
  done
  if [ -s "$plan/$sheet.delete" ]; then
    $axi delete "$sheet" --stdin --message "$sheet: remove records gone from the import, $msg" \
      < "$plan/$sheet.delete" | grep -E '^(result|deleted)'
  fi
done

# gitsheets commits to the branch ref, not the working tree. Put the record
# files on disk, touching only the sheets' own folders so local edits to
# anything else survive.
# shellcheck disable=SC2086
git checkout HEAD -- $sheets
