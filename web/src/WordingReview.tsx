import { Fragment, useState } from "react";
import { useLocalCheck } from "./localCheck";
import {
  duration,
  num,
  policies,
  verdicts,
  type Case,
  type Run,
} from "./domain";
import { Icon } from "./icons";
import { JsonExport } from "./JsonExport";
import {
  differences,
  evidenceGroups,
  matchesPacket,
  type Wording,
} from "./wording";
import "./wording.css";

type Props = {
  item: Case;
  run: Run;
  review?: Wording;
  onReview: (value: Wording) => void;
};

function sourceReading(entry: Wording["checks"][number], review: Wording) {
  const model = {
    supports: "Model reads this as supporting.",
    opposes: "Model reads this as opposing.",
    cites: "Model sees a citation.",
    different: "Model sees different conditions or a different result.",
    uncertain: "Model is uncertain.",
  }[entry.relation];
  const side = (findings: Wording["baseline"]) =>
    findings.support.includes(entry.id)
      ? "supporting"
      : findings.opposing.includes(entry.id)
        ? "opposing"
        : null;
  const before = side(review.baseline);
  const after = side(review.assisted);
  if (before === after)
    return (
      model +
      (after
        ? " Rules kept it as " + after + "."
        : " Rules counted it on neither side.")
    );
  return (
    model +
    (after
      ? " With suggestions, the rules count it as " + after + "."
      : " With suggestions, the rules no longer count it as " + before + ".")
  );
}

function ComparisonRow({
  label,
  findings,
  changed,
}: {
  label: string;
  findings: Wording["baseline"];
  changed: string[];
}) {
  function cell(ids: string[]) {
    if (!ids.length) return <td>None</td>;
    const accessible = ids.map((id) =>
      changed.includes(id) ? id + " (changed)" : id,
    );
    return (
      <td aria-label={accessible.join(", ")}>
        {ids.map((id, index) => (
          <Fragment key={id}>
            {index > 0 && ", "}
            <span className={changed.includes(id) ? "wording-change" : ""}>
              {id}
            </span>
          </Fragment>
        ))}
      </td>
    );
  }
  return (
    <tr>
      <th scope="row">{label}</th>
      {cell(findings.support)}
      {cell(findings.opposing)}
    </tr>
  );
}

function SourceEvidence({ entry }: { entry: Wording["checks"][number] }) {
  const measured = Boolean(entry.columns?.length);
  return (
    <div className="wording-evidence">
      {measured && (
        <div className="wording-extraction">
          <strong>Named measurements</strong> Fixed rules extract these labels
          and values. Extraction alone cannot verify the claim.
        </div>
      )}
      {evidenceGroups(entry).map(({ quote, label, values }) => (
        <div
          key={quote ?? ""}
          className={values.length ? "wording-values" : undefined}
        >
          {label ? (
            <dl>
              <dt>{label}</dt>
              <dd>{quote ?? <em>No sentence selected</em>}</dd>
            </dl>
          ) : (
            <blockquote>{quote}</blockquote>
          )}
          {values.length > 0 && (
            <>
              <ul role="list" aria-label="Measured values">
                {values.map(({ label, value }, index) => (
                  <li key={index}>
                    <span>{label}</span> <strong>{value}</strong>
                  </li>
                ))}
              </ul>
              <div
                className="wording-selection"
                data-selected={values[0].selected}
              >
                {values[0].selected
                  ? "The model chose this sentence as the result."
                  : entry.result === null
                    ? "The model chose no result sentence."
                    : "The model chose a different result sentence."}
              </div>
            </>
          )}
        </div>
      ))}
    </div>
  );
}

export function WordingReview({ item, run, review, onReview }: Props) {
  const { busy, waiting, error, trigger, check, cancel } = useLocalCheck(
    item,
    "/api/review",
    matchesPacket,
    onReview,
  );
  const [open, setOpen] = useState(true);

  const changed = review ? differences(review) : [];
  return (
    <section className="wording" aria-label="Source wording">
      <div className="wording-bar">
        <div>
          <h3>
            Original verdict
            <span className={"tag " + run.verdict}>
              {run.error ? "Incomplete" : verdicts[run.verdict]}
            </span>
            <span>{policies[run.policy]}</span>
          </h3>
          <p role="status">
            {busy ? (
              "Checking locally. The model may keep running if you stop waiting."
            ) : review ? (
              <>
                <strong>Human review required.</strong>{" "}
                {changed.length
                  ? "The checks differ on " + changed.join(", ") + "."
                  : "The source lists stayed the same."}{" "}
                The original verdict is unchanged.
              </>
            ) : (
              "Run two fresh checks, with and without local model suggestions."
            )}
          </p>
        </div>
        <button
          type="button"
          className="quiet"
          ref={trigger}
          disabled={waiting && !review}
          aria-disabled={busy || (waiting && !review)}
          aria-expanded={review ? open : undefined}
          aria-controls={review ? "wording-results" : undefined}
          onClick={review ? () => setOpen(!open) : check}
        >
          <Icon name={review ? (open ? "up" : "down") : "book"} size={16} />
          {review
            ? open
              ? "Hide wording check"
              : "Show wording check"
            : busy
              ? "Checking wording…"
              : "Check source wording"}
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
      {review && (
        <div id="wording-results" hidden={!open}>
          <table aria-label="Source comparison">
            <caption>
              These two fresh checks are separate from the original run.
            </caption>
            <thead>
              <tr>
                <th scope="col">Check</th>
                <th scope="col">Supports</th>
                <th scope="col">Opposes</th>
              </tr>
            </thead>
            <tbody>
              <ComparisonRow
                label="Rules only"
                findings={review.baseline}
                changed={changed}
              />
              <ComparisonRow
                label="Rules with model suggestions"
                findings={review.assisted}
                changed={changed}
              />
            </tbody>
          </table>
          {review.checks.map((entry) => (
            <details key={entry.id}>
              <summary>
                <span>
                  <b>{entry.id}</b>{" "}
                  {item.passages.find((p) => p.id === entry.id)?.publisher}
                </span>
                <span
                  className={changed.includes(entry.id) ? "wording-change" : ""}
                >
                  {changed.includes(entry.id) && <strong>Changed. </strong>}
                  {sourceReading(entry, review)}
                </span>
                <Icon name="down" size={16} />
              </summary>
              <p>{entry.reason}</p>
              <SourceEvidence entry={entry} />
            </details>
          ))}
          <div className="wording-bar">
            <div>
              <p>
                Local trace ID <code>{review.trace_id}</code>
              </p>
              <p>
                Model tokens ·{" "}
                {review.input_tokens === null
                  ? "Unknown"
                  : num(review.input_tokens)}{" "}
                in /{" "}
                {review.output_tokens === null
                  ? "Unknown"
                  : num(review.output_tokens)}{" "}
                out · Runtime {duration(review.latency_ms)}
              </p>
            </div>
            <JsonExport
              name={"wording-" + item.id}
              label="Download wording JSON"
              payload={() => ({
                packet: item,
                original: {
                  policy: run.policy,
                  verdict: run.verdict,
                  trace_id: run.trace_id,
                  error: run.error,
                },
                review,
                human_review_required: true,
              })}
            />
          </div>
        </div>
      )}
    </section>
  );
}
