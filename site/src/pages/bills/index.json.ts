// Compact index of every bill, fetched by the bills page for filtering.
import { billLabel, getStore, lastAction } from "../../lib/data";
import { stageOf } from "../../lib/stage";

export function GET() {
  const { bills, members } = getStore();
  const rows = bills.map((b) => {
    const s = stageOf(b);
    return [
      b.session_year, b.bill_id, billLabel(b.bill_id), b.title, b.chamber, b.type, b.outcome,
      s.label, s.tone, s.step,
      b.prime_sponsor ? members.get(b.prime_sponsor)?.full_name ?? b.prime_sponsor : "",
      (b.sponsors ?? []).length, b.roll_calls?.length ?? 0, lastAction(b)?.date ?? "",
    ];
  });
  return new Response(JSON.stringify({
    fields: ["session", "id", "label", "title", "chamber", "type", "outcome", "stage", "tone", "step", "prime", "sponsors", "rollCalls", "lastDate"],
    rows,
  }), { headers: { "content-type": "application/json" } });
}
