import { type Bill, type RollCall, type VoteValue, getStore, termFor } from "./data";

export interface RollCallRow { bill: Bill; rc: RollCall }
/** Every roll call in the record, newest first; undated committee votes last. */
export function allRollCalls(): RollCallRow[] {
  return getStore().bills.flatMap((bill) => (bill.roll_calls ?? []).map((rc) => ({ bill, rc })))
    .sort((a, b) => (b.rc.date ?? "").localeCompare(a.rc.date ?? "") || b.bill.session_year.localeCompare(a.bill.session_year));
}

/** Ayes/Nays by party, from each member's seat in that session. */
export function partySplit(bill: Bill, rc: RollCall) {
  const { members } = getStore();
  const out: Record<string, { Ayes: number; Nays: number }> = {};
  for (const [id, v] of Object.entries(rc.votes)) {
    if (v !== "Ayes" && v !== "Nays") continue;
    const p = termFor(members.get(id), bill.session_year, rc.chamber)?.party ?? "?";
    out[p] ??= { Ayes: 0, Nays: 0 };
    out[p][v]++;
  }
  return out;
}

/** True when the member voted against most of their own party on this roll call. */
export function againstParty(bill: Bill, rc: RollCall, memberId: string, vote: VoteValue): boolean {
  if (vote !== "Ayes" && vote !== "Nays") return false;
  const p = termFor(getStore().members.get(memberId), bill.session_year, rc.chamber)?.party;
  if (!p) return false;
  const s = partySplit(bill, rc)[p];
  if (!s || s.Ayes === s.Nays) return false;
  return (s.Ayes > s.Nays ? "Ayes" : "Nays") !== vote;
}
