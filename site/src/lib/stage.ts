// Where a bill stands, computed from its action history. palegis's own
// `status` is the last action's text; this turns the action list into a
// position on the path every bill takes, so bills can be grouped and
// compared. It reads the action text and nothing else.

import { type Bill, type Chamber, cap, isResolution, titleCase } from "./data";

export type Tone = "law" | "active" | "warm" | "stalled" | "dead";
export interface Stage {
  /** Short label, e.g. "In Senate Urban Affairs and Housing". */
  label: string;
  /** 0 introduced · 1 in committee · 2 reported to the floor · 3 passed one chamber · 4 passed both · 5 law. */
  step: number;
  tone: Tone;
  /** Chamber the bill is in now (the last chamber with an action). */
  where?: Chamber;
  committee?: string;
  passed: Chamber[];
}

const FINAL = /final passage/i;
const REFER = /^(Referred to|Re-referred to|Re-committed to)/i;
const REPORT = /^(Reported|Re-reported)/i;
const TABLE = /^Laid on the table/i;
const UNTABLE = /^Removed from table/i;

export function stageOf(b: Bill): Stage {
  const actions = [...(b.actions ?? [])].sort((x, y) => x.seq - y.seq);
  const passed: Chamber[] = [];
  let where: Chamber | undefined;
  let committee: string | undefined;
  let reported = false;
  let tabled = false;
  for (const a of actions) {
    const text = a.action ?? a.full_action;
    if (a.chamber === "house" || a.chamber === "senate") {
      if (a.chamber !== where) { where = a.chamber; committee = undefined; reported = false; tabled = false; }
      if (REFER.test(text)) { committee = a.body; reported = false; }
      else if (REPORT.test(text)) { committee = undefined; reported = true; }
      else if (TABLE.test(text)) tabled = true;
      else if (UNTABLE.test(text)) tabled = false;
      if (FINAL.test(text) && !passed.includes(a.chamber)) passed.push(a.chamber);
      if (isResolution(b) && /^Adopted/i.test(text) && !passed.includes(a.chamber)) passed.push(a.chamber);
    }
  }
  const resolution = isResolution(b);

  if (b.outcome === "passed") {
    return { label: resolution ? "Adopted" : `Became law${b.act_number ? ` · Act ${b.act_number}` : ""}`, step: 5, tone: "law", where, passed };
  }
  if (b.outcome === "vetoed") return { label: "Vetoed", step: 4, tone: "dead", where, passed };

  let label: string;
  let step: number;
  let tone: Tone;
  const W = where ? cap(where) : "";
  if (passed.length >= 2) { label = "Passed both chambers"; step = 4; tone = "active"; }
  else if (committee) {
    label = `${passed.length ? `Passed ${cap(passed[0])}, in ` : "In "}${W} ${titleCase(committee)}`;
    step = passed.length ? 3 : 1; tone = passed.length ? "active" : "stalled";
  } else if (passed.length === 1 && where && !passed.includes(where)) {
    label = `Passed ${cap(passed[0])}, in ${W}`; step = 3; tone = "active";
  } else if (passed.length === 1) {
    label = `Passed ${cap(passed[0])}`; step = 3; tone = "active";
  } else if (tabled) { label = `On the ${W} table`; step = 2; tone = "warm"; }
  else if (reported) { label = `On the ${W} floor`; step = 2; tone = "warm"; }
  else { label = actions.length ? `Introduced in ${cap(b.chamber)}` : "Introduced"; step = 0; tone = "stalled"; }

  if (b.outcome === "died") return { label: `Died · ${label.charAt(0).toLowerCase()}${label.slice(1)}`, step, tone: "dead", where, committee, passed };
  return { label, step, tone, where, committee, passed };
}

export const STEP_LABELS_BILL = ["Introduced", "Committee", "Floor", "Passed one chamber", "Passed both", "Law"];
export const STEP_LABELS_RES = ["Introduced", "Committee", "Floor", "Adopted"];
