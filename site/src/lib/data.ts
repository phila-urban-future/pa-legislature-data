// Reads the gitsheets store (the TOML records one level up) at build time and
// builds the indexes the pages need. Nothing here is editorial: every value
// is either a field from a record or computed from fields in records.
//
// PA_DATA_DIR points at a checkout of pa-legislature-data; it defaults to the
// repository this site lives in.

import fs from "node:fs";
import path from "node:path";
import { parse } from "smol-toml";

export type Chamber = "house" | "senate";
export type VoteValue = "Ayes" | "Nays" | "Excused" | "Not voting";

export interface Sponsor { member_id: string; palegis_name?: string; role: "prime" | "co"; seq: number }
export interface Action {
  seq: number; date?: string; chamber?: Chamber | "governor"; body?: string;
  action?: string; pn?: string; tally?: string; full_action: string;
}
export interface RollCall {
  chamber: Chamber; kind: "floor" | "committee"; committee_code?: number; rc_number?: number;
  date?: string; motion?: string; tally: string; url: string; note?: string;
  votes: Record<string, VoteValue>; palegis_names?: Record<string, string>;
}
export interface Bill {
  bill_id: string; session_year: string; special_session?: number; palegis_id: string;
  chamber: Chamber; type: string; title: string; status?: string;
  outcome: "passed" | "vetoed" | "died" | "pending"; act_number?: number; url: string;
  cosponsorship_memo_url?: string; cosponsorship_memo_title?: string;
  prime_sponsor?: string; sponsors?: Sponsor[];
  printers_numbers?: { seq: number; pn: string; pdf_url?: string }[];
  actions?: Action[];
  amendments?: { number: string; chamber?: Chamber; date?: string; amends_pn?: string; url?: string }[];
  roll_calls?: RollCall[];
}
export interface Term { chamber: Chamber; district?: string; map?: string; party?: string; session_year: string }
export interface Member {
  member_id: string; full_name: string; palegis_bio_id?: string; palegis_names: string[];
  terms: Term[]; note?: string;
}
export interface District {
  district_id: string; map: string; chamber: Chamber; district: string;
  population?: number; land_area_sq_mi?: number;
  top_counties?: { name: string; geoid?: string; population_share?: number }[];
  top_municipalities?: { name: string; class?: string; population_share?: number }[];
  municipal_class_shares?: Record<string, number>;
  overlapping_districts?: { chamber: Chamber; district: string; share_of_house_district?: number; share_of_senate_district?: number }[];
  facts?: Record<string, number>; facts_source?: string;
}
export interface Committee { chamber: Chamber; code: number; sessions: { name: string; session_year: string; url: string }[] }

export const DATA_DIR = path.resolve(process.env.PA_DATA_DIR ?? path.join(process.cwd(), ".."));

function walk(dir: string): string[] {
  if (!fs.existsSync(dir)) return [];
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
    e.isDirectory() ? walk(path.join(dir, e.name)) : e.name.endsWith(".toml") ? [path.join(dir, e.name)] : []);
}
const readSheet = <T>(name: string): T[] =>
  walk(path.join(DATA_DIR, name)).map((f) => parse(fs.readFileSync(f, "utf8")) as unknown as T);

/** The session a map applies to. The 2022 map is used from the 2023-24 session on. */
export const mapForSession = (session_year: string) => (Number(session_year) >= 2023 ? "2022" : "2012");
export const sessionLabel = (y: string) => `${y}–${String(Number(y) + 1).slice(2)}`;

export const billKey = (b: Pick<Bill, "session_year" | "bill_id">) => `${b.session_year}/${b.bill_id}`;
export const billLabel = (id: string) => {
  const m = id.match(/^(hb|sb|hr|sr)(\d+)(-ss(\d+))?$/);
  if (!m) return id.toUpperCase();
  return `${m[1].toUpperCase()} ${m[2]}${m[4] ? ` (Special Session ${m[4]})` : ""}`;
};
export const isResolution = (b: Bill) => /Resolution/.test(b.type);

interface Store {
  bills: Bill[];
  billsByKey: Map<string, Bill>;
  members: Map<string, Member>;
  districts: Map<string, District>; // key: map/district_id
  committees: Map<string, Committee>; // key: chamber/code
  sponsoredBy: Map<string, { bill: Bill; role: "prime" | "co" }[]>;
  votesBy: Map<string, { bill: Bill; rc: RollCall; vote: VoteValue }[]>;
  sessions: string[];
}

let store: Store | null = null;
export function getStore(): Store {
  if (store) return store;
  const bills = readSheet<Bill>("bills").sort(
    (a, b) => b.session_year.localeCompare(a.session_year) || a.bill_id.localeCompare(b.bill_id, "en", { numeric: true }));
  const members = new Map(readSheet<Member>("members").map((m) => [m.member_id, m]));
  const districts = new Map(readSheet<District>("districts").map((d) => [`${d.map}/${d.district_id}`, d]));
  const committees = new Map(readSheet<Committee>("committees").map((c) => [`${c.chamber}/${c.code}`, c]));
  const sponsoredBy = new Map<string, { bill: Bill; role: "prime" | "co" }[]>();
  const votesBy = new Map<string, { bill: Bill; rc: RollCall; vote: VoteValue }[]>();
  for (const bill of bills) {
    for (const s of bill.sponsors ?? []) {
      if (!sponsoredBy.has(s.member_id)) sponsoredBy.set(s.member_id, []);
      sponsoredBy.get(s.member_id)!.push({ bill, role: s.role });
    }
    for (const rc of bill.roll_calls ?? []) {
      for (const [id, vote] of Object.entries(rc.votes)) {
        if (!votesBy.has(id)) votesBy.set(id, []);
        votesBy.get(id)!.push({ bill, rc, vote });
      }
    }
  }
  const sessions = [...new Set(bills.map((b) => b.session_year))].sort().reverse();
  store = { bills, billsByKey: new Map(bills.map((b) => [billKey(b), b])), members, districts, committees, sponsoredBy, votesBy, sessions };
  return store;
}

/** The seat a member held in a chamber during a session, if known. */
export function termFor(m: Member | undefined, session_year: string, chamber?: Chamber): Term | undefined {
  if (!m) return undefined;
  return m.terms.find((t) => t.session_year === session_year && (!chamber || t.chamber === chamber))
    ?? (chamber ? undefined : m.terms[m.terms.length - 1]);
}

export function committeeName(chamber: Chamber, code: number | undefined, session_year: string): string {
  if (code == null) return "committee";
  const c = getStore().committees.get(`${chamber}/${code}`);
  const s = c?.sessions.find((x) => x.session_year === session_year) ?? c?.sessions[c.sessions.length - 1];
  return s ? titleCase(s.name) : `committee ${code}`;
}

export const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
/** palegis prints committee names in capitals; display them in title case. */
export function titleCase(s: string): string {
  const small = new Set(["and", "of", "the", "on", "for", "to", "in"]);
  return s.toLowerCase().split(/\s+/).map((w, i) => (i > 0 && small.has(w) ? w : cap(w))).join(" ");
}

/** Votes counted from the per-member record, in a fixed order. */
export function countVotes(rc: RollCall) {
  const c = { Ayes: 0, Nays: 0, Excused: 0, "Not voting": 0 } as Record<VoteValue, number>;
  for (const v of Object.values(rc.votes)) c[v]++;
  return c;
}

/** "Floor vote, June 1, 2026" or "House Appropriations committee vote". */
export function rollCallLabel(bill: Bill, rc: RollCall): string {
  if (rc.kind === "floor") return `${cap(rc.chamber)} floor${rc.date ? `, ${fmtDate(rc.date)}` : ""}`;
  return `${cap(rc.chamber)} ${committeeName(rc.chamber, rc.committee_code, bill.session_year)}${rc.date ? `, ${fmtDate(rc.date)}` : ""}`;
}

/** Stable id for anchors: floor-house-1094 / cmte-senate-3-28. */
export function rollCallId(rc: RollCall): string {
  const n = rc.rc_number ?? rc.url.match(/(?:rcNum|rollcallid)=(\d+)/i)?.[1] ?? "x";
  return rc.kind === "floor" ? `floor-${rc.chamber}-${n}` : `cmte-${rc.chamber}-${rc.committee_code ?? "x"}-${n}`;
}

export function fmtDate(iso?: string): string {
  if (!iso) return "";
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });
}

/** Most recent dated action. "(Remarks see ... Journal Page ...)" rows are
 *  skipped: their date is when the journal was posted, often months later. */
export function lastAction(b: Bill): Action | undefined {
  const dated = (b.actions ?? []).filter((a) => a.date && !a.full_action.startsWith("(Remarks"));
  return dated.sort((x, y) => x.date!.localeCompare(y.date!) || x.seq - y.seq).at(-1) ?? b.actions?.at(-1);
}
export const firstActionDate = (b: Bill) => (b.actions ?? []).map((a) => a.date).filter(Boolean).sort()[0];

/** Path of the district page for a seat, or null when that map's districts aren't in the record. */
export function districtPath(t: Term): string | null {
  if (!t.district) return null;
  const map = t.map ?? mapForSession(t.session_year);
  return getStore().districts.has(`${map}/${t.chamber}-${t.district}`) ? `/districts/${map}/${t.chamber}-${t.district}/` : null;
}

/** The newest session any member holds a seat in: 2027 once the new session is seated,
 *  even before it has bills. Seat holders and the nesting use it. */
export function seatSession(): string {
  let s = "";
  for (const m of getStore().members.values()) for (const t of m.terms) if (t.session_year > s) s = t.session_year;
  return s;
}

let holders: Map<string, { member: Member; term: Term }> | null = null;
/** Who held a seat in a session: key chamber/district/session. */
export function holderOf(chamber: Chamber, district: string, session_year: string) {
  if (!holders) {
    holders = new Map();
    for (const m of getStore().members.values())
      for (const t of m.terms) if (t.district) holders.set(`${t.chamber}/${t.district}/${t.session_year}`, { member: m, term: t });
  }
  return holders.get(`${chamber}/${district}/${session_year}`);
}

// ---------------------------------------------------------------- subject areas
// taxonomy/bill_areas.csv: one computed subject area per bill (rules in taxonomy/rules.py).
// Not editorial: the area comes from the statute amended, the act named, title words and the committee.
export interface Area { id: string; name: string }
export interface BillArea { area_id: string; area2_id?: string; score: number; basis: string }

function readCsv(file: string): Record<string, string>[] {
  if (!fs.existsSync(file)) return [];
  const rows: string[][] = [];
  for (const line of fs.readFileSync(file, "utf8").split(/\r?\n/)) {
    if (!line) continue;
    const out: string[] = []; let cur = ""; let q = false;
    for (let i = 0; i < line.length; i++) {
      const c = line[i];
      if (q) { if (c === '"' && line[i + 1] === '"') { cur += '"'; i++; } else if (c === '"') q = false; else cur += c; }
      else if (c === '"') q = true; else if (c === ",") { out.push(cur); cur = ""; } else cur += c;
    }
    out.push(cur); rows.push(out);
  }
  const [head, ...body] = rows;
  return body.map((r) => Object.fromEntries(head.map((h, i) => [h, r[i] ?? ""])));
}

let areaCache: { areas: Area[]; byBill: Map<string, BillArea> } | null = null;
export function areas() {
  if (areaCache) return areaCache;
  const tax = path.join(DATA_DIR, "taxonomy");
  const list = readCsv(path.join(tax, "shared_areas.csv")).map((r) => ({ id: r.area_id, name: r.area }));
  const byBill = new Map(readCsv(path.join(tax, "bill_areas.csv")).map((r) => [`${r.session_year}/${r.bill_id}`,
    { area_id: r.area_id, area2_id: r.area2_id || undefined, score: Number(r.score), basis: r.basis }]));
  areaCache = { areas: list, byBill };
  return areaCache;
}
export const areaOf = (b: Bill) => areas().byBill.get(billKey(b));
export const areaName = (id?: string) => areas().areas.find((a) => a.id === id)?.name ?? id ?? "";

/** The main county of a seat's district, for sessions on a map in the record. */
export function countyOf(chamber: Chamber, district: string | undefined, session_year: string): string | undefined {
  if (!district) return undefined;
  return getStore().districts.get(`${mapForSession(session_year)}/${chamber}-${district}`)?.top_counties?.[0]?.name;
}
export const VOTE_ORDER: Record<string, number> = { Ayes: 0, Nays: 1, Excused: 2, "Not voting": 3 };

/** "Zimmerman, David" for sorting people by last name; suffixes (Jr., III) are skipped. */
export function sortName(full: string): string {
  const parts = full.replace(/,/g, "").split(/\s+/).filter(Boolean);
  const suffix = /^(jr\.?|sr\.?|ii|iii|iv)$/i;
  let i = parts.length - 1;
  while (i > 0 && suffix.test(parts[i])) i--;
  return `${parts[i]}, ${parts.slice(0, i).join(" ")}`.toLowerCase();
}

// ---------------------------------------------------------------- memos and leadership
export interface MemoSponsor { member_id?: string; palegis_name?: string; palegis_bio_id?: string; party?: string; district?: string; role?: string; seq: number }
export interface Memo {
  memo_id: string; session_year: string; chamber: Chamber; title: string; circulated_utc: string; circulated_date: string;
  circulated_to?: string; prime_sponsor?: string; sponsors: MemoSponsor[]; text: string; introduced_as?: string; url: string;
}
export interface Post {
  session_year: string; chamber: Chamber; post_id: string; caucus: string; role: string;
  status: "Announced" | "Expected" | "Contested" | "Not announced" | "Elected";
  member_id?: string; holder_name?: string; district?: string; source: string; source_date: string; as_of: string; note?: string;
}
let memoCache: Memo[] | null = null;
export function memos(): Memo[] {
  memoCache ??= readSheet<Memo>("memos").sort((a, b) => b.circulated_utc.localeCompare(a.circulated_utc));
  return memoCache;
}
let postCache: Post[] | null = null;
export function leadership(): Post[] {
  postCache ??= readSheet<Post>("leadership");
  return postCache;
}
/** The memo a bill was circulated as: by introduced_as, else by the memoID in the bill's memo link. */
export function memoForBill(b: Bill): Memo | undefined {
  const id = b.cosponsorship_memo_url?.match(/memoID=(\d+)/)?.[1];
  return memos().find((m) => (m.session_year === b.session_year && m.introduced_as === b.bill_id) || (id && m.memo_id === id));
}
