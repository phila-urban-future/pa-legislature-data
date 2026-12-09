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

/** What one member's vote is called: a member votes Aye or Nay; the totals are Ayes and Nays. */
export const VOTE_LABEL: Record<string, string> = { Ayes: "Aye", Nays: "Nay", Excused: "Excused", "Not voting": "Not voting" };

/**
 * A title a reader can scan. The memo title the sponsor circulated is plain language ("Prescription Privileges
 * for Psychologists"), so it comes first. Without one, an official title like "An Act amending the act of ... known
 * as the X Law, providing for Y." is shortened to "Y (X Law)"; anything that doesn't fit that shape is left whole.
 */
export function plainTitle(bill: Bill): string {
  if (bill.cosponsorship_memo_title) return bill.cosponsorship_memo_title.trim();
  const t = bill.title.trim();
  const provides = t.match(/(?:^|[,;] )(?:further )?providing for (.+?)\.?$/i);
  const law = t.match(/(?:known as|referred to as) (?:the )?(.+?)(?:,| in | providing|$)/i);
  if (provides && /^an act amending/i.test(t)) {
    const what = provides[1].replace(/^./, (c) => c.toUpperCase());
    return law ? `${what} (${law[1].replace(/\.$/, "")})` : what;
  }
  return t;
}
