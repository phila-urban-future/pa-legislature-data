# How to organize this repo so it matches phl-council-data

This is the build guide for `pa-legislature-data`.

The goal: anyone who can read
[`phl-council-data`](https://github.com/phila-urban-future/phl-council-data)
can read this repository without learning anything new. The same analysis
scripts and downstream apps should work on both, after at most a filter on
`chamber`.

The guide has three kinds of statements:

- **Decided:** settled by CPUF. Follow these.
- **Match:** conventions that `phl-council-data` already uses. Copy them unless
  PA genuinely differs.
- **Proposal:** a starting point. Change it if the data argues otherwise, and
  update this document when you do.

Before starting, read these files in `phl-council-data`:

- `README.md`
- `.gitsheets/bills.toml`
- `.gitsheets/members.toml`
- `scripts/build_csv.py`
- `docs/DATA_NOTES.md`

The harvester history is on the `import-harvester` branch, PR #1.

**For worked examples, see [`examples/`](../examples).** It holds 41 real
bills (the housing and transportation bills CPUF projects already track),
their 263 sponsors and voters, and all 253 House and Senate districts, all
built in the shape this guide proposes. Its README lists what the examples
get wrong.

---

## 1. Decided

- **One repository per jurisdiction, holding both the harvester and the
  data.** The harvester code lives here under `harvester/`. There is no
  separate `pa-legislature-harvester`.
- **Copy shared code; don't share it.** Copy `build_csv.py`, `load.py`,
  `check.sh` and the rest from `phl-council-data` and adapt them. A shared
  toolkit repo may come later. Don't build one now.
- **Events are a list inside each bill record.** Actions and roll calls are
  nested in the bill's own file, so when a bill moves, the diff touches
  exactly one file. Don't create a separate actions or votes sheet.
- **Raw caches go in release tarballs, not git.** Downloaded XML, HTML and
  PDFs are attached to GitHub releases, not committed.
- **Load with the gitsheets Python binding** (`gitsheets==0.8.0`, as in
  `phl-council-data`'s `scripts/load.py`). It writes the same bytes as
  `gitsheets-axi` and is about 8× faster. `check.sh` can stay on
  `gitsheets-axi@2.11.0`.
- **Code and data will be public.** Write everything as if it already were.
  - No product plans, pricing, partner names or personal notes in commits,
    issues or docs.
  - No credentials.
  - Requests identify as CPUF, never as BPN or a personal project.

## 2. Match: conventions to copy from phl-council-data

### Storage

- Each top-level data folder is a sheet with a `.gitsheets/<sheet>.toml`.
  Every sheet has:
  - a comment header explaining what one record is;
  - a `path` template;
  - a JSON Schema with `additionalProperties = false`;
  - a `description` on any field that isn't self-explanatory.
- Partition big sheets by year (`bills/2025/...`), so that loads and checks
  run one partition at a time.
- Nested arrays get a deterministic sort in `[gitsheet.fields.<name>]`,
  usually `sort = ['seq']`. A reload of unchanged data must produce zero
  diff.
- Dates are ISO `YYYY-MM-DD`. Timestamps are UTC with a `_utc` suffix.
  - palegis prints `01/08/25` and `Jan. 8, 2025`. Normalize both.
  - Keep the original printed action text in a separate field.
- Every record carries a `url` back to its page on palegis.us.

### Identity

- **Never join on display names.** Every sponsor, vote and participant
  refers to a stable `member_id` from `members/`.
- palegis prints sponsors as surnames (`WATRO`, `M. MACKENZIE`) with
  `party`, `body` and `districtNumber` attributes. Resolve each one to a
  `member_id` by (chamber, district, date), not by name.
- Keep the printed name next to the ID, as `phl-council-data` keeps
  `legistar_name`. Here the field is `palegis_name`.

### Field names

Where a field means the same thing, use the same name: `title`, `type`,
`status`, `outcome`, `url`, `prime_sponsor`, `sponsors[]`, `actions[]` and
`roll_calls[]`. The table under "Bill records" below maps each field.

### Loading and checks

`load.py` and `check.sh` run one partition at a time, and a load **stops
before writing anything** if a sheet would lose more than 25 records. A
short export is far likelier to be a broken harvest than a real mass
deletion.

CI (`.github/workflows/check.yml`) checks three things on every push and PR:

- every record is valid and canonical;
- the CSVs build;
- the analysis scripts run.

Put workflows at the repository root in `.github/workflows/`. Workflows in
a subfolder don't run.

### CSVs

`scripts/build_csv.py` (Python 3.11+, standard library only) writes long
tables to `csv/`. The tables are git-ignored and attached to each release.

- Use the **same file names and the same leading columns** as
  `phl-council-data`: `legislation.csv`, `sponsors.csv`, `votes.csv`,
  `actions.csv` and `members.csv`.
- Append PA-only columns such as `chamber` and `session` **after** the
  shared ones.
- If a Philly column has no PA equivalent, keep it and leave it blank.

That way an analysis written against the Philly CSVs runs on PA unchanged.

### Repo hygiene

Copy these files from `phl-council-data` and edit the names:

- `LICENSE` (Apache 2.0, for code)
- `LICENSE-DATA` (CC BY 4.0, for data)
- `CITATION.cff`
- `.gitignore`: `build/`, `csv/`, `node_modules/`, `__pycache__/`

Also start a `docs/DATA_NOTES.md` for caveats that should travel with the
data.

## 3. Sources on palegis.us

| Source | What it gives | Notes |
|---|---|---|
| Bill History export, `https://www.palegis.us/data/file?documentType=BillHistoryData&session=2025_0` | Every bill in a session: type, short title, sponsors (with party, chamber and district), printer's-number history with PDF links, full action history, amendments, co-sponsorship memo link | A zip containing one XML file. The 2025–26 regular session had 5,280 bills on 2026-11-12. Sessions go back to 1969, and special sessions are `_1`, `_2` and so on. Refreshed hourly on weekdays. **This is the backbone.** |
| (Bill History export, continued) | | The 2023-24 export spells the sponsor attribute `distictNumber`, where later exports use `districtNumber`. Accept both, and expect other quirks in older sessions. |
| House and Senate RSS feeds (see `/data`) | Recent activity | Optional, as a cheap "did anything change" check between full pulls. |
| Floor roll calls, `/{house\|senate}/roll-calls/summary?sessYr=2025&sessInd=0&rcNum=N` | Each member's vote | **The XML has only the tally** (`(203-0)`), not who voted how. Per-member votes come from these pages. |
| Committee roll calls, `/{chamber}/committees/roll-call-votes/vote-list/vote-summary?committeecode=X&rollcallid=Y&sessYr=Z&sessInd=0` | Committee votes | Unlike in Philly, PA committee votes are recorded per member. |
| Member directories, `/{house\|senate}/members` | Roster with bio ID, party, district | The bio ID in `/members/bio/<id>` is palegis's stable key for a person. |

`~/projects/pa-housing-votes/pipeline/scripts/` (Jon's machine) already has
working parsers for roll calls (`fetch_rollcall.py`) and rosters
(`fetch_roster.py`). Ask Jon for them rather than starting from scratch.

palegis rejects requests without a browser-style User-Agent. Requests still
need to be polite:

- Throttle them.
- Cache everything you download.
- Only re-fetch roll calls you don't already have. Roll calls never change
  once recorded.

## 4. Proposal: sheets and fields

### `bills/` (one file per bill or resolution)

Proposed path: `bills/${{ session }}/${{ bill_id }}`, for example
`bills/2025-0/hb17.toml`.

- `session` is `<start year>-<special session number>`: `2025-0` for the
  regular session, `2025-1` for the first special session.
  - Bill numbers restart every session, so the session is the partition, as
    the year is in Philly.
  - The folder name differs from Philly's plain year. That's deliberate: a
    plain year would put the regular session and special sessions in one
    folder.
- `bill_id` is the chamber, type and number in lowercase, without zero
  padding (`hb17`, `sr211`). This matches palegis's own URLs
  (`/legislation/bills/2025/hb17`).
- Also keep palegis's full ID (`20250HB0017`) in a `palegis_id` field.

| PA field | Philly equivalent | Notes |
|---|---|---|
| `bill_id`, `session`, `palegis_id` | `file_number`, `file_year` | Together, the key. |
| `chamber` | none | `house` or `senate`, the chamber of origin. |
| `type` | `type` | `House Bill`, `Senate Bill`, `House Resolution` or `Senate Resolution`. |
| `title` | `title` | From `shortTitle`. |
| `status`, `outcome` | `status`, `outcome` | **The most important pair to get consistent.** Use the same `outcome` vocabulary as Philly (for example `died`), and add a value only when PA truly needs one, such as `vetoed` or `signed_act`. `status` keeps palegis's own wording. |
| `act_number`, `act_year` | none | When the bill became law. |
| `prime_sponsor` | `prime_sponsor` | `member_id`. |
| `sponsors[]` | `sponsors[]` | `{member_id, palegis_name, role: prime\|co, seq}`. `seq` 0 is the prime sponsor, as in Philly. |
| `printers_numbers[]` | none | `{seq, pn, pdf_url}`. PA bills are re-printed as they're amended. |
| `actions[]` | `actions[]` | `{seq, date, chamber, body, action, result, tally, pn, full_action}`. `body` is the committee, or the chamber for floor actions. |
| `roll_calls[]` | `roll_calls[]` | `{date, chamber, kind: floor\|committee, committee, rc_number, tally, url, votes: {member_id: vote}, palegis_names}`. |
| `amendments[]` | none | From the XML. |
| `cosponsorship_memo_url` | none | |
| `url` | `url` | The palegis bill page. |
| `work_kind` | `work_kind` | Optional at first. Philly's classifier doesn't transfer, and PA needs its own rules. If you leave it out, also leave it out of `required`. |

**Vote values.** Philly uses `Ayes`, `Nays`, `Absent`, `Abstain`, `Present`
and `Excused`. palegis prints `Yea`, `Nay` and some form of leave or not
voting.

- Map PA votes to Philly's words where the meaning matches: Yea → `Ayes`,
  Nay → `Nays`.
- Record every PA code that has no equivalent in `docs/DATA_NOTES.md`
  instead of forcing it.
- Shared names keep `votes.csv` comparable across both jurisdictions.

### `members/` (one file per legislator)

Proposed path: `members/${{ member_id }}`.

- `member_id` follows Philly's pattern `^[a-z][a-z0-9_]*$`.
  - Use the surname, for example `argall`.
  - On a collision, add the first name, as in `green_bill` and
    `green_derek`.
  - Don't use palegis's hyphenated slugs (`david-g-argall`). They break the
    pattern.
- Store palegis's stable key as `palegis_bio_id`.
- People move between chambers. Make terms a list rather than Philly's text
  field: `terms[] = {chamber, district, map, party, start, end}`.
  - `map` names the district map in force, such as `2022`. With `chamber`
    and `district`, it joins a term to `districts/`.
  - The examples use `session` in place of `start` and `end`, because the
    sources they're built from have no dates.
- **No Council member and legislator should share a `member_id`.** The two
  repos are separate namespaces. Anyone joining across them should prefix
  the ID with the jurisdiction.

### `committees/` (proposal: one file per standing committee)

Proposed path: `committees/${{ chamber }}/${{ code }}`.

This sheet has no Philly equivalent. Philly committees are only names on
bills. palegis gives each committee a numeric code, and committee roll
calls need it. Fields:

- `chamber`
- `code`
- `name`
- `members[]` for each session: `{session, member_id, role}`

### `districts/` (proposal: one file per district per map)

Proposed path: `districts/${{ map }}/${{ chamber }}/${{ district }}`, for
example `districts/2022/house/182.toml`.

- **The map is part of the key.** Districts are redrawn after every census,
  so House District 182 under the 2012 map is a different place from HD-182
  under the 2022 map.
- **Fields:**
  - `land_area_sq_mi`;
  - `top_counties[]` and `top_municipalities[]`, each with a population
    share;
  - `overlapping_districts[]`: the Senate districts that cover a House
    district, or the reverse;
  - Census `facts`, with a `facts_source` saying which survey and year.
- **Shapes stay out of TOML.** They're kept as one GeoJSON file per chamber
  per map, with `map`, `chamber` and `district` on each feature.

This sheet has no Philly equivalent yet. Philly's councilmanic districts
would fit the same shape.

- **Population needs care.** Split municipal figures among districts by
  census-block population, never by land area. Inside cities, land area is
  badly wrong: PA Housing Votes' first build put Philadelphia's House
  districts between 18k and 168k people.
  - Its build now splits by 2020 blocks, and the examples use it.
  - A sanity check is cheap. Districts are drawn to near-equal population,
    so any House district far from about 64k means a bug.

### Later

- **Bill text.** Philly's `bill_text/` is markdown of enacted bills. PA bill
  text is a PDF per printer's number. Start with links only (the
  `printers_numbers[].pdf_url` field above). Extracting text is a separate
  project.
- **Meetings and agendas.** Philly's `meetings/` comes from an hourly
  calendar watch. PA session days and committee schedules are a separate
  project too.

## 5. Suggested order

1. Copy the hygiene files and the `scripts/` skeleton from
   `phl-council-data`. Set up CI.
2. Write `.gitsheets/bills.toml` and `.gitsheets/members.toml` from section 4.
3. Harvest the Bill History export for 2025-0 only. Build `members/` from
   the sponsor attributes plus the member directories. Load. Check that a
   second load makes zero commits.
4. Add floor roll calls for 2025-0, then committee roll calls.
5. Adapt `build_csv.py` so its CSV columns match Philly's.
6. Backfill earlier sessions. Build a scheduled refresh for the current
   session: daily is plenty, and on session days it could run more often.
7. Write `docs/DATA_NOTES.md`, then fill in the README's counts and
   instructions the way `phl-council-data`'s README does.

## Open questions (answer them here as you decide)

- How far back to backfill? The XML goes to 1969, but members and roll calls
  get harder before roughly 2007.
- Final `outcome` vocabulary across both repos, coordinated with
  `phl-council-data`.
- Whether to keep palegis's full action text (`full_action`) or rebuild it
  from verb, committee and date.
- Refresh cadence, and whether RSS is worth using as the trigger.
