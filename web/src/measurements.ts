import type { Case } from "./domain";
import {
  milliseconds,
  record,
  text,
  validCheck,
  type Findings,
  type LocalCheck,
} from "./localCheck";
import { relations } from "./wording";

type Side = "supports" | "opposes" | "unresolved";
export type MeasurementCheck = {
  id: string;
  model: keyof typeof relations;
  rule: Side;
  decision: Side;
  excerpt: string | null;
  reason: string;
  missing: string[];
  matched: string[];
  calculation: string | null;
};
export type Measurements = LocalCheck & {
  rules: Findings;
  checks: MeasurementCheck[];
  spans: { label: string; ms: number }[];
};

function side(findings: Findings, id: string): Side {
  if (findings.support.includes(id)) return "supports";
  if (findings.opposing.includes(id)) return "opposes";
  return "unresolved";
}

export function matchesMeasurements(
  data: unknown,
  item: Case,
): data is Measurements {
  if (
    !validCheck(data, item, "rules") ||
    !Array.isArray(data.spans) ||
    !data.spans.every(
      (step) => record(step) && text(step.label) && milliseconds(step.ms),
    )
  )
    return false;
  const passages = new Map(item.passages.map((p) => [p.id, p.text]));
  return data.checks.every(
    (entry) =>
      text(entry.model) &&
      Object.hasOwn(relations, entry.model) &&
      entry.rule === side(data.rules, entry.id) &&
      entry.decision === side(data.assisted, entry.id) &&
      (entry.excerpt === null ||
        (text(entry.excerpt) &&
          passages.get(entry.id)?.includes(entry.excerpt))) &&
      (entry.calculation === null || text(entry.calculation)) &&
      Array.isArray(entry.matched) &&
      entry.matched.every(text) &&
      Array.isArray(entry.missing) &&
      entry.missing.every(text),
  );
}

// An inconclusive reading is not itself a contrary measurement.
export function difference({ model, rule }: MeasurementCheck) {
  if (rule === "unresolved")
    return model === "supports" || model === "opposes" ? "Model only" : null;
  if (model === "uncertain") return "Rules only";
  return model === rule ? null : "Disagreement";
}
