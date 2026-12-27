import { JsonExport } from "./JsonExport";
import { useEffect, useRef, useState } from "react";
import baselineV2 from "./samples/original-baseline.json";
import exactV2 from "./samples/original-exact.json";
import broadV2 from "./samples/original-broad.json";
import baselineV6 from "./samples/retest-baseline.json";
import exactV6 from "./samples/retest-exact.json";
import broadV6 from "./samples/retest-broad.json";
import { duration, plural } from "./domain";
import { Icon } from "./icons";

const baselineRootV2 = "./media/verdict.png";
const exactRootV2 = baselineRootV2;
const broadRootV2 = baselineRootV2;
const proposalV2 = "./media/proposal.jpg";
const resolutionV2 = "./media/resolve-origins.jpg";

// Only v2 has saved screenshots. The separate v6 retest uses SDK records
// matched to the hosted spans. No image is shared across releases.
const releases = ["v2", "v6"] as const;
type Release = (typeof releases)[number];
const captures = {
  baseline: {
    label: "Baseline",
    scope: "25% average",
    v2: { data: baselineV2, Root: baselineRootV2 },
    v6: { data: baselineV6 },
    insight:
      "Llama identified two reported tests. The baseline counted both for the 25% figure.",
  },
  exact: {
    label: "Audit",
    scope: "25% average",
    v2: {
      data: exactV2,
      Root: exactRootV2,
      Model: proposalV2,
      Resolver: resolutionV2,
    },
    v6: { data: exactV6 },
    insight:
      "Llama still proposed two tests. Only the CPython team’s own benchmark supplies the average behind those citations.",
  },
  broad: {
    label: "Audit",
    scope: "Any speedup",
    v2: { data: broadV2, Root: broadRootV2 },
    v6: { data: broadV6 },
    insight:
      "Ask about any speedup and the same Phoronix test qualifies. The audit keeps both results.",
  },
};
export type CaptureKey = keyof typeof captures;
type Span = {
  name: string;
  span_id: string;
  start_timestamp: number;
  end_timestamp: number;
  attributes: Record<string, string | number | undefined>;
};
const stages = ["Model", "Resolver", "Root"] as const;
type Stage = (typeof stages)[number];

// Tools and resolver are siblings under the agent. Count full containment
// using unrounded SDK times, excluding the initial archive search.
export function auditWindow(spans: Span[]) {
  const audit = spans.find((s) => s.name === "resolve_origins");
  if (!audit) return null;
  const checks = spans.filter(
    (s) =>
      s.attributes["sentry.op"] === "gen_ai.execute_tool" &&
      s.attributes["gen_ai.tool.name"] !== "search_passages",
  );
  const inside = checks.filter(
    (s) =>
      audit.start_timestamp <= s.start_timestamp &&
      s.end_timestamp <= audit.end_timestamp,
  );
  return {
    audit,
    checks,
    inside,
    coverage: `${inside.length}/${checks.length}`,
  };
}

function elapsed(seconds: number) {
  return (seconds * 1000).toFixed(3);
}

function ReleaseComparison({
  runKey,
  release,
  switchTo,
}: {
  runKey: CaptureKey;
  release: Release;
  switchTo: (version: Release) => void;
}) {
  const baseline = runKey === "baseline";
  return (
    <div
      className="proof-releases"
      role="group"
      aria-labelledby="release-caption"
    >
      <div>
        <h3 id="release-caption" className="row">
          <Icon name="timer" size={17} />
          {baseline ? "Baseline runs" : "Checks inside the resolver span"}
        </h3>
        <p>
          {baseline
            ? "Neither baseline ran the resolver."
            : "v2 timed the summary. v6 timed the full audit."}
        </p>
      </div>
      {releases.map((version) => {
        const timing = auditWindow(captures[runKey][version].data.sdk.spans);
        return (
          <button
            key={version}
            aria-pressed={version === release}
            onClick={() => switchTo(version)}
          >
            <span>{version === "v2" ? "Original · v2" : "Retest · v6"}</span>
            {timing && (
              <>
                <strong>{timing.coverage}</strong>
                <span className="proof-meter" aria-hidden="true">
                  {timing.checks.map((check) => (
                    <span
                      key={check.span_id}
                      className={
                        timing.inside.includes(check) ? "inside" : undefined
                      }
                    />
                  ))}
                </span>
                <span className="proof-ms">
                  {elapsed(
                    timing.audit.end_timestamp - timing.audit.start_timestamp,
                  )}{" "}
                  ms
                </span>
              </>
            )}
          </button>
        );
      })}
    </div>
  );
}

function Retest({ spans }: { spans: Span[] }) {
  const window = auditWindow(spans);
  const start = window?.audit ?? spans[0];
  const scale = start.end_timestamp - start.start_timestamp;
  const rows = window ? [window.audit, ...window.checks] : spans;
  const [active, select] = useState(start);
  const offsetMs = (timestamp: number) =>
    elapsed(timestamp - start.start_timestamp);
  return (
    <figure
      className="proof-timing"
      aria-label="Retest timing from SDK records"
    >
      <figcaption>
        <div className="eyebrow">v6 · SDK timing · Matched in Sentry</div>
        <h3>
          {window
            ? `${window.coverage} checks inside the audit`
            : "Baseline · one search, no audit"}
        </h3>
        <p>
          {window
            ? "This chart stays on the resolver interval. Select a row for start and end times."
            : "The model proposed two origins. The baseline accepted both."}
        </p>
      </figcaption>
      <div className="proof-axis row space">
        <span>0 ms</span>
        <span>{elapsed(scale)} ms</span>
      </div>
      <div role="group" aria-label="Inspect recorded intervals">
        {rows.map((s, index) => {
          const width = (s.end_timestamp - s.start_timestamp) / scale;
          const offset = (s.start_timestamp - start.start_timestamp) / scale;
          const name = s.name.replace(/^execute_tool |^invoke_agent /, "");
          return (
            <button
              className="proof-mark"
              key={s.span_id}
              aria-pressed={s === active}
              onClick={() => select(s)}
            >
              <span>
                <span className="proof-number">
                  {String(index + 1).padStart(2, "0")}
                </span>
                {name}
              </span>
              <span className="proof-track" aria-hidden="true">
                <span
                  style={{ left: offset * 100 + "%", width: width * 100 + "%" }}
                />
              </span>
              <span>{elapsed(s.end_timestamp - s.start_timestamp)} ms</span>
            </button>
          );
        })}
      </div>
      <div className="proof-offsets" aria-live="polite" aria-atomic="true">
        <span>Span {active.span_id}</span>
        <strong>
          {offsetMs(active.start_timestamp)} – {offsetMs(active.end_timestamp)}{" "}
          ms
        </strong>
      </div>
      <p>
        SDK timestamps relative to the {window ? "resolver" : "agent"} start.
        Short calls use a minimum marker width.
        {window && " The resolver duration already includes the tool calls."}
      </p>
    </figure>
  );
}

function Screenshot({ image, label }: { image: string; label: string }) {
  const full = useRef<HTMLDialogElement>(null);
  const [fit, setFit] = useState(false);
  return (
    <div className="proof-picture">
      <button
        className="proof-zoom"
        aria-label="Enlarge Sentry screenshot"
        onClick={() => full.current?.showModal()}
      >
        <span className="row space">
          <span>Sentry screenshot · {label}</span>
          <span className="row">
            <Icon name="expand" size={16} /> Enlarge
          </span>
        </span>
        <img src={image} alt={"Sentry evidence: " + label} />
      </button>
      <dialog
        ref={full}
        className="proof-full"
        aria-label="Full-size Sentry screenshot"
        onClose={() => setFit(false)}
      >
        <div className="proof-toolbar">
          <span>{label}</span>
          <button className="quiet" onClick={() => setFit(!fit)}>
            <Icon name="expand" size={15} />{" "}
            {fit ? "Original size" : "Fit to screen"}
          </button>
          <button
            aria-label="Close enlarged screenshot"
            className="quiet"
            onClick={() => full.current?.close()}
          >
            <Icon name="close" />
          </button>
        </div>
        <div
          className={fit ? "proof-pan proof-fit" : "proof-pan"}
          role="region"
          aria-label={
            fit
              ? "Full screenshot"
              : "Original size. Scroll to inspect screenshot"
          }
          tabIndex={fit ? -1 : 0}
        >
          <img src={image} alt={"Sentry evidence: " + label} />
        </div>
      </dialog>
    </div>
  );
}

export function Hosted({
  initial,
  onClose,
}: {
  initial: CaptureKey;
  onClose: () => void;
}) {
  const panel = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    panel.current?.showModal();
  }, []);
  const [key, choose] = useState(initial);
  const [release, switchTo] = useState<Release>("v2");
  const [stage, inspect] = useState<Stage>(
    initial === "exact" ? "Resolver" : "Root",
  );
  const { insight } = captures[key];
  const capture = captures[key][release];
  const { data } = capture;
  const { run, sdk } = data;
  const spans: Span[] = sdk.spans;
  const agent = spans.find(
    (s) => s.attributes["sentry.op"] === "gen_ai.invoke_agent",
  )!;
  const model = spans.find((s) => s.attributes["sentry.op"] === "gen_ai.chat")!;
  const resolver = spans.find((s) => s.name === "resolve_origins");
  const tools = spans.filter(
    (s) => s.attributes["sentry.op"] === "gen_ai.execute_tool",
  );
  const toolCount = (name: string) =>
    tools.filter((s) => s.attributes["gen_ai.tool.name"] === name).length;
  const selected =
    stage === "Model"
      ? model
      : stage === "Resolver" && resolver
        ? resolver
        : agent;
  const image = !("Root" in capture)
    ? undefined
    : stage === "Root"
      ? capture.Root
      : "Resolver" in capture
        ? capture[stage]
        : undefined;
  const ms = (selected.end_timestamp - selected.start_timestamp) * 1000;
  const fields = {
    Model: [
      "echo.measured",
      "gen_ai.usage.input_tokens",
      "gen_ai.usage.output_tokens",
    ],
    Resolver: ["echo.rejected", "echo.references", "echo.origins"],
    Root: ["echo.scope", "echo.origins", "echo.verdict"],
  }[stage];
  return (
    <dialog
      ref={panel}
      className="proof"
      aria-labelledby="proof-title"
      onClose={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="proof-top row space">
        <div>
          <div className="eyebrow row">
            <Icon name="trace" size={16} />
            Hosted Sentry traces · {release}
          </div>
          <h2 id="proof-title">What does the fourth source support?</h2>
        </div>
        <button
          className="quiet"
          aria-label="Close Sentry evidence"
          onClick={() => panel.current?.close()}
        >
          <Icon name="close" />
        </button>
      </div>
      <p className="proof-intro">
        Phoronix measured a speedup for CPython 3.11. Its passage gives no 25%
        average.
      </p>
      <div
        className="proof-switch"
        role="group"
        aria-label="Compare hosted runs"
      >
        {(Object.keys(captures) as CaptureKey[]).map((id) => {
          const { label, scope } = captures[id];
          const capture = captures[id][release].data;
          return (
            <button
              key={id}
              aria-pressed={key === id}
              onClick={() => {
                if (key === id) return;
                choose(id);
                inspect(id === "exact" ? "Resolver" : "Root");
              }}
            >
              <span>
                <span>{label}</span>
                {scope}
              </span>
              <strong>{plural(capture.run.groups.length, "origin")}</strong>
            </button>
          );
        })}
      </div>
      <ReleaseComparison runKey={key} release={release} switchTo={switchTo} />
      <div className="proof-body">
        <div className="proof-notes">
          <div className="proof-why" aria-live="polite">
            <h3>{insight}</h3>
            <div className="proof-ledger">
              <div className="eyebrow">Local ledger · p4 / Phoronix</div>
              <p>{run.notes.p4}</p>
            </div>
          </div>
          <div
            className="proof-stages"
            role="group"
            aria-label="Inspect SDK span"
          >
            {stages.map((s) => (
              <button
                key={s}
                disabled={s === "Resolver" && !resolver}
                aria-pressed={stage === s}
                onClick={() => inspect(s)}
              >
                {s}
              </button>
            ))}
          </div>
          <div aria-live="polite">
            <div className="eyebrow">
              SDK span · <span className="proof-id">{selected.span_id}</span>
            </div>
            <div className="row space proof-span">
              <strong>{selected.name}</strong>
              <time>
                {stage === "Resolver" ? ms.toFixed(3) + "ms" : duration(ms)}
              </time>
            </div>
            <dl className="proof-fields">
              {fields.map((name) => (
                <div key={name}>
                  <dt>{name}</dt>
                  <dd>{selected.attributes[name] ?? "Unknown"}</dd>
                </div>
              ))}
            </dl>
            <p className="proof-caveat">
              {stage === "Resolver"
                ? release === "v2"
                  ? "This SDK span timed the summary only. All six follow-up calls had already finished."
                  : "The timer now wraps the full audit. The verdict stayed the same. A longer span here reflects the wider timing window."
                : stage === "Model"
                  ? "echo.measured counts the model’s candidates before validation."
                  : resolver
                    ? `Before the verdict, EchoProof ran ${toolCount("inspect_methods")} method checks and followed ${toolCount("follow_reference")} references.`
                    : "The baseline ran one search and had no resolver. Its root kept the model’s count."}
            </p>
          </div>
        </div>
        <div>
          {release === "v6" ? (
            <Retest key={run.trace_id} spans={spans} />
          ) : image ? (
            <Screenshot
              image={image}
              label={
                stage === "Root"
                  ? "result comparison"
                  : stage === "Model"
                    ? "model call"
                    : "resolver summary"
              }
            />
          ) : (
            <div className="proof-missing" aria-live="polite">
              <Icon name="archive" size={24} />
              <p>
                SDK record only. No screenshot was captured for this span. The
                comparison image is available for this trace.
              </p>
              <button className="text-button" onClick={() => inspect("Root")}>
                View comparison <Icon name="right" size={14} />
              </button>
            </div>
          )}
          <div className="proof-meta row space">
            <div>
              <div className="eyebrow">
                Example ID · {plural(tools.length, "tool call")} · {run.model}
              </div>
              <code>{run.trace_id}</code>
            </div>
            <JsonExport
              name={`hosted-${release}-${key}`}
              label="Trace JSON"
              payload={() => data}
            />
          </div>
        </div>
      </div>
      <p className="proof-foot">
        Each release has three hosted runs. Checks must start and finish inside
        the resolver. Saved IDs are aliases. Search is excluded. The v1 replay
        uses separate runs.
      </p>
    </dialog>
  );
}
