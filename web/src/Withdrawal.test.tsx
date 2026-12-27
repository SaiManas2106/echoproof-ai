import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { comparison, Withdrawal, type Study } from "./Withdrawal";

const primary = {
  id: "p1",
  publisher: "Field Lab",
  url: "https://field.example/test",
  text: "We timed the build.",
  links: [],
};
const study: Study = {
  case_id: "multiple-passages",
  claim: "The build was 20% faster.",
  scope: "exact",
  passages: [
    primary,
    { ...primary, id: "p2", url: primary.url + "#method", text: "Our method." },
    {
      ...primary,
      id: "p3",
      publisher: "Gear Journal",
      url: "https://gear.example/story",
      text: "Field Lab reported the result.",
      links: ["p1"],
    },
  ],
  source_trace_id: "local-record",
  source_release: "recorded",
  auditor_release: "development",
  proposals: { p1: "p1", p2: "p1", p3: "p1" },
  intact: {
    groups: [["p1", "p2", "p3"]],
    opposing: [],
    irrelevant: [],
    unresolved: [],
    verdict: "single",
    notes: { p1: "Origin", p2: "Same run", p3: "Retelling" },
  },
  removals: [
    {
      removed: ["p3"],
      result: {
        groups: [["p1", "p2"]],
        opposing: [],
        irrelevant: [],
        unresolved: [],
        verdict: "single",
        notes: { p1: "Origin", p2: "Same run" },
      },
    },
    {
      removed: ["p1", "p2"],
      result: {
        groups: [],
        opposing: [],
        irrelevant: [],
        unresolved: ["p3"],
        verdict: "unresolved",
        notes: { p3: "Missing target" },
      },
    },
  ],
};

it("withdraws an origin page with every fragment and explains the lost attribution", () => {
  const html = renderToStaticMarkup(
    <Withdrawal study={study} onClose={() => {}} />,
  );
  expect(html.match(/aria-label="Remove /g)).toHaveLength(2);
  expect(html).toContain("Withheld · p1, p2");
  expect(html).toContain("Gear Journal can no longer be tied");
  expect(html).toContain("Missing target");
  expect(html).toContain("0 origins");
  expect(html).toContain("No new model call");
  expect(html).not.toContain("Direction only");
});

it("exports only the selected comparison with the saved, dangling proposal intact", () => {
  const withOriginalTelemetry = {
    ...study,
    trace_id: "archived-call",
    latency_ms: 900,
    input_tokens: 42,
    output_tokens: 11,
  };
  const payload = JSON.parse(
    JSON.stringify(comparison(withOriginalTelemetry, study.removals[1])),
  );
  expect(payload).toMatchObject({
    mode: "offline-replay",
    source_trace_id: study.source_trace_id,
    removed: ["p1", "p2"],
    proposals: { p3: "p1" },
    intact: study.intact,
    result: study.removals[1].result,
  });
  for (const key of [
    "removals",
    "trace_id",
    "latency_ms",
    "input_tokens",
    "output_tokens",
  ])
    expect(payload).not.toHaveProperty(key);
  expect(study.removals).toHaveLength(2);
});
