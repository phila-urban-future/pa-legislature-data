// Compact index of one session's bills, fetched by the bills page for filtering.
// One file per session keeps the download small as sessions are added.
import type { APIRoute } from "astro";
import { areaOf, billLabel, getStore, lastAction } from "../../../lib/data";
import { stageOf } from "../../../lib/stage";

export function getStaticPaths() {
  return getStore().sessions.map((session) => ({ params: { session } }));
}

export const GET: APIRoute = ({ params }) => {
  const { bills, members } = getStore();
  const rows = bills.filter((b) => b.session_year === params.session).map((b) => {
    const s = stageOf(b);
    return [
      b.session_year, b.bill_id, billLabel(b.bill_id), b.title, b.chamber, b.type, b.outcome,
      s.label, s.tone, s.step,
      b.prime_sponsor ? members.get(b.prime_sponsor)?.full_name ?? b.prime_sponsor : "",
      (b.sponsors ?? []).length, b.roll_calls?.length ?? 0, lastAction(b)?.date ?? "", areaOf(b)?.area_id ?? "",
    ];
  });
  return new Response(JSON.stringify({
    fields: ["session", "id", "label", "title", "chamber", "type", "outcome", "stage", "tone", "step", "prime", "sponsors", "rollCalls", "lastDate", "area"],
    rows,
  }), { headers: { "content-type": "application/json" } });
};
