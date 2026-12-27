import { expect, it } from "vitest";
import type { Case } from "./domain";
import {
  difference,
  matchesMeasurements,
  type Measurements,
} from "./measurements";

const item: Case = {
  id: "timings",
  title: "Timings",
  claim: "The X8 finished 4 seconds sooner.",
  kind: "synthetic",
  scope: "exact",
  passages: [
    {
      id: "p1",
      publisher: "Lab",
      text: "On the X8 we measured 20 s before and 16 s after.",
      url: "https://a.example",
      links: [],
    },
    {
      id: "p7",
      publisher: "Press",
      text: "The X8 was tested.",
      url: "https://b.example",
      links: ["p1"],
    },
  ],
};

const result: Measurements = {
  case_id: item.id,
  trace_id: "comparison",
  input_tokens: 40,
  output_tokens: null,
  latency_ms: 12.5,
  rules: { support: ["p1"], opposing: [] },
  assisted: { support: [], opposing: [] },
  checks: [
    {
      id: "p1",
      model: "opposes",
      rule: "supports",
      decision: "unresolved",
      excerpt: "20 s before and 16 s after.",
      reason: "Sources disagree.",
      matched: ["version", "time"],
      missing: [],
      calculation: "20 − 16 = 4",
    },
    {
      id: "p7",
      model: "cites",
      rule: "unresolved",
      decision: "unresolved",
      excerpt: null,
      reason: "No measurement.",
      matched: [],
      missing: ["time"],
      calculation: null,
    },
  ],
  spans: [{ label: "Extract", ms: 12.5 }],
};

it("ties each literal excerpt to its own passage and checks all sides and timings", () => {
  expect(matchesMeasurements(result, item)).toBe(true);
  const [first, second] = result.checks;
  expect(
    matchesMeasurements({ ...result, checks: [second, first] }, item),
  ).toBe(true);
  for (const patch of [
    { case_id: "other" },
    { trace_id: "" },
    { latency_ms: -1 },
    { input_tokens: 1.5 },
    { output_tokens: "0" },
    { spans: undefined },
    { spans: [{ label: " ", ms: 0 }] },
    { spans: [{ label: "Extract", ms: Infinity }] },
    { spans: [{ label: "Extract", ms: -1 }] },
    { rules: { support: ["p1", "p1"], opposing: [] } },
    { rules: { support: ["p1"], opposing: ["p1"] } },
    { rules: { support: [], opposing: ["p1"] } },
    { assisted: { support: ["p1"], opposing: [] } },
    { assisted: { support: [], opposing: ["p8"] } },
    { checks: [first] },
    { checks: [first, first, second] },
  ])
    expect(
      matchesMeasurements({ ...result, ...patch }, item),
      JSON.stringify(patch),
    ).toBe(false);
  for (const patch of [
    { id: "p6" },
    { model: "constructor" },
    { model: "unresolved" },
    { rule: "uncertain" },
    { decision: "supports" },
    { excerpt: first.excerpt },
    { excerpt: "the X8 was tested." },
    { excerpt: "" },
    { reason: null },
    { calculation: 4 },
    { missing: "time" },
    { matched: [" "] },
    { missing: [null] },
  ])
    expect(
      matchesMeasurements(
        { ...result, checks: [first, { ...second, ...patch }] },
        item,
      ),
      JSON.stringify(patch),
    ).toBe(false);
});

it("distinguishes disagreement from an inconclusive reading on either side", () => {
  const [first, second] = result.checks;
  expect(difference(first)).toBe("Disagreement");
  expect(difference({ ...first, model: "supports" })).toBeNull();
  expect(difference({ ...first, model: "uncertain" })).toBe("Rules only");
  expect(difference({ ...second, model: "supports" })).toBe("Model only");
  expect(difference(second)).toBeNull();
});
