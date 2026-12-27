import { it, expect } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import archive from "./samples/replay.json";
import { review, reviewText, type ReviewInput } from "./review";
import { ReviewBody } from "./ReviewNote";
import type { Dataset } from "./domain";

const data = archive as unknown as Dataset;
it("keeps a possible counterexample visible without claiming a measured disagreement", () => {
  const input = structuredClone(replay("python-exact"));
  input.source = "import";
  input.item.passages[3].text =
    "Our 20 trials took 1.4 seconds, slower than 1.1 seconds for files.";
  input.run.irrelevant = [];
  input.run.unresolved = ["p4"];
  input.run.notes.p4 = "Direction could not be established.";
  const text = reviewText(review(input));
  expect(text).toContain("Read p4 before relying");
  expect(text).toContain(input.item.passages[3].text);
  expect(text).not.toContain("Opposing evidence");
  expect(renderToStaticMarkup(<ReviewBody {...input} />)).toContain(
    "Passage for manual review",
  );
  input.run.error = "invalid_plan";
  expect(reviewText(review(input))).not.toContain("Read p4 before relying");
});

function replay(id: string): ReviewInput {
  const item = data.cases.find((c) => c.id === id)!;
  const run = data.runs.find(
    (r) => r.case_id === id && r.policy === "echoproof",
  )!;
  return { item, run, source: "replay" };
}

it("uses only complete audit markers on the current fresh result", () => {
  const input = structuredClone(replay("python-exact"));
  input.run.notes = {
    p1: "Setting confirmed. Both versions ran on the target machine.",
    p2: "Quotes 'Setting mismatch. Different system.' in passing.",
    p3: "Setting unverified. ",
    p4: "Setting confirmed. The machine matches but the percentage is missing.",
  };
  expect(review(input).setting).toBeUndefined();
  input.source = "live";
  const note = review(input);
  expect(note.setting?.checks.map((check) => check.summary)).toEqual([
    "Setting matches · p1, p4",
  ]);
  expect(note.setting?.action).toContain("alone cannot establish");
  expect(reviewText(note)).toContain("Out of scope · p4");
  expect(reviewText(note)).toContain(input.run.notes.p4);
  input.run.opposing = ["p4"];
  input.run.irrelevant = [];
  input.run.verdict = "disputed";
  expect(review(input).setting?.action).toContain("opposing evidence");
  input.run.error = "invalid_plan";
  expect(reviewText(review(input))).not.toContain("Does this apply?");
  input.run.error = null;
  input.run.case_id = "other";
  expect(review(input).setting).toBeUndefined();
});

it("keeps an unverified setting separate from opposition in an imported review", () => {
  const input = structuredClone(replay("python-exact"));
  input.source = "import";
  input.run.notes.p4 = "Setting unverified. Check the original methods.";
  input.run.unresolved = ["p4"];
  input.run.irrelevant = [];
  const note = review(input);
  expect(note.setting?.checks[0].summary).toBe("Setting unclear · p4");
  expect(note.setting?.action).toContain("missing details");
  const html = renderToStaticMarkup(<ReviewBody {...input} />);
  expect(html).toContain("Setting unclear · p4");
  expect(html).not.toContain("Opposing evidence");
  expect(reviewText(note)).toContain("Check the original methods.");
});

it("limits migration wording to the two matching archived audits, even for ID collisions", () => {
  for (const id of ["python-exact", "python-broad"]) {
    const input = replay(id);
    const { item, run } = input;
    const note = review(input);
    expect(note.draft?.sentence).toContain(
      id === "python-exact" ? "25% average" : "Ryzen 9",
    );
    expect(note.draft?.sentence.includes("25%")).toBe(id === "python-exact");
    expect(reviewText(note)).toContain("Unsupported wording to avoid");
    for (const source of ["live", "import"] as const) {
      expect(review({ ...input, source }).draft).toBeUndefined();
    }
    for (const alternate of [
      { ...run, trace_id: "new" },
      { ...run, groups: [["p4", "p1"]] },
      { ...run, opposing: ["p4"] },
      { ...run, error: "invalid_plan" },
      ...data.runs.filter(
        (r) => r.case_id === item.id && r.policy !== "echoproof",
      ),
    ]) {
      expect(review({ ...input, run: alternate }).draft).toBeUndefined();
    }
  }
});

it("carries through each passage’s attribution, original URL and caveats in text and on screen", () => {
  const exact = review(replay("python-exact"));
  expect(exact.entries.map((e) => e.label)).toEqual([
    "Origin",
    "Attributed to p1",
    "Attributed to p1",
    "Out of scope",
  ]);
  for (const id of ["conflict", "missing", "cycle"]) {
    const input = replay(id);
    const text = reviewText(review(input));
    const html = renderToStaticMarkup(<ReviewBody {...input} />);
    expect(text).toContain("Synthetic test");
    expect(text).not.toContain("Suggested migration wording");
    expect(text).toContain(input.run.trace_id);
    for (const passage of input.item.passages) {
      expect(text).toContain(passage.url);
      expect(text).toContain(input.run.notes[passage.id]);
    }
    for (const warning of id === "conflict"
      ? ["Opposing evidence"]
      : ["Unresolved"]) {
      expect(text).toContain(warning);
      expect(html).toContain(warning);
    }
    expect(html).not.toContain("href=");
  }
});
