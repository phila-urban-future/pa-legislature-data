// The daily memo blog. A post exists for a date only if src/data/blog/<date>.toml says approved = true (see
// src/data/blog/README.md); BLOG_PREVIEW=1 also builds unapproved days as drafts so they can be read first.
// Everything in a post is counted from that day's memo records.
import { parse } from "smol-toml";
import { memos, type Memo } from "./data";

const files = import.meta.glob("../data/blog/*.toml", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
const PREVIEW = process.env.BLOG_PREVIEW === "1";
const MIN_DAY = 10; // a day with fewer memos than this has no draft unless approved

export interface Post { date: string; approved: boolean; note?: string; memos: Memo[] }

const approvals = new Map<string, { approved: boolean; note?: string }>();
for (const [p, raw] of Object.entries(files)) {
  const date = p.match(/(\d{4}-\d{2}-\d{2})\.toml$/)?.[1];
  if (!date) continue;
  const t = parse(raw) as { approved?: boolean; note?: string };
  approvals.set(date, { approved: t.approved === true, note: t.note?.trim() || undefined });
}

export function posts(): Post[] {
  const byDay = new Map<string, Memo[]>();
  for (const m of memos()) byDay.set(m.circulated_date, [...(byDay.get(m.circulated_date) ?? []), m]);
  const out: Post[] = [];
  for (const [date, ms] of byDay) {
    const a = approvals.get(date);
    const approved = a?.approved === true;
    if (!approved && !(PREVIEW && ms.length >= MIN_DAY)) continue;
    out.push({ date, approved, note: a?.note, memos: ms });
  }
  return out.sort((a, b) => b.date.localeCompare(a.date));
}

export const weekday = (iso: string) =>
  new Date(iso + "T12:00:00Z").toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric", timeZone: "UTC" });
