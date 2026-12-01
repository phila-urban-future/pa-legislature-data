// Serves district_shapes/<map>/<chamber>.geojson with coordinates rounded to
// five decimals (about a meter), which halves the download.
import fs from "node:fs";
import path from "node:path";
import type { APIRoute, GetStaticPaths } from "astro";
import { DATA_DIR } from "../../../../lib/data";

export const getStaticPaths: GetStaticPaths = () => {
  const root = path.join(DATA_DIR, "district_shapes");
  return fs.readdirSync(root).flatMap((map) =>
    fs.readdirSync(path.join(root, map)).filter((f) => f.endsWith(".geojson"))
      .map((f) => ({ params: { map, chamber: f.replace(/\.geojson$/, "") } })));
};

export const GET: APIRoute = ({ params }) => {
  const raw = fs.readFileSync(path.join(DATA_DIR, "district_shapes", params.map!, `${params.chamber}.geojson`), "utf8");
  const gj = JSON.parse(raw);
  const round = (c: any): any => (typeof c[0] === "number" ? [Math.round(c[0] * 1e5) / 1e5, Math.round(c[1] * 1e5) / 1e5] : c.map(round));
  for (const f of gj.features) f.geometry.coordinates = round(f.geometry.coordinates);
  return new Response(JSON.stringify(gj), { headers: { "content-type": "application/geo+json" } });
};
