import { useState } from "react";
import { duration, num, plural, type Case } from "./domain";
import { Icon } from "./icons";
import { useLocalCheck } from "./localCheck";
import {
  difference,
  matchesMeasurements,
  type MeasurementCheck,
  type Measurements,
} from "./measurements";
import "./measurements.css";

const reading = {
  supports: "Supports",
  opposes: "Opposes",
  unresolved: "Unresolved",
  cites: "Citation",
  different: "Different",
  uncertain: "Uncertain",
};

function summary({ checks, assisted }: Measurements) {
  const support = assisted.support.length;
  const opposing = assisted.opposing.length;
  const unresolved = checks.length - support - opposing;
  if (unresolved === checks.length)
    return "No passage counted for or against the claim with model suggestions.";
  return [
    "With model suggestions",
    support + "\u00a0supporting",
    opposing + "\u00a0opposing",
    unresolved + "\u00a0unresolved",
  ].join(" · ");
}

function PassageCheck({
  entry,
  passage,
  expanded,
}: {
  entry: MeasurementCheck;
  passage: Case["passages"][number];
  expanded: boolean;
}) {
  const flag = difference(entry);
  const [whole, setWhole] = useState(false);
  const excerpt = entry.excerpt;
  const start = excerpt ? passage.text.indexOf(excerpt) : -1;
  return (
    <details className="measure-source" open={expanded}>
      <summary>
        <span className="measure-name">
          <code>{entry.id}</code>
          {passage.publisher}
          {flag && <strong>{flag}</strong>}
          {!entry.excerpt && <strong>No excerpt</strong>}
        </span>
        <span>
          <small>Local model</small>
          {reading[entry.model]}
        </span>
        <span>
          <small>Rules only</small>
          {reading[entry.rule]}
        </span>
        <span>
          <small>Rules with model</small>
          <b data-side={entry.decision}>{reading[entry.decision]}</b>
        </span>
        <Icon name="down" size={16} />
      </summary>
      <div className="measure-evidence">
        <div>
          {excerpt && (
            <blockquote>
              {whole ? (
                <>
                  {passage.text.slice(0, start)}
                  <mark>{excerpt}</mark>
                  {passage.text.slice(start + excerpt.length)}
                </>
              ) : (
                excerpt
              )}
            </blockquote>
          )}
          {excerpt && start >= 0 && excerpt !== passage.text && (
            <button
              type="button"
              className="text-button measure-context"
              aria-expanded={whole}
              onClick={() => setWhole(!whole)}
            >
              {whole ? "Show excerpt only" : "Read full passage"}
            </button>
          )}
          <p>{entry.reason}</p>
          {entry.calculation && (
            <p className="measure-math">{entry.calculation}</p>
          )}
        </div>
        <dl>
          <div>
            <dt>
              <Icon name="check" size={15} /> Matches
            </dt>
            <dd>{entry.matched.join(", ") || "None identified"}</dd>
          </div>
          <div>
            <dt>
              <Icon name="decision" size={15} /> Gaps
            </dt>
            <dd>{entry.missing.join(", ") || "None identified"}</dd>
          </div>
        </dl>
      </div>
    </details>
  );
}

function elapsed(ms: number) {
  if (ms > 0 && ms < 0.001) return "<0.001ms";
  return ms < 1000 ? num(ms) + "ms" : duration(ms);
}

function ComparisonTrace({ result }: { result: Measurements }) {
  const { spans, latency_ms, trace_id, input_tokens, output_tokens } = result;
  const longest = spans.reduce((max, span) => Math.max(max, span.ms), 0);
  return (
    <details className="measure-trace">
      <summary>
        <span>
          <Icon name="trace" size={16} /> Comparison trace
        </span>
        <span>
          {plural(spans.length, "step")} · {elapsed(latency_ms)}
        </span>
        <Icon name="down" size={16} />
      </summary>
      {spans.length > 0 && (
        <ol aria-label="Comparison steps">
          {spans.map(({ label, ms }, i) => (
            <li key={i}>
              <span>{label}</span>{" "}
              <span className="measure-track" aria-hidden="true">
                <i
                  style={{ width: (longest ? (ms / longest) * 100 : 0) + "%" }}
                />
              </span>
              <code>{elapsed(ms)}</code>
            </li>
          ))}
        </ol>
      )}
      <p>
        Model tokens · {input_tokens === null ? "Unknown" : num(input_tokens)}{" "}
        in / {output_tokens === null ? "Unknown" : num(output_tokens)} out
      </p>
      <p>
        Local trace ID <code>{trace_id}</code>
      </p>
    </details>
  );
}

export function MeasurementComparison({
  item,
  result,
  onResult,
}: {
  item: Case;
  result?: Measurements;
  onResult: (value: Measurements) => void;
}) {
  const { busy, waiting, error, trigger, check, cancel } = useLocalCheck(
    item,
    "/api/compare",
    matchesMeasurements,
    onResult,
  );
  const [open, setOpen] = useState(true);
  const checks = result?.checks ?? [];
  const conflicts = checks.filter(
    (entry) => difference(entry) === "Disagreement",
  );
  const initial =
    conflicts[0] ??
    checks.find(
      (entry) => difference(entry) || entry.rule !== entry.decision,
    ) ??
    checks.find((entry) => entry.missing.length) ??
    checks[0];
  return (
    <section className="measure" aria-label="Measurement comparison">
      <div className="measure-bar">
        <div role="status">
          <h3>
            {busy
              ? "Comparing measurements locally…"
              : result
                ? summary(result)
                : "Do the measurements fit the claim?"}
          </h3>
          {conflicts.length > 0 && (
            <p className="measure-caution">
              <strong>Check {conflicts.map((c) => c.id).join(", ")}.</strong>{" "}
              The rules and model disagree. Check which result belongs to each
              system and whether the test conditions match.
            </p>
          )}
          <p>
            {busy
              ? "The model may keep running if you stop waiting. "
              : !result && "See where the local model and the rules differ. "}
            For human review only. The original verdict stays unchanged.
          </p>
        </div>
        <button
          type="button"
          className={result ? "quiet" : "solid"}
          ref={trigger}
          disabled={waiting && !result}
          aria-disabled={busy || (waiting && !result)}
          aria-expanded={result ? open : undefined}
          aria-controls={result ? "measurement-results" : undefined}
          onClick={result ? () => setOpen(!open) : check}
        >
          <Icon name={result ? (open ? "up" : "down") : "compare"} size={17} />
          {result
            ? open
              ? "Hide comparison"
              : "Show comparison"
            : busy
              ? "Comparing measurements…"
              : "Compare measurements"}
        </button>
        {busy && (
          <button className="text-button" type="button" onClick={cancel}>
            Stop waiting
          </button>
        )}
      </div>
      {error && (
        <p className="warning" role="alert">
          {error}
        </p>
      )}
      {result && (
        <div id="measurement-results" hidden={!open}>
          {checks.map((entry) => (
            <PassageCheck
              key={entry.id}
              entry={entry}
              passage={item.passages.find((p) => p.id === entry.id)!}
              expanded={entry === initial}
            />
          ))}
          <ComparisonTrace result={result} />
        </div>
      )}
    </section>
  );
}
