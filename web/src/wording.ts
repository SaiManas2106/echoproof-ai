import type { Case } from "./domain";
import {
  record,
  text,
  validCheck,
  type Findings,
  type LocalCheck,
} from "./localCheck";

export const relations = {
  supports: "Supports the claim",
  opposes: "Opposes the claim",
  different: "Different conditions or result",
  cites: "Cites another source",
  uncertain: "Unclear evidence",
};
export const actions = {
  kept: "Kept",
  suggest: "Suggested",
  challenge: "Challenged",
  withhold: "Withheld",
  exclude: "Excluded",
};
const fields = { method: "Method", setting: "Setting", result: "Result" };
type Field = keyof typeof fields;
type Measurement = {
  label: string;
  value: string;
  sentence: string;
  selected: boolean;
};
type Check = Record<Field, string | null> & {
  id: string;
  relation: keyof typeof relations;
  action: keyof typeof actions;
  reason: string;
  columns?: Measurement[];
};
export type Wording = LocalCheck & {
  baseline: Findings;
  checks: Check[];
};

function validMeasurements(
  columns: unknown,
  original: string,
  result: unknown,
) {
  if (!Array.isArray(columns)) return false;
  for (const column of columns) {
    if (
      !record(column) ||
      !text(column.sentence) ||
      !original.includes(column.sentence) ||
      !text(column.label) ||
      !column.sentence.includes(column.label) ||
      !text(column.value) ||
      !column.sentence.includes(column.value) ||
      column.selected !== (column.sentence === result)
    )
      return false;
  }
  return true;
}

export function matchesPacket(data: unknown, item: Case): data is Wording {
  if (!validCheck(data, item, "baseline")) return false;
  const passages = new Map(item.passages.map((p) => [p.id, p.text]));
  for (const check of data.checks) {
    if (
      !text(check.relation) ||
      !Object.hasOwn(relations, check.relation) ||
      !text(check.action) ||
      !Object.hasOwn(actions, check.action)
    )
      return false;
    const original = passages.get(check.id);
    if (!original) return false;
    for (const field of Object.keys(fields)) {
      const quote = check[field];
      if (quote !== null && (!text(quote) || !original.includes(quote)))
        return false;
    }
    if (
      "columns" in check &&
      !validMeasurements(check.columns, original, check.result)
    )
      return false;
  }
  return true;
}

export function differences({ baseline, assisted, checks }: Wording) {
  return checks
    .filter(
      ({ id }) =>
        baseline.support.includes(id) !== assisted.support.includes(id) ||
        baseline.opposing.includes(id) !== assisted.opposing.includes(id),
    )
    .map(({ id }) => id);
}

export function excerpts(check: Check) {
  const groups = new Map<string | null, string[]>();
  for (const field of Object.keys(fields) as Field[]) {
    const quote = check[field];
    groups.set(quote, [...(groups.get(quote) ?? []), fields[field]]);
  }
  return Array.from(groups, ([quote, labels]) => ({
    quote,
    label: labels.join(" · "),
  }));
}

// Keep each literal sentence in one place, including those the model didn't select.
export function evidenceGroups(check: Check) {
  const groups = new Map<
    string | null,
    { label?: string; values: Measurement[] }
  >();
  for (const { quote, label } of excerpts(check))
    groups.set(quote, { label, values: [] });
  for (const column of check.columns ?? []) {
    const group = groups.get(column.sentence);
    if (group) group.values.push(column);
    else groups.set(column.sentence, { values: [column] });
  }
  return Array.from(groups, ([quote, group]) => ({ quote, ...group }));
}
