import { expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { auditWindow, Hosted } from "./Hosted";
import baseline from "./samples/original-baseline.json";
import exact from "./samples/original-exact.json";
import broad from "./samples/original-broad.json";
import baselineV6 from "./samples/retest-baseline.json";
import exactV6 from "./samples/retest-exact.json";
import broadV6 from "./samples/retest-broad.json";

it("keeps the v2 screenshots matched to their app ledgers and SDK span trees", () => {
  for (const [key, capture] of [
    ["baseline", baseline],
    ["exact", exact],
    ["broad", broad],
  ] as const) {
    const { sdk, run } = capture;
    expect(run.mode).toBe("hosted");
    expect(sdk.trace_id).toBe(run.trace_id);
    const roots = sdk.spans.filter((s) => s.is_segment);
    expect(roots).toHaveLength(1);
    const root = roots[0];
    expect(root.attributes["echo.origins"]).toBe(run.groups.length);
    expect(root.attributes["echo.verdict"]).toBe(run.verdict);
    expect(run.proposals.p4).toBe("p4");
    expect(run.irrelevant).toEqual(key === "exact" ? ["p4"] : []);
    const html = renderToStaticMarkup(
      <Hosted initial={key} onClose={() => {}} />,
    );
    expect(html).toContain(run.trace_id);
    expect(html).toContain(run.notes.p4);
    for (const span of sdk.spans) {
      expect(span.trace_id).toBe(run.trace_id);
      if ("parent_span_id" in span)
        expect(span.parent_span_id).toBe(root.span_id);
    }
  }
});

it("counts complete follow-up intervals, skipping search and preserving the v2 results", () => {
  for (const [previous, retest] of [
    [exact, exactV6],
    [broad, broadV6],
  ] as const) {
    expect(previous.run.trace_id).not.toBe(retest.run.trace_id);
    expect(previous.run.groups).toEqual(retest.run.groups);
    expect(auditWindow(previous.sdk.spans)?.coverage).toBe("0/6");
    const retestWindow = auditWindow(retest.sdk.spans)!;
    expect(retestWindow.coverage).toBe("6/6");
    const changed = retest.sdk.spans.map((s) =>
      s.span_id === retestWindow.checks[0].span_id
        ? { ...s, end_timestamp: retestWindow.audit.end_timestamp + 0.000001 }
        : s,
    );
    expect(auditWindow(changed)?.coverage).toBe("5/6");
  }
  for (const b of [baseline, baselineV6]) {
    expect(auditWindow(b.sdk.spans)).toBeNull();
  }
});
