import { expect, it } from "vitest";
import type { Case } from "./domain";
import {
  differences,
  evidenceGroups,
  excerpts,
  matchesPacket,
  type Wording,
} from "./wording";

const sentence = "The X8 finished in 18 seconds.";
const item: Case = {
  id: "timing",
  title: "Test duration",
  kind: "synthetic",
  claim: sentence,
  scope: "exact",
  passages: [
    {
      id: "p1",
      publisher: "Lab",
      text: sentence,
      url: "https://a.example",
      links: [],
    },
    {
      id: "p7",
      publisher: "Press",
      text: "The lab timed the X8.",
      url: "https://b.example",
      links: ["p1"],
    },
  ],
};
const review: Wording = {
  case_id: item.id,
  trace_id: "wording-test",
  input_tokens: 40,
  output_tokens: null,
  latency_ms: 12.5,
  baseline: { support: ["p7", "p1"], opposing: [] },
  assisted: { support: ["p1"], opposing: [] },
  checks: [
    {
      id: "p1",
      relation: "supports",
      action: "kept",
      reason: "Timed at the lab.",
      method: sentence,
      setting: null,
      result: sentence,
    },
    {
      id: "p7",
      relation: "cites",
      action: "exclude",
      reason: "Quotes the lab.",
      method: null,
      setting: null,
      result: null,
    },
  ],
};

it("merges identical excerpts and retains missing labels without inventing evidence", () => {
  expect(matchesPacket(review, item)).toBe(true);
  expect(excerpts(review.checks[0])).toEqual([
    { label: "Method · Result", quote: sentence },
    { label: "Setting", quote: null },
  ]);
  expect(excerpts(review.checks[1])).toEqual([
    { label: "Method · Setting · Result", quote: null },
  ]);
});

it("compares membership regardless of order, including a change of side", () => {
  expect(differences(review)).toEqual(["p7"]);
  expect(
    differences({
      ...review,
      assisted: { support: ["p1", "p7"], opposing: [] },
    }),
  ).toEqual([]);
  expect(
    differences({ ...review, assisted: { support: ["p7"], opposing: ["p1"] } }),
  ).toEqual(["p1"]);
});

it("groups measured values with the matching excerpt and includes other sentences once", () => {
  const other = "Read 9 ms, write 13 ms.";
  const x8 = { label: "X8", value: "18 seconds", sentence, selected: true };
  const read = {
    label: "Read",
    value: "9 ms",
    sentence: other,
    selected: false,
  };
  const write = { ...read, label: "write", value: "13 ms" };
  const first = { ...review.checks[0], columns: [read, x8, write] };
  const copy = structuredClone(item);
  copy.passages[0].text += " " + other;
  expect(
    matchesPacket(
      { ...review, checks: [first, { ...review.checks[1], columns: [] }] },
      copy,
    ),
  ).toBe(true);
  expect(evidenceGroups(first)).toEqual([
    { label: "Method · Result", quote: sentence, values: [x8] },
    { label: "Setting", quote: null, values: [] },
    { quote: other, values: [read, write] },
  ]);
});

it("requires literal measurements from their own sentence and an exact selection flag", () => {
  const [first, second] = review.checks;
  const column = { label: "X8", value: "18 seconds", sentence, selected: true };
  const check = (columns: unknown, result: string | null = sentence) =>
    matchesPacket(
      { ...review, checks: [{ ...first, result, columns }, second] },
      item,
    );
  expect(check([column])).toBe(true);
  expect(check([{ ...column, selected: false }], null)).toBe(true);
  expect(check([column], null)).toBe(false);
  for (const columns of [
    null,
    undefined,
    {},
    [null],
    [false],
    [column, {}],
    [{ ...column, label: "" }],
    [{ ...column, value: " " }],
    [{ ...column, label: 7 }],
    [{ ...column, value: 18 }],
    [{ ...column, sentence: 42 }],
    [{ ...column, sentence: "" }],
    [{ ...column, label: "x8" }],
    [{ ...column, value: "19 seconds" }],
    [{ ...column, sentence: "finished in 18 seconds.", selected: false }],
    [{ ...column, sentence: "The X8 finished", selected: false }],
    [{ ...column, selected: false }],
    [{ ...column, selected: "true" }],
    [{ ...column, selected: 1 }],
    [{ ...column, selected: undefined }],
    [
      {
        label: "lab",
        value: "X8",
        sentence: item.passages[1].text,
        selected: false,
      },
    ],
  ])
    expect(check(columns), JSON.stringify(columns)).toBe(false);
});

it("rejects foreign, incomplete, duplicate, contradictory and malformed responses", () => {
  const [first, second] = review.checks;
  for (const patch of [
    { case_id: "elsewhere" },
    { trace_id: "" },
    { input_tokens: -1 },
    { output_tokens: "4" },
    { latency_ms: NaN },
    { assisted: { support: ["p8"], opposing: [] } },
    { baseline: { support: ["p1"], opposing: ["p1"] } },
    { checks: [first] },
    { checks: [first, second, first] },
    { checks: [first, { ...second, action: "constructor" }] },
    { checks: [first, { ...second, relation: "other" }] },
    { checks: [first, { ...second, result: first.result }] },
    { checks: [first, { ...second, method: "New text" }] },
    { checks: [first, { ...second, setting: "" }] },
  ])
    expect(
      matchesPacket({ ...review, ...patch }, item),
      JSON.stringify(patch),
    ).toBe(false);
});
