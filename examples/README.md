# Example records

These records show the layout proposed in
[`docs/ORGANIZATION.md`](../docs/ORGANIZATION.md), built from data CPUF's
projects already had. Use them to look at real records, test parsers and
argue about field names.

They are **not** the published dataset:

- They aren't in a gitsheets store yet.
- They cover hand-picked bills, not whole sessions.
- They were built once, on 2026-11-12, and won't be refreshed.

When the real harvester fills `bills/`, `members/` and `districts/` at the
repository root, this folder can be deleted.

## What's here

| Path | Count | Built from |
|---|---:|---|
| `bills/<session>/<bill_id>.toml` | 41 | palegis Bill History exports, 2023-0 and 2025-0 |
| `bills/...` `[[roll_calls]]` | 43 roll calls | member-by-member votes parsed by PA Housing Votes, plus Transit Forward Philly's transportation votes |
| `members/<member_id>.toml` | 263 | everyone who sponsored or voted on one of those bills |
| `districts/2022/<chamber>/<district>.toml` | 203 House, 50 Senate | PA Housing Votes' district build (Census TIGER 2024, ACS 2023 5-year) |
| `districts/2022/{house,senate}.geojson` | | district shapes, keyed by `map`, `chamber` and `district` |
| `bills.csv` | 41 rows | which list each bill came from, with its outcome and roll-call count |
| `build_examples.py` | | the script that made all of the above |

### The bills

- **Housing (26):** every bill and resolution tracked by
  [PA Housing Votes](https://github.com/jongeeting/pa-housing-votes). Four
  are from 2023-24 and 22 from 2025-26. Its three co-sponsorship memos
  aren't bills yet, so they're left out.
- **Transportation (15):** the bills in
  [Transit Forward Philly](https://github.com/transit-forward-philly/data)'s
  2027–28 transportation priorities. Fourteen are from 2025-26, plus SB 121
  from 2023-24.

`bills.csv` lists each bill with the short label its project uses. Those
labels and lists are the projects' own curation. They aren't palegis data,
so they stay out of the bill records.

## How the pieces join

```
bills/2025-0/hb2186.toml
  sponsors[].member_id, roll_calls[].votes{member_id: vote}
        │
        ▼
members/inglis.toml
  terms[] = {chamber, district, map, party, session}
        │  (map, chamber, district)
        ▼
districts/2022/house/38.toml  +  districts/2022/house.geojson
```

A district number means a different place after each redistricting, so the
map year is part of the key. Sessions from 2023-0 on use the 2022 map.

## Known problems in these examples

- **Members are matched against a single roster snapshot** (2025–26, from
  Transit Forward Philly). Twelve people who left before that snapshot are
  kept by the name palegis printed. Each has a `note` saying so. Their
  terms list the sessions they were seen in, not start and end dates.
- **Committee roll calls have no date.** The roll-call pages don't show one
  inline. Committees are identified by palegis's numeric `committee_code`,
  with no name yet.
- **Vote values:**
  - Yea and Nay map to Philly's `Ayes` and `Nays`.
  - palegis's "not voting" is kept as `Not voting`, a value Philly doesn't
    have.
  - One SB 121 roll call left a senator's vote blank. It's skipped, with a
    `note` on the roll call.
- **District population is split from municipal totals.** Each
  municipality's ACS population is divided among its districts by 2020
  Census block population. House districts come out between 60,214 and
  67,970 people.
  - An earlier build split by land area, which put Philadelphia's House
    districts between 18k and 168k. It was fixed on 2026-11-12, and
    `build_examples.py` now refuses a file that looks like the old build.
  - Population change exists only at the municipality level, so every
    district inside one city shows that city's rate.
  - `facts_source` on each record says where each figure comes from.
- **`status` is the last action's text, without its date.** It doesn't say
  which chamber the bill is in. `outcome` follows Philly's vocabulary:
  `passed`, `died` and `pending`. A 2025-26 bill that hasn't passed is
  `pending` until the session ends on 2026-11-30.
- **The 2023-24 Bill History export spells the sponsor attribute
  `distictNumber`,** where 2025-26 uses `districtNumber`. The harvester has
  to accept both.

## Rebuilding

The command and its inputs are in the docstring of `build_examples.py`. It
needs Python 3.11+ and nothing else. Two of the inputs are on Jon's machine:
the PA Housing Votes bill list and its parsed roll calls.
