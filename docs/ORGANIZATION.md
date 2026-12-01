# How this repo is organized, and how to grow it

This is the working guide for `pa-legislature-data`.

The goal: anyone who can read
[`phl-council-data`](https://github.com/phila-urban-future/phl-council-data)
can read this repository without learning anything new. The same analysis
scripts and downstream apps should work on both, after at most a filter on
`chamber`.

The store is seeded with 41 bills (see "What's built"). The job now is to
grow it from those bills to whole sessions, harvested straight from
palegis.us.

Before changing anything, read these files in `phl-council-data`:

- `README.md`
- `.gitsheets/bills.toml`
- `.gitsheets/members.toml`
- `scripts/build_csv.py`
- `docs/DATA_NOTES.md`

The harvester history is on the `import-harvester` branch, PR #1.

---

## 1. Decided

- **One repository per jurisdiction, holding both the harvester and the
  data.** Harvester code lives here under `harvester/` when it's written.
  There is no separate `pa-legislature-harvester`.
- **Copy shared code; don't share it.** Copy `build_csv.py`, `load.py`,
  `check.sh` and the rest from `phl-council-data` and adapt them. A shared
  toolkit repo may come later. Don't build one now.
- **Events are a list inside each bill record.** Actions and roll calls are
  nested in the bill's own file, so when a bill moves, the diff touches
  exactly one file. Don't create a separate actions or votes sheet.
- **Raw legislative data only, for now.** Records hold what palegis
  publishes, normalized. There are no CPUF tags, topics, plain-language
  titles or commentary.
  - Which bills are in the store isn't a judgment either. The seed list is
    temporary, and the full-session harvest replaces it.
- **Raw caches go in release tarballs, not git.** Downloaded XML, HTML and
  PDFs are attached to GitHub releases, not committed.
- **Load with the gitsheets Python binding** (`gitsheets==0.8.0`): `scripts/load.py`,
  copied from `phl-council-data` and adapted. It writes the same bytes as
  `gitsheets-axi` (checked: it plans zero changes against records the axi loader
  wrote) and is about 8× faster. `check.sh` stays on axi.
- **Code and data will be public.** Write everything as if it already were.
  - No product plans, pricing, partner names or personal notes in commits,
    issues or docs.
  - No credentials.
  - Requests identify as CPUF, never as BPN or a personal project.

## 2. Conventions shared with phl-council-data

### Storage

- Each top-level data folder is a sheet declared in `.gitsheets/<sheet>.toml`.
  **Those files are the source of truth for fields.** This guide only
  explains them. Every sheet has:
  - a comment header explaining what one record is;
  - a `path` template;
  - a JSON Schema with `additionalProperties = false`;
  - a `description` on any field that isn't self-explanatory.
- Big sheets are partitioned (`bills/2025/...`, `districts/2022/...`), so
  that loads and checks run one partition at a time.
- Nested arrays get a deterministic sort in `[gitsheet.fields.<name>]`. A
  reload of unchanged data must produce zero diff.
- Dates are ISO `YYYY-MM-DD`. Timestamps are UTC with a `_utc` suffix.
  - palegis prints `01/08/25` and `Jan. 8, 2025`. Normalize both.
  - Keep the original printed action text in `full_action`.
- Every bill carries a `url` back to its page on palegis.us.

### Identity

- **Never join on display names.** Every sponsor and vote refers to a
  stable `member_id` from `members/`.
- palegis prints sponsors as surnames (`WATRO`, `M. MACKENZIE`) with party,
  chamber and district. Roll calls print full names. Resolve both to a
  `member_id`, in this order:
  1. palegis bio ID;
  2. chamber and district, if the surname agrees;
  3. chamber and surname.
- Keep the printed name next to the ID, as Philly keeps `legistar_name`.
  Here the field is `palegis_name`.
- `member_id` is the surname, lowercased. When two legislators share a
  surname, both get their first name appended (`ward_judy`, `ward_kim`).
  This is the same rule as Philly (`green_bill`, `green_derek`).
- Council members and legislators are separate namespaces. Anyone joining
  across the two repos should prefix the ID with the jurisdiction.

### Field names

Where a field means the same thing, use the same name. See the mapping
table in section 4.

### Loading and checks

`scripts/import_palegis.py` writes NDJSON to `build/ndjson/`.
`scripts/load.py` plans every sheet without writing, then makes one commit per
sheet that changed. `--partitions 2025` (or `PARTITIONS=2025`) loads one session
and leaves the others, and their deletions, alone. `plan_load.py` remains the
helper for `check.sh`.

- A load **never deletes a member record** (a `member_id` is permanent) and **stops before writing
  anything** if another sheet would lose more than 25 records. A short export is far likelier to be a broken harvest than a
  real mass deletion.
- A second load of unchanged input must make no commits.

CI (`.github/workflows/check.yml`) runs `scripts/check.sh` on every push
and PR. It checks that every record is valid and in canonical form. Add
the CSV and analysis steps when those scripts exist, as Philly's CI has.

### CSVs (next)

`scripts/build_csv.py` (Python 3.11+, standard library only) should write
long tables to `csv/`. The tables are git-ignored and attached to each
release.

- Use the **same file names and the same leading columns** as
  `phl-council-data`: `legislation.csv`, `sponsors.csv`, `votes.csv`,
  `actions.csv` and `members.csv`.
- Append PA-only columns such as `chamber` and `session_year` **after** the
  shared ones.
- If a Philly column has no PA equivalent, keep it and leave it blank.

That way an analysis written against the Philly CSVs runs on PA unchanged.

## 3. Sources on palegis.us

| Source | What it gives | Notes |
|---|---|---|
| Bill History export, `https://www.palegis.us/data/file?documentType=BillHistoryData&session=2025_0` | Every bill in a session: type, short title, sponsors (with party, chamber and district), printer's-number history with PDF links, full action history, amendments, co-sponsorship memo link | A zip containing one XML file. The 2025–26 regular session had 5,280 bills on 2026-11-12. Sessions go back to 1969, and special sessions are `_1`, `_2` and so on. Refreshed hourly on weekdays. **This is the backbone.** |
| House and Senate RSS feeds (see `/data`) | Recent activity | Optional, as a cheap "did anything change" check between full pulls. |
| Floor roll calls, `/{house\|senate}/roll-calls/summary?sessYr=2025&sessInd=0&rcNum=N` | Each member's vote | **The XML has only the tally** (`(203-0)`), not who voted how. Per-member votes come from these pages. |
| Committee roll calls, `/{chamber}/committees/roll-call-votes/vote-list/vote-summary?committeecode=X&rollcallid=Y&sessYr=Z&sessInd=0` | Committee votes | Unlike in Philly, PA committee votes are recorded per member. |
| Committee lists, `/{house\|senate}/committees/committee-list?sessyr=2025` | Every committee in a session, with its code and name | Each committee links to `/{chamber}/committees/<code>/<slug>`. Read by `scripts/import_committees.py`. |
| Member directories, `/{house\|senate}/members` | Roster with bio ID, party, district | The bio ID in `/members/bio/<id>` is palegis's stable key for a person. |

Quirks of the Bill History export are listed in
[`DATA_NOTES.md`](DATA_NOTES.md).

PA Housing Votes already has working parsers for roll calls
([`fetch_rollcall.py`](https://github.com/jongeeting/pa-housing-votes/blob/main/pipeline/scripts/fetch_rollcall.py))
and rosters
([`fetch_roster.py`](https://github.com/jongeeting/pa-housing-votes/blob/main/pipeline/scripts/fetch_roster.py)).
Start from those rather than from scratch.

palegis rejects requests without a browser-style User-Agent. Requests still
need to be polite:

- Throttle them.
- Cache everything you download.
- Only re-fetch roll calls you don't already have. Roll calls never change
  once recorded.

## 4. The sheets

### `bills/<session_year>/<bill_id>.toml`

- `session_year` is the year the session began (`2025` for 2025–26). Bill
  numbers restart every session, so this is the partition, as the year is
  in Philly.
- `bill_id` is the chamber, type and number in lowercase, without zero
  padding (`hb2186`, `sr211`). This matches palegis's own URLs
  (`/legislation/bills/2025/hb2186`).
  - Bills in a special session are numbered separately, so they get a
    suffix: `hb1-ss1`. That's the same idea as Philly's amended
    `160026-A`.
  - Such bills also carry `special_session = 1`.

| PA field | Philly equivalent | Notes |
|---|---|---|
| `bill_id`, `session_year`, `palegis_id` | `file_number`, `file_year` | The key, plus palegis's own ID (`20250HB2186`). |
| `chamber` | none | `house` or `senate`, the chamber of origin. |
| `type` | `type` | `House Bill`, `Senate Bill`, `House Resolution` or `Senate Resolution`. |
| `title` | `title` | palegis's short title. |
| `status` | `status` | The last action's text, without its date. |
| `outcome` | `outcome` | `passed`, `died` and `pending` mean the same as in Philly. `vetoed` is PA-only. Philly also has `in-or-held-committee`, which PA doesn't use yet. |
| `act_number` | none | When the bill became law. |
| `prime_sponsor`, `sponsors[]` | `prime_sponsor`, `sponsors[]` | `{member_id, palegis_name, role: prime\|co, seq}`. `seq` 0 is the prime sponsor. |
| `printers_numbers[]` | none | `{seq, pn, pdf_url}`. PA bills are re-printed as they're amended. |
| `actions[]` | `actions[]` | `{seq, date, chamber, body, action, pn, tally, full_action}`. `chamber` is `governor` for executive actions, and `body` is the committee. |
| `amendments[]` | none | `{number, chamber, date, amends_pn, url}`. |
| `roll_calls[]` | `roll_calls[]` | `{chamber, kind: floor\|committee, committee_code, rc_number, date, tally, url, votes, palegis_names}`. |
| `cosponsorship_memo_url`, `cosponsorship_memo_title` | none | |
| `url` | `url` | The palegis bill page. |

**Vote values.**
- Philly uses `Ayes`, `Nays`, `Absent`, `Abstain`, `Present` and
  `Excused`. PA votes use the same words where the meaning matches: Yea →
  `Ayes`, Nay → `Nays`, leave → `Excused`.
- palegis's "not voting" has no Philly equivalent, so it's kept as
  `Not voting`.
- Any new code goes in the schema and in `DATA_NOTES.md`.

### `members/<member_id>.toml`

- `palegis_bio_id` is palegis's stable key for the person.
- `terms[] = {chamber, district, map, party, session_year}`, one per
  chamber per session. People move between chambers, so this is a list,
  not Philly's text field.
  - `(map, chamber, district)` joins a term to `districts/`.
  - Start and end dates can replace `session_year` once the harvester reads
    member bio pages.

### `districts/<map>/<district_id>.toml`

- `district_id` is `house-182` or `senate-1`, and `map` is the year the map
  was first used (`2022`).
- **The map is part of the key.** Districts are redrawn after every census,
  so House District 182 under the 2012 map is a different place from HD-182
  under the 2022 map.
- Records hold:
  - population and land area;
  - the main counties and municipalities;
  - the overlapping districts of the other chamber;
  - Census `facts`, with a `facts_source` saying where each comes from.
- Shapes stay out of TOML, in `district_shapes/<map>/<chamber>.geojson`,
  with `map`, `chamber` and `district` on each feature.
- **Population is split by census blocks, never by land area.** Inside
  cities, land area is badly wrong. Districts are drawn to near-equal
  population, so a House district far from about 64k means a bug.
  `import_palegis.py` refuses an input whose populations vary by more than
  25%.

This sheet has no Philly equivalent yet. Philly's councilmanic districts
would fit the same shape.

### `committees/<chamber>/<code>.toml`

- palegis gives each committee a numeric `code`, and committee roll
  calls carry only that code (`roll_calls[].committee_code`). This sheet
  turns the code into a name.
- A code is unique within a chamber, so `chamber` is part of the key and
  the partition.
- `sessions[] = {name, session_year, url}`, one per session the
  committee existed in. Committees keep their code but can be renamed,
  so the name is per session.
- `scripts/import_committees.py --sessions 2023 2025` builds it. Pass
  every session the sheet should hold, not only a new one: the load
  deletes records the import no longer has.

### Later

- **Committee membership.** `members[]` in each `sessions[]` entry,
  from each committee's page.
- **Bill text.** Philly's `bill_text/` is markdown of enacted bills. PA bill
  text is a PDF per printer's number. The links are already in
  `printers_numbers[].pdf_url`. Extracting text is a separate project.
- **Meetings and agendas.** Philly's `meetings/` comes from an hourly
  calendar watch. PA session days and committee schedules are a separate
  project too.

## 5. What's built, and what's next

**Built (2026-11-12):**

- The bills, members and districts sheets, with CI that checks every
  record.
- A `committees/` sheet: 56 House and Senate committees for
  2023-24 and 2025-26, loaded by `scripts/import_committees.py`
  (2026-11-14).
- 41 bills, 263 members and 253 districts, loaded by
  `scripts/import_palegis.py`.
- The bills are the ones in `scripts/bill_list.csv`, from the 2023–24 and
  2025–26 Bill History exports.
- Their 43 roll calls, members and districts come from earlier collections:
  - PA Housing Votes' parsed roll calls;
  - Transit Forward Philly's transportation votes and 2025–26 roster;
  - PA Housing Votes' district build.

**Next, roughly in order:**

1. A harvester under `harvester/` that downloads the Bill History export
   and member directories itself, and loads **every** bill in 2025–26. It
   replaces `bill_list.csv` and the `--roster` input.
2. Floor and committee roll calls for every bill, fetched from palegis. This
   replaces the `--rollcalls` and `--tfp-votes` inputs. Committee names are
   already in the `committees/` sheet.
3. `scripts/build_csv.py`, with columns matching Philly's.
4. A scheduled refresh for the current session. Daily is plenty, and it
   could run more often on session days.
5. Backfill earlier sessions.
6. Done: `load.sh` is replaced by the Python binding's `load.py`.

## Open questions (answer them here as you decide)

- How far back to backfill? The XML goes to 1969, but members and roll calls
  get harder before roughly 2007.
- Final `outcome` vocabulary across both repos, coordinated with
  `phl-council-data`.
- Whether to keep palegis's full action text (`full_action`) or rebuild it
  from verb, committee and date.
- Refresh cadence, and whether RSS is worth using as the trigger.
