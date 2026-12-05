# Pennsylvania General Assembly legislative record

Every bill and resolution in the Pennsylvania House and Senate from the
2015–16 session through 2025–26, about 31,500 in all, with:

- sponsors;
- printer's numbers;
- action histories;
- amendments;
- floor and committee roll calls with each member's vote, where loaded (see Coverage);
- a subject area for every bill, shared with Philadelphia's record.

The record also covers the legislators involved, every House and Senate
district, and the committees of both chambers. Each record is a plain-text
file you can read, diff and cite.

Published by the **Center for Philadelphia's Urban Future** as the companion
to [`phl-council-data`](https://github.com/phila-urban-future/phl-council-data)
(Philadelphia City Council). The two repositories share a layout, field
names and conventions. The data comes from
[palegis.us](https://www.palegis.us/data).

## Coverage

- **Bills:** every regular session from 2015–16 through 2025–26, plus the
  2023–24 special session. 2025–26 is as of November 30, 2026, when that
  session ended. Daily updates for 2027–28 are not built yet.
- **Votes:** each bill's action history includes the tally of every floor
  and committee vote. **Member-by-member roll calls are being loaded from
  palegis by `harvester/rollcalls.py`, 2025–26 first, then each earlier
  session.** Until a session is loaded, most of its votes are tallies only.
- **Members:** everyone who sponsored or voted on a bill here, plus all 253
  members seated for 2027–28.

[`docs/DATA_NOTES.md`](docs/DATA_NOTES.md) has the details.

## What's here

| Folder | One file per | Count |
|---|---|---:|
| [`bills/`](bills) `<session_year>/<bill_id>.toml` | bill or resolution, with its sponsors, printer's numbers, actions, amendments and roll calls | 31,506 |
| [`members/`](members) `<member_id>.toml` | legislator, with their seats | 530 |
| [`districts/`](districts) `<map>/<district_id>.toml` | House or Senate district under the 2022 map, with population, counties, municipalities and Census facts | 253 |
| [`district_shapes/`](district_shapes) `<map>/<chamber>.geojson` | district boundaries, one file per chamber | 2 |
| [`committees/`](committees) `<chamber>/<code>.toml` | House or Senate committee, with its name and palegis page in each session, 2023-24 and 2025-26 | 56 |
| [`memos/`](memos) `<session_year>/<memo_id>.toml` | co-sponsorship memo, with its text, when it circulated, its sponsors and the bill it became | 554 |
| [`leadership/`](leadership) `<session_year>/<chamber>/<post_id>.toml` | caucus leadership post for a session, with its holder, status and source | 34 |
| [`charts/`](charts) `bills_by_year.csv` | chart-ready counts of bills by year, session, chamber, kind and outcome, rebuilt daily by [`scripts/publish_charts.py`](scripts/publish_charts.py). [`catalog.json`](charts/catalog.json) describes each table. The [CPUF chart maker](https://phila-urban-future.github.io/brand/chart.html) reads them | 112 rows |
| [`taxonomy/bill_areas.csv`](taxonomy) | one row per bill: its subject area, built by published rules (see [`taxonomy/README.md`](taxonomy/README.md)) | 31,506 |

The records are a [gitsheets](https://github.com/JarvusInnovations/gitsheets)
store. Each folder is a *sheet* declared in [`.gitsheets/`](.gitsheets),
with a JSON Schema that every write is validated against. So
`git log bills/2025/hb2186.toml` is that bill's history.

Bill IDs follow palegis's URLs: `bills/2025/hb2186.toml` is
[palegis.us/legislation/bills/2025/hb2186](https://www.palegis.us/legislation/bills/2025/hb2186).
`2025` is the year the 2025–26 session began.

### Member IDs

- Every sponsor and vote refers to a stable `member_id` from `members/`,
  not to a name.
- palegis prints sponsors by surname (`M. MACKENZIE`) and roll calls by
  full name. Two senators are named Ward (`ward_judy` and `ward_kim`).
- Joining on display names silently merges or splits people.
- Each member's `terms` give the chamber and district held in each session.
  `(map, chamber, district)` joins to `districts/`.

## Querying

```bash
npx -y gitsheets-axi read bills 2025/hb2186
npx -y gitsheets-axi query bills --filter session_year=2025 --filter outcome=passed
npx -y gitsheets-axi read districts 2022/house-182
npx -y gitsheets-axi read committees house/65
```

To browse the records, see the site at
[phila-urban-future.github.io/pa-legislature-data](https://phila-urban-future.github.io/pa-legislature-data/).
It has a page for every bill, member and district, and maps of each roll
call and sponsor list. It's built from this repository by [`site/`](site).

Read [`docs/DATA_NOTES.md`](docs/DATA_NOTES.md) before drawing conclusions.
It says what is and isn't covered yet.

## How it's built

[`scripts/import_palegis.py`](scripts/import_palegis.py) reads the palegis
Bill History export and writes one JSON record per bill, member and
district. Its other inputs are:

- with `--all`, every bill in the exports (how the store is built now), or the subset in `scripts/bill_list.csv`;
- roll calls and districts collected earlier by
  [PA Housing Votes](https://github.com/jongeeting/pa-housing-votes) and
  [Transit Forward Philly](https://github.com/transit-forward-philly/data).

[`scripts/import_committees.py`](scripts/import_committees.py) reads
palegis's House and Senate committee list pages for the sessions it is
given and writes one JSON record per committee.

Three more scripts feed the newer sheets:

- [`harvester/memos.py`](harvester/memos.py) fetches each chamber's
  co-sponsorship memos from palegis and writes the `memos` records.
- [`harvester/roster.py`](harvester/roster.py) fetches a session's seated
  members from palegis, with their bio IDs. `import_palegis.py --seated`
  takes it, so new members get a term before they sponsor anything.
- [`scripts/import_leadership.py`](scripts/import_leadership.py) builds
  `leadership` from Transit Forward Philly's compilation of announced
  caucus posts. palegis's officer pages don't change for a new session
  until the January organizing votes.

[`scripts/load.py`](scripts/load.py) loads the records with the
[gitsheets](https://github.com/JarvusInnovations/gitsheets) Python binding
(`pip install -r requirements.txt`), one commit per sheet that changed, or one
session at a time with `--partitions`. A load never deletes a member and stops
before writing anything if another sheet would lose more than 25 records. CI runs
[`scripts/check.sh`](scripts/check.sh) on every push, which checks that
every record validates and is in canonical form.

## License

- **Data** (`bills/`, `members/`, `districts/`, `district_shapes/`,
  `committees/`, `memos/`, `leadership/`, `taxonomy/bill_areas.csv`) is
  licensed under [Creative Commons Attribution 4.0](LICENSE-DATA) (CC BY
  4.0). Credit *"Center for Philadelphia's Urban Future, Pennsylvania
  General Assembly legislative record"* and link to this repository.
- **Code** (`scripts/`, `harvester/`, `taxonomy/*.py`, `site/`, `.gitsheets/`) is licensed under the
  [Apache License 2.0](LICENSE).

The license covers what this project adds: the compilation, cleaning,
record structure, member identifiers and district facts. It doesn't claim
the underlying public records. The text of legislation and the official
record of the General Assembly's actions are government records, which you
may use however the law allows.
