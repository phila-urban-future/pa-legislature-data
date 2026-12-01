# Plan: load whole sessions, and keep the current one fresh

**Status:** steps 1 to 3 done on 2026-12-01: every regular session from 2015-16 through 2025-26, plus the 2023-24 special session, is loaded (about 31,500 bills and resolutions). The hourly refresh and events are not built. Where it goes: this repository, the Pennsylvania section of CPUF's open legislative data (it is what `phl-council-data` is for the City). It took the store from 41 seed bills to every bill and resolution since 2015; the refresh will keep the current session up to date hourly on weekdays.

## The source

palegis.us publishes the data itself, so there is nothing to scrape: **Data Downloads -> Bill History Data**, one ZIP holding one XML file per session, back to 1969. The current session is rewritten hourly Monday to Friday. Measured 2026-12-01:

| Session | Bills and resolutions | XML size |
|---|---:|---:|
| 2015-16 | 5,376 | 28 MB |
| 2017-18 | 5,637 | 26 MB |
| 2019-20 | 5,701 | 27 MB |
| 2021-22 | 4,737 | 21 MB |
| 2023-24 | 4,786 | 21 MB |
| 2025-26 | 5,290 | 20 MB |

Each bill carries the full title, sponsors (surname, party, district), printer's-number PDF links, a dated action history with committees, an `lastUpdate` time, and, for 2025-26 only, a plain-language memo title (about 4,978 of 5,290 bills). A ZIP is 1.4 to 1.9 MB, so an hourly fetch is one small request.

## What changes in the importer

1. **`--all` mode.** Every bill in the history files, replacing the `bill_list.csv` seed list (which `docs/ORGANIZATION.md` already calls temporary). A bill still in the list but missing from the files stops the run.
2. **Members for older sessions.** The importer matches sponsors to a 2025-26 roster from Transit Forward Philly. Twelve people from earlier years are already missing, and 2017-2023 will add many more. palegis lists **Member Data** on the same Data Downloads page; look at it first and build the older rosters from it. Until a sponsor resolves to a `member_id`, keep the printed surname and flag it, as the current records do.
3. **Roll calls.** The XML's `rollCallVote` field is empty in the sample. Roll calls today come from PA Housing Votes and Transit Forward Philly for 15 of 41 bills. A full load has no source for them yet; the first load ships without them and says so in `docs/DATA_NOTES.md`.
4. **Taxonomy.** Rerun `taxonomy/build_areas.py` on every load. A new statute-title number stops the build by design: add it to `rules.py` (the guard found seven missing ones on the first full run, plus one printing typo in the source).

## Checks before anything is committed

- The number of bills equals the file's `totalDocuments` for each session.
- Every bill in the files has a record, and ids are unique, including special sessions (`hb1-ss1`).
- A history guard like Philadelphia's `verify_history.py`: a bill never loses actions, and a first-seen date never moves.
- The existing delete guard (`MAX_DELETES`) stays on; the first full load raises it for that run only and says so in the commit message.
- `bill_areas.csv` has exactly one row per bill.

## Order of work

1. **Done.** Importer `--all` and the member roster, tested on a scratch copy of the store (never on `main`).
2. **Done.** Dry run: load 2025-26 only; compare with the 41 existing records for the bills they share.
3. **Done.** Load the older sessions one session-year at a time, one PR each, so a problem shows up in one place.
4. Hourly refresh: a workflow fetches the current session's ZIP at most once an hour, Monday to Friday, loads, and commits only when something changed. One scheduler only. Never enable it beside a hand-run refresh.
5. Events: derive a typed event per action (introduced, referred, reported, passed, signed) with its first-seen time and a baseline marker, the way `phl-council-data` does, so anyone using the data can tell what changed and when.
6. Make the repo public once counsel has seen the source and license terms.

## Size and cost

About 26,000 records. Philadelphia's 27,000 bills take roughly 126 MB as records, so expect a similar size here: comfortably inside GitHub's limits. The hourly job is a 2 MB download plus a diff.

## Open questions

- Where roll calls come from for bills outside the 41.
- Whether to store bill-text links only (the XML gives a PDF URL per printer's number) or extract text later for search and alerts.
- Whether to go back before 2015 (files exist to 1969, but CAP's human codes stop at 2016, and member rosters get harder).
