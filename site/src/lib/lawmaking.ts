// Per-member lawmaking statistics, computed once for every session and chamber.
//
// The lawmaking score follows the approach of the Center for Effective Lawmaking's
// State Legislative Effectiveness Scores (thelawmakers.org), simplified to what this
// record holds:
//   - bills only (no resolutions), credited to the prime sponsor;
//   - two weights, not three: ceremonial bills 1, all others 5 (the subject areas mark
//     ceremonial bills; there is no "substantive and significant" tier here);
//   - four stages, not five: introduced, reported from committee, passed its chamber,
//     became law (the record doesn't separate action in committee from reporting out).
// For each stage, a member's weighted count is divided by the chamber's total; the
// average of those shares, times the number of members seated in the chamber, is the
// score. The chamber average is 1.0 by construction.

import { type Bill, type Chamber, type Member, areaOf, getStore, isResolution } from "./data";
import { stageOf } from "./stage";

export const STAGES = ["Introduced", "Reported from committee", "Passed its chamber", "Became law"] as const;

export interface SessionStats {
  session: string;
  chamber: Chamber;
  party?: string;
  bills: Bill[];          // prime-sponsored bills (not resolutions)
  resolutions: number;    // prime-sponsored resolutions
  reached: number[];      // bills reaching each stage
  score: number | null;   // lawmaking score, chamber average 1.0
  rank: number | null;    // 1 = highest in the chamber
  of: number;             // members ranked in the chamber
  partyRank: number | null;
  partyOf: number;
  median: number[];       // chamber's median member, bills reaching each stage
}

const weight = (b: Bill) => (areaOf(b)?.area_id === "ceremonial" ? 1 : 5);
function reachedStages(b: Bill): boolean[] {
  const s = stageOf(b);
  return [true, s.step >= 2, s.passed.includes(b.chamber), b.outcome === "passed"];
}
const median = (xs: number[]) => {
  if (!xs.length) return 0;
  const s = [...xs].sort((a, b) => a - b);
  return s.length % 2 ? s[(s.length - 1) / 2] : (s[s.length / 2 - 1] + s[s.length / 2]) / 2;
};

let cache: Map<string, SessionStats> | null = null; // key member/session/chamber

export function lawmaking(): Map<string, SessionStats> {
  if (cache) return cache;
  const { bills, members } = getStore();
  cache = new Map();
  // Seated members per session and chamber, with their party.
  const seated = new Map<string, { m: Member; party?: string }[]>();
  for (const m of members.values()) for (const t of m.terms) {
    const k = `${t.session_year}/${t.chamber}`;
    if (!seated.has(k)) seated.set(k, []);
    if (!seated.get(k)!.some((x) => x.m.member_id === m.member_id)) seated.get(k)!.push({ m, party: t.party });
  }
  const primeBills = new Map<string, Bill[]>();
  const primeRes = new Map<string, number>();
  for (const b of bills) {
    if (!b.prime_sponsor) continue;
    const k = `${b.prime_sponsor}/${b.session_year}/${b.chamber}`;
    if (isResolution(b)) { primeRes.set(k, (primeRes.get(k) ?? 0) + 1); continue; }
    if (!primeBills.has(k)) primeBills.set(k, []);
    primeBills.get(k)!.push(b);
  }
  const sessionsWithBills = new Set(bills.map((b) => b.session_year));
  for (const [key, people] of seated) {
    const [session, chamber] = key.split("/") as [string, Chamber];
    const rows = people.map(({ m, party }) => {
      const own = primeBills.get(`${m.member_id}/${session}/${chamber}`) ?? [];
      const reached = [0, 0, 0, 0], weighted = [0, 0, 0, 0];
      for (const b of own) reachedStages(b).forEach((ok, i) => { if (ok) { reached[i]++; weighted[i] += weight(b); } });
      return { m, party, own, reached, weighted, res: primeRes.get(`${m.member_id}/${session}/${chamber}`) ?? 0 };
    });
    const totals = [0, 1, 2, 3].map((i) => rows.reduce((s, r) => s + r.weighted[i], 0));
    const used = totals.map((t, i) => (t > 0 ? i : -1)).filter((i) => i >= 0);
    const scored = sessionsWithBills.has(session) && used.length > 0;
    const scores = rows.map((r) => (scored ? (used.reduce((s, i) => s + r.weighted[i] / totals[i], 0) / used.length) * rows.length : null));
    const order = rows.map((r, i) => ({ i, s: scores[i] ?? -1, party: r.party })).sort((a, b) => b.s - a.s);
    const med = [0, 1, 2, 3].map((i) => median(rows.map((r) => r.reached[i])));
    rows.forEach((r, i) => {
      const samePartyOrder = order.filter((o) => o.party === r.party);
      cache!.set(`${r.m.member_id}/${session}/${chamber}`, {
        session, chamber, party: r.party, bills: r.own, resolutions: r.res, reached: r.reached,
        score: scores[i] === null ? null : Math.round(scores[i]! * 100) / 100,
        rank: scored ? order.findIndex((o) => o.i === i) + 1 : null, of: rows.length,
        partyRank: scored ? samePartyOrder.findIndex((o) => o.i === i) + 1 : null, partyOf: samePartyOrder.length,
        median: med,
      });
    });
  }
  return cache;
}

/** A member's stats for every session they sat in, newest first. */
export function memberSessions(m: Member): SessionStats[] {
  const all = lawmaking();
  return m.terms.map((t) => all.get(`${m.member_id}/${t.session_year}/${t.chamber}`)).filter((x): x is SessionStats => !!x)
    .sort((a, b) => b.session.localeCompare(a.session));
}

/** Co-sponsorship across party lines, from every bill the member sponsored. */
let partyIdx: Map<string, string> | null = null;
function partyIn(id: string | undefined, session: string, chamber: Chamber) {
  if (!partyIdx) {
    partyIdx = new Map();
    for (const m of getStore().members.values()) for (const t of m.terms) if (t.party) partyIdx.set(`${m.member_id}/${t.session_year}/${t.chamber}`, t.party);
  }
  return id ? partyIdx.get(`${id}/${session}/${chamber}`) : undefined;
}
export function aisle(m: Member) {
  const { members, sponsoredBy } = getStore();
  let co = 0, coOther = 0, own = 0, ownWithOther = 0;
  const partners = new Map<string, number>();
  for (const { bill: b, role } of sponsoredBy.get(m.member_id) ?? []) {
    const sp = b.sponsors ?? [];
    const myParty = partyIn(m.member_id, b.session_year, b.chamber);
    if (role === "co") {
      co++;
      const primeParty = partyIn(b.prime_sponsor, b.session_year, b.chamber);
      if (myParty && primeParty && primeParty !== myParty) coOther++;
      if (b.prime_sponsor) partners.set(b.prime_sponsor, (partners.get(b.prime_sponsor) ?? 0) + 1);
    } else {
      own++;
      if (myParty && sp.some((s) => { const p = partyIn(s.member_id, b.session_year, b.chamber); return s.role === "co" && p && p !== myParty; })) ownWithOther++;
      for (const s of sp) if (s.role === "co") partners.set(s.member_id, (partners.get(s.member_id) ?? 0) + 1);
    }
  }
  const top = [...partners.entries()].filter(([id]) => id !== m.member_id).sort((a, b) => b[1] - a[1]).slice(0, 8)
    .map(([id, n]) => ({ id, n, name: members.get(id)?.full_name ?? id, party: members.get(id)?.terms.at(-1)?.party }));
  return { co, coOther, own, ownWithOther, top };
}

/** Prime and co-sponsored bills by subject area, all sessions. */
export function byArea(m: Member) {
  const counts = new Map<string, { prime: number; co: number }>();
  for (const { bill: b, role } of getStore().sponsoredBy.get(m.member_id) ?? []) {
    const a = areaOf(b)?.area_id ?? "other";
    if (!counts.has(a)) counts.set(a, { prime: 0, co: 0 });
    counts.get(a)![role === "prime" ? "prime" : "co"]++;
  }
  return [...counts.entries()].map(([id, c]) => ({ id, ...c, total: c.prime + c.co })).sort((a, b) => b.total - a.total);
}
