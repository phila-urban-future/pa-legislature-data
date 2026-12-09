# Subject areas for Pennsylvania bills (v0)

One subject area per bill, from the same list of areas as Philadelphia's ([`phl-council-data/taxonomy`](https://github.com/phila-urban-future/phl-council-data/tree/main/taxonomy)), so a reader can follow a subject across City Council and the General Assembly. The bill records stay raw; this folder holds a separate, derived file.

| File | What it is |
|---|---|
| `bill_areas.csv` | One row per bill, keyed on `session_year` and `bill_id` (bill numbers recur across sessions): `area_id`, a runner-up `area2_id` when the evidence supports one, a `score` and the `basis` that voted |
| `shared_areas.csv` | The areas and what belongs in each. Copied from phl-council-data; edit it there |
| `rules.py` | The four rule tables, written to be read |
| `build_areas.py` | Builds `bill_areas.csv` from the records. Rerun it when the rules change, or to pick up newly loaded bills |

## Coverage, and what the tests promise

`bill_areas.csv` covers every bill in the store when it was last built: 31,506 bills, sessions 2015-16 through 2025-26. `tests/test_taxonomy.py` (run in CI) checks that:

- the rules run over **every** bill record without stopping. A statute title number the rules do not know, or a printed name that does not match, stops the build and fails the tests: add it to `rules.py` after checking what the title is;
- **every row** in `bill_areas.csv` names a bill that exists and equals what the rules give that bill now. Change a rule and the file must be rebuilt in the same commit;
- each (`session_year`, `bill_id`) appears once, in an area from `shared_areas.csv`.

Bills loaded after the file was last built are allowed: the tests print how many there are and do not fail. Rebuild with `python taxonomy/build_areas.py` to add them.

## How a bill gets an area

Four signals each vote. Nothing is trained on anything.

1. **The statute title it amends** ("Title 75 (Vehicles)"): three votes, one for catch-all titles such as Municipalities Generally or State Government. A number the rules do not know, or a printed name that does not match, stops the build.
2. **The act it amends** ("known as the Public School Code of 1949"): three votes, one for catch-alls such as the Administrative Code or the Fiscal Code.
3. **Words in the title**, after removing the statute and act names and who is asked to act: two votes each, at most two areas. Short words match whole words only, so `mental` does not fire on "governmental" or `rent` on "current".
4. **The committee** it was referred to: one vote. Appropriations, Rules and Intergovernmental Operations are ignored, because bills go there for money or procedure, not subject.

A resolution that only honors, recognizes or designates is **Ceremonial**, the same rule as in Philadelphia. The highest total wins, and a tie goes to the area listed first in `shared_areas.csv`. `City property & contracts` is not used for state bills: it is the city's own property, and procurement rules belong to Government.

## How much to trust it

The rules are not validated by hand yet. `score` is the winning area's vote total, so **a score of 3 or more rests on a statute title, an act or a recognized honor, and a score under 3 is a guess from words or a committee**: treat those as a starting point. Bills with no signal are `other`. Tell us where it is wrong by opening an issue with a few example bills.

## Regional groups

`regions.csv` maps each of Pennsylvania's 67 counties to one of 20 regions and rolls those up to nine groups: Philadelphia; Southeast, below the Fall Line; Southeast, above the Fall Line; Lehigh Valley and Berks; Capital and south central; Northeast; Pittsburgh metro; Western PA outside Pittsburgh; Central and the Northern Tier. `build_regions.py` assigns every House and Senate district to a group (`district_regions.csv`) by its largest county. The four Southeast counties (Bucks, Chester, Delaware, Montgomery) are split at the Fall Line, where the Piedmont meets the Atlantic Coastal Plain, by the share of each district's population on the coastal side; every district goes to one side and the share is kept so close calls are visible. The line is the Physiographic Provinces layer (2008) of the Pennsylvania Department of Conservation and Natural Resources, Bureau of Geologic Survey, published through PASDA (`geo/physiographic-provinces-southeast.geojson`, the Atlantic Coastal Plain and Piedmont polygons). The 20 regions are the grouping PA Housing Votes used in its June 2026 HB 2186 voting reference. The assignments use the 2022 district map; earlier maps are not placed.

## Licenses, and what never goes in this folder's CC BY files

`bill_areas.csv` and everything else here is built by the rules in `rules.py` and is CC BY 4.0. **Nothing in it is trained on, copied from or tuned against labeled data from another project.** The Comparative Agendas Project's Pennsylvania codes (Temple University) are published under CC BY-NC-SA 4.0. If we ever publish a file derived from them, it goes in its own folder, `taxonomy/cap/`, with that license and a notice, and the default `area_id` stays CC BY so nobody has to touch the non-commercial material. Nothing is there now.

## License

Data is CC BY 4.0, code is Apache-2.0, as in the rest of this repository.
