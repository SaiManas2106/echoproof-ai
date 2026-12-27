import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import answers from "../../cases/answers.json";
import replay from "./samples/replay.json";
import scores from "./samples/scores.csv?raw";
import {
  checkRecording,
  expectedVerdict,
  origins,
  role,
  sources,
  tokens,
  safeUrl,
  activeSteps,
  nextStep,
  type Case,
  type Answer,
  type Run,
} from "./domain";
import { EvidenceMap, Inspector } from "./Map";
import { Trace } from "./Trace";

const item: Case = {
  id: "demo",
  kind: "synthetic",
  scope: "direction",
  title: "Origin test",
  claim: "Increased throughput",
  passages: [
    {
      id: "p1",
      publisher: "A",
      text: "Our test found a speedup.",
      url: "https://example.test/a",
      links: [],
    },
    {
      id: "p2",
      publisher: "A",
      text: "Another group disagreed.",
      url: "https://example.test/a#more",
      links: ["p3"],
    },
    {
      id: "p3",
      publisher: "B",
      text: "Our result was different.",
      url: "https://example.test/b",
      links: [],
    },
  ],
};
const run: Run = {
  case_id: item.id,
  policy: "echoproof",
  groups: [["p1"]],
  notes: { p1: "Measured", p2: "Indirect", p3: "Other" },
  proposals: { p1: "p1", p2: "p3", p3: "opposes" },
  order: ["p1", "p2", "p3"],
  trial: 1,
  error: null,
  verdict: "disputed",
  unresolved: ["p2"],
  opposing: ["p3"],
  irrelevant: [],
  mode: "local",
  model: "test",
  trace_id: "test",
  latency_ms: 20,
  steps: [
    {
      name: "read",
      kind: "tool",
      start_ms: 1,
      duration_ms: 2,
      detail: "Read B",
      ids: ["p3"],
    },
    {
      name: "propose",
      kind: "model",
      start_ms: 4,
      duration_ms: 15,
      detail: "Grouped",
      ids: ["p1", "p2", "p3"],
    },
  ],
  input_tokens: null,
  output_tokens: null,
};
const props = { item, run, selected: item.passages[1], onSelect: () => {} };

describe("archived policy comparison", () => {
  it("agrees with the Python evaluator for every displayed recording", () => {
    const keys: Record<string, Answer> = answers;
    // Frozen scores only contain identifiers, flags and numbers.
    const rows = scores
      .trim()
      .split(/\r?\n/)
      .slice(1)
      .map((line) => line.split(","));
    for (const recorded of replay.runs as Run[]) {
      const key = keys[recorded.case_id];
      const row = rows.find((r) => r[3] === recorded.trace_id)!;
      expect(expectedVerdict(key)).toBe(row[4]);
      expect(checkRecording(recorded, key).label).toBe(
        row[7] === "True"
          ? "Matches key"
          : row[8] === "True"
            ? "Verdict only"
            : "Verdict differs",
      );
    }
  });
  it("identifies a missing experiment even when the verdict is correct", () => {
    const missed = replay.runs.find(
      (r) => r.case_id === "holdout-c" && r.policy === "echoproof",
    ) as Run;
    expect(checkRecording(missed, answers["holdout-c"])).toEqual({
      label: "Verdict only",
      differences: ["p2", "p3", "p4"],
    });
    const packet = {
      ...run,
      verdict: "corroborated" as const,
      groups: [["p1", "p2"], ["p3"]],
      unresolved: [],
      opposing: [],
    };
    expect(
      checkRecording(packet, { ...packet, groups: [["p3"], ["p1", "p2"]] })
        .label,
    ).toBe("Matches key");
    expect(
      checkRecording(packet, { ...packet, groups: [["p1"], ["p3", "p2"]] })
        .differences,
    ).toEqual(["p2"]);
    expect(
      checkRecording({ ...packet, error: "invalid_plan" }, packet).label,
    ).toBe("Incomplete run");
  });
});

describe("claim-specific passage mapping", () => {
  it("counts unique pages separately from passages and origins", () => {
    expect(sources(item)).toBe(2);
    expect(origins(item, run).map((g) => g.kind)).toEqual([
      "origin",
      "opposing",
      "unresolved",
    ]);
    const merged = { ...run, groups: [["p1", "p2"]], unresolved: [] };
    expect(role(item.passages[1], merged)).toBe("cited");
    expect(origins(item, merged)).toHaveLength(2);
  });
  it("renders every disposition even for a rejected plan", () => {
    const failed: Run = {
      ...run,
      error: "invalid_plan",
      verdict: "unresolved",
      unresolved: run.order,
      groups: [],
      opposing: [],
    };
    const html = renderToStaticMarkup(
      <EvidenceMap {...props} run={failed} active={[]} />,
    );
    expect(html).toContain("Unresolved");
    expect(html).toContain("3 passages");
    expect(html).not.toContain("Origin 01");
  });
  it("labels the final map and hides the model decision during playback", () => {
    const map = renderToStaticMarkup(
      <EvidenceMap {...props} active={["p2"]} replaying />,
    );
    const detail = renderToStaticMarkup(<Inspector {...props} replaying />);
    expect(map).toContain("Final map");
    expect(detail).toContain("Highlights track the recorded steps");
    expect(detail).not.toContain("Model proposed");
    expect(detail).not.toContain(run.notes.p2);
    const done = renderToStaticMarkup(<Inspector {...props} />);
    expect(done).toContain(run.notes.p2);
    expect(done).toContain("B (p3)");
  });
  it("names a missing citation instead of silently omitting it", () => {
    const packet = { ...item, passages: item.passages.slice(0, 2) };
    const html = renderToStaticMarkup(<Inspector {...props} item={packet} />);
    expect(html).toContain("This packet omits p3");
  });
  it("hides external links on synthetic cases and treats passage text as data", () => {
    const html = renderToStaticMarkup(
      <Inspector
        {...props}
        selected={{ ...props.selected, text: "<em>reference</em>" }}
      />,
    );
    expect(html).not.toContain("href=");
    expect(html).toContain("&lt;em&gt;");
    expect(safeUrl("not a url")).toBe(false);
    expect(safeUrl("https://example.com")).toBe(true);
    expect(safeUrl("http://example.test")).toBe(false);
  });
});
describe("timing and trace integrity", () => {
  it("separates unreported counts from measured zero and local capture from delivery", () => {
    expect(tokens(run)).toBe("Unknown");
    expect(tokens({ ...run, input_tokens: 0, output_tokens: 0 })).toBe("0");
    expect(tokens({ ...run, input_tokens: 12 })).toBe("Unknown");
    const html = renderToStaticMarkup(
      <Trace run={run} time={run.latency_ms} onSeek={() => {}} />,
    );
    expect(html).toContain("Local SDK capture");
    expect(html).toContain("Unknown");
    expect(html).toContain("Grouped");
  });
  it("reveals the recorded response and counts only after model completion", () => {
    const timed = {
      ...run,
      input_tokens: 70,
      output_tokens: 24,
      steps: [{ ...run.steps[1], input_tokens: 70, output_tokens: 24 }],
    };
    const snapshot = (time: number) =>
      renderToStaticMarkup(<Trace run={timed} time={time} onSeek={() => {}} />);
    expect(snapshot(3)).toContain("has not started");
    expect(snapshot(10)).toContain("In progress");
    expect(snapshot(10)).not.toContain("Grouped");
    expect(snapshot(10)).not.toContain("94 tokens");
    expect(snapshot(10)).not.toContain("<dd>");
    expect(snapshot(19)).toContain("Grouped");
    expect(snapshot(19)).toContain("<dd>70</dd>");
    expect(snapshot(20)).toContain("94 tokens");
  });
  it("does not stretch a tool to cover a gap in measured time", () => {
    expect(activeSteps(run, 1)).toEqual([run.steps[0]]);
    expect(activeSteps(run, 3)).toEqual([]);
    expect(activeSteps(run, 3.5)).toEqual([]);
    expect(activeSteps(run, 20)).toEqual([]);
  });
  it("plays nested calls in start order and separates v1 summary timing from live traversal", () => {
    const resolve = {
      ...run.steps[0],
      name: "resolve_origins",
      kind: "decision" as const,
      start_ms: 0,
      duration_ms: 12,
    };
    const nested = { ...run, steps: [run.steps[0], resolve] };
    expect(nextStep(nested, -1)).toBe(resolve);
    expect(nextStep(nested, 0)).toBe(run.steps[0]);
    expect(activeSteps(nested, 2)).toEqual([resolve, run.steps[0]]);
    expect(activeSteps(nested, 5)).toEqual([resolve]);
    const timeline = (live: boolean) =>
      renderToStaticMarkup(
        <Trace live={live} run={nested} time={5} onSeek={() => {}} />,
      );
    expect(timeline(false)).toContain("timed the summary only");
    expect(timeline(true)).toContain("overlaps the tool calls");
  });
});
