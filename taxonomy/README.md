# Subject areas for Pennsylvania bills (v0)

One subject area per bill, from the same list of areas as Philadelphia's ([`phl-council-data/taxonomy`](https://github.com/phila-urban-future/phl-council-data/tree/main/taxonomy)), so a reader can follow a subject across City Council and the General Assembly. The bill records stay raw; this folder holds a separate, derived file.

| File | What it is |
|---|---|
| `bill_areas.csv` | One row per bill: `area_id`, a runner-up `area2_id` when the evidence supports one, a `score` and the `basis` that voted |
| `shared_areas.csv` | The areas and what belongs in each. Copied from phl-council-data; edit it there |
| `rules.py` | The four rule tables, written to be read |
| `build_areas.py` | Builds `bill_areas.csv` from the records. Rerun it when the records or the rules change |

## How a bill gets an area

Four signals each vote. Nothing is trained on anything.

1. **The statute title it amends** ("Title 75 (Vehicles)"): three votes, one for catch-all titles such as Municipalities Generally or State Government. A number the rules do not know, or a printed name that does not match, stops the build.
2. **The act it amends** ("known as the Public School Code of 1949"): three votes, one for catch-alls such as the Administrative Code or the Fiscal Code.
3. **Words in the title**, after removing the statute and act names and who is asked to act: two votes each, at most two areas.
4. **The committee** it was referred to: one vote. Appropriations, Rules and Intergovernmental Operations are ignored, because bills go there for money or procedure, not subject.

A resolution that only honors, recognizes or designates is **Ceremonial**, the same rule as in Philadelphia. The highest total wins, and a tie goes to the area listed first in `shared_areas.csv`. `City property & contracts` is not used for state bills: it is the city's own property, and procurement rules belong to Government.

## How much to trust it

The rules are not validated by hand yet. `score` is the winning area's vote total, so **a score of 3 or more rests on a statute title, an act or a recognized honor, and a score under 3 is a guess from words or a committee**: treat those as a starting point. Bills with no signal are `other`. Tell us where it is wrong by opening an issue with a few example bills.

## Licenses, and what never goes in this folder's CC BY files

`bill_areas.csv` and everything else here is built by the rules in `rules.py` and is CC BY 4.0. **Nothing in it is trained on, copied from or tuned against labeled data from another project.** The Comparative Agendas Project's Pennsylvania codes (Temple University) are published under CC BY-NC-SA 4.0. If we ever publish a file derived from them, it goes in its own folder, `taxonomy/cap/`, with that license and a notice, and the default `area_id` stays CC BY so nobody has to touch the non-commercial material. Nothing is there now.

## License

Data is CC BY 4.0, code is Apache-2.0, as in the rest of this repository.
