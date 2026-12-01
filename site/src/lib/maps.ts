// Turns a roll call or a sponsor list into per-district map entries.
import { type Bill, type Chamber, type RollCall, getStore, mapForSession, termFor } from "./data";

export const VOTE_COLORS = { Ayes: "#1b9e77", Nays: "#d95f02", Excused: "#9ca3af", "Not voting": "#9ca3af" } as const;
export const PARTY_STROKE: Record<string, string> = { D: "#1d4ed8", R: "#b91c1c" };
export const PRIME_FILL = "#6d28d9";
export const COSPONSOR_FILL = "#a78bfa";
export const EMPTY_FILL = "#e5e7eb";

export interface MapEntry { fill: string; stroke?: string; label: string; name?: string; party?: string; href?: string }
export interface MapSpec { chamber: Chamber; map: string; entries: Record<string, MapEntry>; unplaced: string[] }

const memberHref = (id: string) => `/members/${id}/`;

export function voteMap(bill: Bill, rc: RollCall): MapSpec {
  const { members } = getStore();
  const entries: Record<string, MapEntry> = {};
  const unplaced: string[] = [];
  for (const [id, vote] of Object.entries(rc.votes)) {
    const m = members.get(id);
    const t = termFor(m, bill.session_year, rc.chamber);
    if (!t?.district) { unplaced.push(m?.full_name ?? id); continue; }
    entries[t.district] = {
      fill: VOTE_COLORS[vote], stroke: PARTY_STROKE[t.party ?? ""], label: vote,
      name: m?.full_name ?? id, party: t.party, href: memberHref(id),
    };
  }
  return { chamber: rc.chamber, map: mapForSession(bill.session_year), entries, unplaced };
}

export function sponsorMap(bill: Bill): MapSpec {
  const { members } = getStore();
  const entries: Record<string, MapEntry> = {};
  const unplaced: string[] = [];
  for (const s of bill.sponsors ?? []) {
    const m = members.get(s.member_id);
    const t = termFor(m, bill.session_year, bill.chamber);
    if (!t?.district) { unplaced.push(m?.full_name ?? s.palegis_name ?? s.member_id); continue; }
    entries[t.district] = {
      fill: s.role === "prime" ? PRIME_FILL : COSPONSOR_FILL, stroke: PARTY_STROKE[t.party ?? ""],
      label: s.role === "prime" ? "Prime sponsor" : "Co-sponsor",
      name: m?.full_name ?? s.member_id, party: t.party, href: memberHref(s.member_id),
    };
  }
  return { chamber: bill.chamber, map: mapForSession(bill.session_year), entries, unplaced };
}
