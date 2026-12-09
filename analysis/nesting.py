#!/usr/bin/env python3
"""Which House districts sit inside which Senate districts (2022 maps).

Writes taxonomy/house_in_senate.csv with one row per overlapping pair: the share of the House district's
area inside the Senate district (`of_house`) and the share of the Senate district's area that the House
district covers (`of_senate`). Areas are measured on the simplified shapes in district_shapes/2022/ in an
equal-area projection (EPSG:5070). Pairs under 0.5% of the House district are dropped as slivers.
Area, not population: a population version needs census blocks (the same gap noted in taxonomy/README.md).

    python3 analysis/nesting.py
"""
import csv, json, os
from pyproj import Transformer
from shapely.geometry import shape
from shapely.ops import transform

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
proj = Transformer.from_crs(4326, 5070, always_xy=True).transform


def load(chamber):
    d = json.load(open(f"{ROOT}/district_shapes/2022/{chamber}.geojson"))
    return {f["properties"]["district"]: transform(proj, shape(f["geometry"]).buffer(0)) for f in d["features"]}


house, senate = load("house"), load("senate")
rows = []
for h, hg in house.items():
    for s, sg in senate.items():
        if not hg.intersects(sg):
            continue
        a = hg.intersection(sg).area
        if a / hg.area < 0.005:
            continue
        rows.append(dict(house=h, senate=s, of_house=round(a / hg.area, 4), of_senate=round(a / sg.area, 4)))
rows.sort(key=lambda r: (int(r["senate"]), -r["of_senate"]))
with open(f"{ROOT}/taxonomy/house_in_senate.csv", "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=["house", "senate", "of_house", "of_senate"]); w.writeheader(); w.writerows(rows)
whole = sum(1 for h in house if sum(r["of_house"] for r in rows if r["house"] == h and r["of_house"] > 0.98) > 0)
print(f"{len(rows)} pairs; {whole} of {len(house)} House districts sit (almost) wholly inside one Senate district")
