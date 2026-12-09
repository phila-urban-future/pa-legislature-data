// Regional group of a district (taxonomy/district_regions.csv, built by taxonomy/build_regions.py).
import fs from "node:fs";
import path from "node:path";
import { DATA_DIR } from "./data";

/** One CSV line, with "quoted, fields" kept whole (group names contain commas). */
function splitCsv(line: string): string[] {
  const out: string[] = [];
  let cur = "", q = false;
  for (let i = 0; i < line.length; i++) {
    const c = line[i];
    if (q) { if (c === '"' && line[i + 1] === '"') { cur += '"'; i++; } else if (c === '"') q = false; else cur += c; }
    else if (c === '"') q = true;
    else if (c === ",") { out.push(cur); cur = ""; }
    else cur += c;
  }
  out.push(cur);
  return out;
}

export interface DistrictRegion { region: string; group: string; coastal_share: string }
let cache: Map<string, DistrictRegion> | null = null;
export function districtRegions(): Map<string, DistrictRegion> {
  if (cache) return cache;
  cache = new Map();
  const file = path.join(DATA_DIR, "taxonomy", "district_regions.csv");
  if (!fs.existsSync(file)) return cache;
  const [head, ...lines] = fs.readFileSync(file, "utf8").trim().split(/\r?\n/);
  const cols = splitCsv(head);
  for (const l of lines) {
    const v = splitCsv(l);
    const r = Object.fromEntries(cols.map((c, i) => [c, v[i]]));
    cache.set(`${r.chamber}:${r.district}`, { region: r.region, group: r.group, coastal_share: r.coastal_share });
  }
  return cache;
}
export const regionGroup = (chamber: string, district?: string) => (district ? districtRegions().get(`${chamber}:${district}`)?.group : undefined);
