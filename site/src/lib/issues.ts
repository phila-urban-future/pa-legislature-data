// Helpers for the subject-area (Issues) pages.
import { type Bill, areaOf, areas, getStore } from "./data";
import { stageOf } from "./stage";

/** "the statute it amends (Title 75), its committee" from a basis like "title75;committee". */
export function basisText(basis: string): string {
  const part = (b: string) =>
    b.startsWith("title") ? `the statute it amends (Title ${b.slice(5)})`
    : b === "act" ? "the act it amends"
    : b === "words" ? "words in its title"
    : b === "committee" ? "its committee"
    : b === "honor" ? "it only honors or recognizes"
    : b === "constitution" ? "the constitutional article it amends"
    : b;
  return [...new Set(basis.split(";").filter(Boolean))].map(part).join(", ");
}

/** Areas in the order of shared_areas.csv, with the bills of one session in each. */
export function areasForSession(session: string) {
  const bills = getStore().bills.filter((b) => b.session_year === session);
  return areas().areas
    .filter((a) => a.id !== "city_property")
    .map((a) => {
      const inArea = bills.filter((b) => areaOf(b)?.area_id === a.id);
      const stages = inArea.map((b) => stageOf(b));
      return {
        area: a,
        bills: inArea,
        count: inArea.length,
        passedChamber: stages.filter((s) => s.passed.length > 0).length,
        law: inArea.filter((b) => b.outcome === "passed").length,
      };
    });
}

export const isCeremonial = (b: Bill) => areaOf(b)?.area_id === "ceremonial";
