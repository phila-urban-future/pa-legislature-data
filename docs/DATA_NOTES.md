# Data notes

Caveats that travel with the data. Read these before drawing conclusions.

## Coverage

- **Bills.** Every regular session from 2015-16 through 2025-26 is loaded (about 31,500 bills and resolutions),
  plus the 2023-24 special session on Victims of Sexual Abuse. Sessions before 2015-16 are not loaded.
  - The 2025-26 session is a snapshot of the General Assembly's Bill History file as of 2026-11-30; the hourly
    refresh is not built yet. The earlier sessions are closed and final.
  - Bills are filed under the year their session began: `bills/2023/` holds 2023 and 2024.
  - The Bill History file also lists a few administrative documents each session (discharge and regulatory-review
    resolutions and similar). They have no title and are left out; the loader prints how many it skipped.
- **Roll calls.** Member-by-member floor and committee roll calls come from palegis's roll-call pages, harvested
  by `harvester/rollcalls.py` and the `rollcalls` workflow one session at a time, 2025-26 first. A session not
  yet harvested has only the 43 roll calls on 15 bills collected earlier by PA Housing Votes and Transit Forward
  Philly; its other votes are tallies in each bill's action history.
- **Members.** Legislators who sponsored or voted on a bill in the store, plus every member seated for 2027-28.
- **Committees.** Every committee palegis lists for 2023-24 and
  2025-26, in both chambers: 56 committees. Committee membership isn't in
  the store yet.

## Members

- Names were matched to a single roster snapshot, Transit Forward Philly's
  2025–26 legislators. The order:
  1. palegis bio ID;
  2. chamber and district, if the surname agreed;
  3. chamber and surname, if that was unique.
- **Twelve people aren't in that snapshot,** because they left before it
  was taken. Examples are Siegel, DiSanto, Grove and Ecker. They're kept by
  the name palegis printed, and each record has a `note` saying so. One has
  no `palegis_bio_id`.
- Terms list the sessions a member was seen in, not start and end dates.

## Bills

- `status` is the last action's text, without its date. It doesn't say
  which chamber the bill is in. Read `actions` for that.
- `outcome`:
  - `passed` means the bill was approved by the Governor or became an Act,
    or a resolution was adopted.
  - `vetoed` means a veto appears in the actions.
  - `died` means a 2023–24 bill that didn't pass.
  - `pending` means anything else in 2025–26. Every 2025–26 bill that
    hasn't passed by 2026-11-30 dies with the session.
- Actions by the Governor ("Approved by the Governor", "Act No.") have
  `chamber = "governor"`. palegis marks them `E`.

## Roll calls

- **Where they come from.** Floor roll calls are numbered from 1 in each
  chamber and session (palegis's "RCS No."), stored as `rc_number`. Committee
  roll calls are found from each committee's vote list and identified by
  palegis's numeric `committee_code` and roll call id (`rc_number`).
- **Committee vote lists stop at 100.** palegis lists a committee's 100 most
  recent roll calls and ignores paging. For a committee at that cap the
  harvester lists each meeting day separately, taking the days from the bills'
  action histories. A vote on a day with no recorded action on any bill (a
  failed motion, say) can still be missed. Each run prints how many ids in the
  chamber's committee roll-call range it didn't find.
- **Special sessions aren't harvested** (the 2023-24 special session, for
  example).
- **2027-28 votes need 2027-28 bills.** A roll call is stored on its bill, and
  the bills sheet doesn't have 2027-28 bills until the daily bill refresh is
  built, so votes taken before then are skipped until it is.
- **Only votes on a bill or resolution are kept.** A floor vote on a
  procedural motion or an election, with no bill attached, has nowhere to go
  in the bills sheet and is skipped. The harvester prints how many.
- **Committee roll calls** now carry a date: palegis added one to the
  roll-call page. The 2025-26 harvest has it; roll calls loaded earlier from
  PA Housing Votes may not. `motion` is palegis's "Type of Motion" plus the
  result, e.g. "Report Bill As Committed (passed)". To name the committee, join
  `(chamber, committee_code)` to `committees/<chamber>/<code>.toml` and
  take the name from the session that matches the bill's `session_year`.
- **Vote values.**
  - Yea and Nay are stored as `Ayes` and `Nays`, Philly's words.
  - palegis's "No Vote" (or "Not Voting") is stored as `Not voting`.
    Philly has no equivalent.
  - The House's "Leave" is stored as `Excused`.
- `tally` is Yea-Nay counted from the member votes stored.
- Harvested roll calls don't repeat each member's printed name
  (`palegis_names`): every vote points to a `members/` record, which has it.
  Roll calls loaded earlier from PA Housing Votes keep theirs until the
  harvest replaces them.
- One SB 121 roll call left a senator's vote blank on palegis. That vote is
  skipped, with a `note` on the roll call.
- The `motion` text on five floor votes comes from Transit Forward Philly's
  transcription of the palegis roll call.

## Committees

- Records come from palegis's committee list pages,
  `/{house|senate}/committees/committee-list?sessyr=<year>`, one per
  chamber and session.
- **A code belongs to one chamber.** Join on `chamber` and `code`
  together, never on `code` alone.
- **Codes held steady from 2023-24 to 2025-26; names did not always.**
  The name is stored per session, in `sessions[]`. Changes between the
  two sessions:
  - House 65 was renamed, from "Tourism & Economic & Recreational
    Development" to "Tourism, Recreation & Economic Development".
  - House 8 (Environmental Resources & Energy) and House 59 (The
    Committee To Provide Justice To Otherwise Barred Victims Of
    Childhood Sexual Abuse) appear only in 2023-24.
  - House 68 to 71 and Senate 72 appear only in 2025-26.
  - palegis doesn't say whether House 69 (Energy) and House 70
    (Environmental & Natural Resource Protection) replaced House 8.
    Don't assume they did.
- Subcommittees aren't included. The list pages don't show them.
- A committee that is dropped keeps its record. It just has no entry
  for later sessions.
- palegis has committee lists back to at least 2001-02. Whether codes
  stayed the same that far back hasn't been checked.

## Districts

- **Population.**
  - Each municipality's ACS 2023 5-year population is split among its
    districts by 2020 Census block population. House districts run from
    60,214 to 67,970 people.
  - An earlier build split by land area, which put Philadelphia's House
    districts between 18k and 168k. Don't use district files from before
    2026-11-12.
- **Population change** exists only at the municipality level, so every
  district inside one city shows that city's rate.
- **Permits:**
  - Census Building Permits Survey for most of the state.
  - Philadelphia and Pittsburgh use their own permits, placed by address.
  - Other cities that span districts split their totals by population.
- **Income, home value and cost burden** come from census tracts, weighted
  into each district.
- **Shapes** are simplified for web maps. Use the Census TIGER files for
  precise spatial joins.

## palegis Bill History export

- The 2023–24 export spells the sponsor attribute `distictNumber`, where
  2025–26 uses `districtNumber`. The import accepts both. Expect other
  quirks in older sessions.
- The export has roll-call tallies only, not member votes.
- A few actions have no date.
