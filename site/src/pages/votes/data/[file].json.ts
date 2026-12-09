// One session's roll calls in a compact form, for the filters on /votes/. Two files per session, floor and
// committee, so the default view loads only the floor votes and the list never ships all 34,000 roll calls.
// Floor votes are one character per member in `spans`, committee votes are sparse "index+code" pairs.
import type { APIRoute } from "astro";
import { areaOf, billLabel, cap, committeeName, getStore, rollCallId, termFor } from "../../../lib/data";
import { allRollCalls, partySplit, plainTitle } from "../../../lib/votes";

const KINDS = ["floor", "committee"] as const;
export function getStaticPaths() {
  return getStore().sessions.flatMap((s) => KINDS.map((k) => ({ params: { file: `${s}-${k}` } })));
}

const CODE: Record<string, string> = { Ayes: "A", Nays: "N", Excused: "E", "Not voting": "X" };

/** The members who voted in a session, grouped by chamber, so every member has one fixed index. */
const rosters = new Map<string, { people: [string, string, string, string][]; index: Map<string, number>; spans: Record<string, [number, number]> }>();
function rosterFor(session: string) {
  const hit = rosters.get(session);
  if (hit) return hit;
  const { members } = getStore();
  const people: [string, string, string, string][] = [];
  const index = new Map<string, number>();
  const spans: Record<string, [number, number]> = {};
  for (const chamber of ["house", "senate"] as const) {
    const ids = new Set<string>();
    for (const { bill, rc } of allRollCalls()) if (bill.session_year === session && rc.chamber === chamber) for (const id of Object.keys(rc.votes)) ids.add(id);
    const start = people.length;
    for (const id of [...ids].sort()) {
      const m = members.get(id);
      index.set(id + chamber, people.length);
      people.push([id, m?.full_name ?? id, termFor(m, session, chamber)?.party ?? "", chamber[0]]);
    }
    spans[chamber[0]] = [start, people.length];
  }
  const r = { people, index, spans };
  rosters.set(session, r);
  return r;
}

export const GET: APIRoute = ({ params }) => {
  const [session, kind] = params.file!.split("-");
  const { members } = getStore();
  const { people, index, spans } = rosterFor(session);
  const rows = allRollCalls().filter((x) => x.bill.session_year === session && (x.rc.kind === "floor") === (kind === "floor")).map(({ bill, rc }) => {
    let v: string;
    if (rc.kind === "floor") {
      const [a, b] = spans[rc.chamber[0]];
      const chars = new Array(b - a).fill("-");
      for (const [id, vote] of Object.entries(rc.votes)) chars[index.get(id + rc.chamber)! - a] = CODE[vote] ?? "X";
      v = chars.join("");
    } else {
      v = Object.entries(rc.votes).map(([id, vote]) => `${index.get(id + rc.chamber)}${CODE[vote] ?? "X"}`).join(",");
    }
    const ps = partySplit(bill, rc);
    return {
      id: rollCallId(rc), b: bill.bill_id, bl: billLabel(bill.bill_id), t: plainTitle(bill), a: areaOf(bill)?.area_id ?? "",
      c: rc.chamber[0], k: rc.kind === "floor" ? "f" : "c",
      w: rc.kind === "floor" ? `${cap(rc.chamber)} floor` : `${cap(rc.chamber)} ${committeeName(rc.chamber, rc.committee_code, session)}`,
      d: rc.date ?? "", m: rc.motion ?? "",
      y: Object.values(rc.votes).filter((x) => x === "Ayes").length, n: Object.values(rc.votes).filter((x) => x === "Nays").length,
      ps: Object.fromEntries(Object.entries(ps).map(([p, s]) => [p, [s.Ayes, s.Nays]])),
      s: bill.prime_sponsor ? members.get(bill.prime_sponsor)?.full_name ?? "" : "", v,
    };
  });
  return new Response(JSON.stringify({ session, people, spans, rows }), { headers: { "Content-Type": "application/json" } });
};
