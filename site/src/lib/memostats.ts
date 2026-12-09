// Counts for the memo stats on the overview and for the share cards: what is being introduced in a session, by
// issue, kind of housing, region, day and circulating member. Issue labels come from lib/topics.ts and regions
// from taxonomy/district_regions.csv.
import type { Memo } from "./data";
import { fmtDate, getStore } from "./data";
import { regionGroup } from "./regions";
import { memoTopics } from "./topics";

export const COLORS: Record<string, string> = { D: "#1d4ed8", both: "#7a5c99", R: "#b91c1c", house: "#6a1a49", senate: "#c9a66b" };
export const MIX_LEGEND = { D: "Democrats only", both: "Both parties", R: "Republicans only" };
const HOUSING = [["supply", "Supply: zoning and building rules"], ["stability", "Stability: renters and homeowners"], ["subsidy", "Subsidy"], ["financing", "Financing"], ["property_tax", "Property tax"]] as const;

const mixOf = (m: Memo) => { const s = new Set(m.sponsors.map((x) => x.party)); return s.has("D") && s.has("R") ? "both" : s.has("R") ? "R" : "D"; };
const tally = (ms: Memo[]) => (["D", "both", "R"] as const).map((k) => ({ key: k, n: ms.filter((m) => mixOf(m) === k).length }));

export async function memoStats(memos: Memo[], base: string) {
  const topics = await memoTopics();
  const { members } = getStore();
  const total = memos.length;
  const nBoth = memos.filter((m) => mixOf(m) === "both").length;
  const circulators = new Map<string, { name: string; party: string; n: number }>();
  for (const m of memos) {
    const lead = m.sponsors.find((s) => s.seq === 0) ?? m.sponsors[0];
    if (!lead) continue;
    const key = lead.member_id ?? lead.palegis_name ?? "?";
    const c = circulators.get(key) ?? { name: (lead.member_id && members.get(lead.member_id)?.full_name) || lead.palegis_name || key, party: lead.party ?? "?", n: 0 };
    c.n++; circulators.set(key, c);
  }
  const revived = memos.filter((m) => /\((?:prior|former)\s+(?:hb|sb)\s*\d+/i.test(m.title)).length;
  const seen = [...new Set(memos.map((m) => m.circulated_date))].sort();
  // every calendar day from the first memo to the last, so quiet days (a Sunday) show as gaps
  const days: string[] = [];
  for (let d = new Date(seen[0] + "T12:00:00Z"); d <= new Date(seen[seen.length - 1] + "T12:00:00Z"); d.setUTCDate(d.getUTCDate() + 1)) days.push(d.toISOString().slice(0, 10));

  const byArea = new Map<string, { name: string; ms: Memo[] }>();
  for (const m of memos) {
    const t = topics.get(m.memo_id); if (!t) continue;
    const a = byArea.get(t.area) ?? { name: t.areaName, ms: [] }; a.ms.push(m); byArea.set(t.area, a);
  }
  const areaRows = [...byArea.entries()].filter(([id]) => id !== "ceremonial" && id !== "other")
    .sort((a, b) => b[1].ms.length - a[1].ms.length)
    .map(([id, a]) => ({ label: a.name, href: `${base}/memos/?topic=area:${id}`, segs: tally(a.ms) }));
  const housingRows = HOUSING.map(([k, label]) => ({ label, href: `${base}/memos/?topic=housing:${k}`, segs: tally(memos.filter((m) => topics.get(m.memo_id)?.housing === k)) }));
  const byRegion = new Map<string, Memo[]>();
  for (const m of memos) {
    const lead = m.sponsors.find((s) => s.seq === 0) ?? m.sponsors[0];
    const g = regionGroup(m.chamber, lead?.district); if (!g) continue;
    byRegion.set(g, [...(byRegion.get(g) ?? []), m]);
  }
  const regionRows = [...byRegion.entries()].sort((a, b) => b[1].length - a[1].length).map(([g, ms]) => ({ label: g, segs: tally(ms) }));
  const perDay = days.map((d) => ({ d, house: memos.filter((m) => m.circulated_date === d && m.chamber === "house").length, senate: memos.filter((m) => m.circulated_date === d && m.chamber === "senate").length }));
  const topCirc = [...circulators.values()].sort((a, b) => b.n - a.n).slice(0, 12);
  return {
    total, nBoth, revived, days, perDay, areaRows, housingRows, regionRows, topCirc,
    nHouse: memos.filter((m) => m.chamber === "house").length, nSenate: memos.filter((m) => m.chamber === "senate").length,
    nCirculating: circulators.size, first: fmtDate(days[0]), last: fmtDate(days[days.length - 1]),
  };
}
