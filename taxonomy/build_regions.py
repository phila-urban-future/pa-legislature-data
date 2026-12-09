"""Assign every House and Senate district to one of nine regional groups.

    python3 taxonomy/build_regions.py [--map 2022] [--blocks blocks_pa_2020_pop.csv]   # needs shapely

The groups roll up 20 finer regions (taxonomy/regions.csv: county -> region -> group), the same regions
PA Housing Votes used in its June 2026 HB 2186 voting reference. A district goes to the region of its
largest county by population share (districts/<map>/<chamber>-<n>.toml, top_counties).

The Southeast (Bucks, Chester, Delaware, Montgomery) is split at the Fall Line, where the Piedmont meets
the Atlantic Coastal Plain: a district whose area is mostly on the coastal side is "Southeast, below the
Fall Line", otherwise "Southeast, above the Fall Line". Every Southeast district goes to one side; the
share on the coastal side is kept in `coastal_share` so a close call is visible. Philadelphia stays its own
group. The line is DCNR's Physiographic Provinces layer (2008), taxonomy/geo/.

With --blocks (a CSV of 2020 Census block populations with internal points: geoid, pop20, lat, lon) the
share is of population, found by placing each block's point in the district and in the coastal polygon.
Without it the share is of area, which understates the coastal side in dense districts. `basis` says which.
A district near 50% is a judgment either way. Writes taxonomy/district_regions.csv.
"""
import argparse, csv, glob, json, math, os, tomllib

from shapely.geometry import shape
from shapely.ops import transform

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SE_BELOW, SE_ABOVE = "Southeast, below the Fall Line", "Southeast, above the Fall Line"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--map", default="2022")
    ap.add_argument("--blocks", help="2020 block populations: geoid,pop20,lat,lon")
    a = ap.parse_args()
    with open(os.path.join(ROOT, "taxonomy", "regions.csv"), newline="") as fh:
        county = {r["county"]: r for r in csv.DictReader(fh)}
    fc = json.load(open(os.path.join(ROOT, "taxonomy", "geo", "physiographic-provinces-southeast.geojson")))
    coastal = next(shape(f["geometry"]) for f in fc["features"] if f["properties"]["PROVINCE"] == "Atlantic Coastal Plain")
    flat = lambda x, y, z=None: (x * math.cos(math.radians(40.0)), y)  # good enough for a share inside one state
    coastal_flat = transform(flat, coastal)
    se_fips = {"42017", "42029", "42045", "42091"}  # Bucks, Chester, Delaware, Montgomery
    blocks = []
    if a.blocks:
        from shapely.geometry import Point
        with open(a.blocks, newline="") as fh:
            for r in csv.DictReader(fh):
                if r["geoid"][:5] in se_fips and int(r["pop20"]) > 0:
                    blocks.append((Point(float(r["lon"]) * math.cos(math.radians(40.0)), float(r["lat"])), int(r["pop20"])))
    shapes = {}
    for ch in ("house", "senate"):
        g = json.load(open(os.path.join(ROOT, "district_shapes", a.map, f"{ch}.geojson")))
        for f in g["features"]:
            shapes[(ch, f["properties"]["district"])] = transform(flat, shape(f["geometry"]))

    rows = []
    for f in sorted(glob.glob(os.path.join(ROOT, "districts", a.map, "*.toml"))):
        d = tomllib.load(open(f, "rb"))
        tc = sorted(d["top_counties"], key=lambda c: -c["population_share"])
        lead = tc[0]
        r = county[lead["name"]]
        group, share, basis = r["group"], "", ""
        if group == "Southeast":
            sh = shapes[(d["chamber"], d["district"])]
            if blocks:
                inside = [(p, n) for p, n in blocks if sh.contains(p)]
                tot = sum(n for _, n in inside)
                share = round(sum(n for p, n in inside if coastal_flat.contains(p)) / tot, 3) if tot else 0.0
                basis = "population"
            else:
                share = round(sh.intersection(coastal_flat).area / sh.area, 3)
                basis = "area"
            group = SE_BELOW if share >= 0.5 else SE_ABOVE
        rows.append({"map": a.map, "chamber": d["chamber"], "district": d["district"], "region": r["region"], "group": group,
                     "largest_county": lead["name"], "county_share": round(lead["population_share"], 3), "coastal_share": share, "share_basis": basis})
    rows.sort(key=lambda r: (r["chamber"], int(r["district"])))
    out = os.path.join(ROOT, "taxonomy", "district_regions.csv")
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)
    for ch in ("house", "senate"):
        c = {}
        for r in rows:
            if r["chamber"] == ch: c[r["group"]] = c.get(r["group"], 0) + 1
        print(ch, sum(c.values()), dict(sorted(c.items(), key=lambda kv: -kv[1])))


if __name__ == "__main__":
    main()
