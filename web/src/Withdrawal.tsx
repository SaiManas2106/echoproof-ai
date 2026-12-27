import { JsonExport } from "./JsonExport";
import { useEffect, useRef, useState } from "react";
import {
  plural,
  roleNames,
  verdicts,
  type Answer,
  type Passage,
  type Run,
} from "./domain";
import { Icon } from "./icons";
import "./withdrawal.css";

type Outcome = Answer & Pick<Run, "verdict" | "notes">;
type Removal = { removed: string[]; result: Outcome };
export type Study = {
  case_id: string;
  claim: string;
  scope: "exact" | "direction";
  passages: Passage[];
  source_trace_id: string;
  source_release: string;
  auditor_release: string;
  intact_check?: {
    scope: string;
    release: string;
    trace_id: string;
    references: { from: string; to: string[]; span_id: string }[];
  };
  proposals: Record<string, string>;
  intact: Outcome;
  removals: Removal[];
};

function label(id: string, outcome: Outcome) {
  if (outcome.opposing.includes(id)) return roleNames.opposing;
  if (outcome.irrelevant.includes(id)) return roleNames.irrelevant;
  const origin = outcome.groups.find((group) => group.includes(id))?.[0];
  if (!origin) return roleNames.unresolved;
  return id === origin ? roleNames.origin : "Grouped with " + origin;
}

function impact(study: Study, { removed, result }: Removal) {
  if (!removed.length)
    return "All sources restored. Select a page to see which findings depend on it.";
  const before = study.intact;
  const lost = new Set(
    before.groups
      .filter((g) => removed.includes(g[0]))
      .flatMap((g) => g.slice(1)),
  );
  const stranded = study.passages.filter(
    (p) => lost.has(p.id) && result.unresolved.includes(p.id),
  );
  const names = (passages: Passage[]) =>
    new Intl.ListFormat("en").format([
      ...new Set(passages.map((p) => p.publisher)),
    ]);
  if (stranded.length) {
    return (
      names(stranded) +
      " can no longer be tied to the withheld measurement. " +
      (stranded.length === 1
        ? "Its attribution is"
        : "Those attributions are") +
      " now unresolved."
    );
  }
  if (
    before.opposing.some((id) => removed.includes(id)) &&
    !result.opposing.length
  )
    return "Removing the contrary result hides the disagreement. The remaining evidence has not grown stronger.";
  if (before.groups.length > result.groups.length)
    return "The remaining passages support fewer original measurements.";
  if (before.groups.length < result.groups.length)
    return "Removing a source increased the origin count. Check for a citation mistaken for a new experiment.";
  if (result.verdict !== before.verdict)
    return "The verdict changed even though the number of supporting origins stayed the same.";
  return "The verdict and origin count hold. Inspect each passage for changes in attribution.";
}

// Keep the intervention separate from the archived run and its original telemetry.
export function comparison(study: Study, selection: Removal) {
  return {
    mode: "offline-replay",
    method:
      "One page withheld at a time. The saved plan stays fixed for each claim. No new model call or Sentry trace.",
    case_id: study.case_id,
    claim: study.claim,
    scope: study.scope,
    source_trace_id: study.source_trace_id,
    source_release: study.source_release,
    auditor_release: study.auditor_release,
    intact_check: study.intact_check,
    proposals: study.proposals,
    passages: study.passages,
    intact: study.intact,
    removed: selection.removed,
    result: selection.result,
  };
}

function IntactCheck({ data }: { data: Study }) {
  const check = data.intact_check;
  if (!check) return null;
  const name = (id: string) =>
    data.passages.find((p) => p.id === id)?.publisher ?? id;
  return (
    <details className="withdraw-proof">
      <summary>
        Two lookups, one destination <span>Sentry · v6</span>
      </summary>
      <p>
        These two <code>follow_reference</code> spans belong to a separate run
        with all four pages. The local ledger identifies the source and
        destination of each call.
      </p>
      {check.references.map((edge) => (
        <div key={edge.span_id}>
          <strong>
            {name(edge.from)} → {edge.to.map(name).join(", ")}
          </strong>
          <code>{edge.span_id}</code>
        </div>
      ))}
      <p>
        Intact trace <code>{check.trace_id}</code>
      </p>
      <p>
        The model proposals and passage assignments match. Only the offline test
        removes a page.
      </p>
    </details>
  );
}

type Props = { study: Study; alternate?: Study; onClose: () => void };
export function Withdrawal({ study, alternate, onClose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const summary = useRef<HTMLDivElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  const [scope, setScope] = useState(study.scope);
  const [page, setPage] = useState<string | undefined>(
    study.intact.groups[0]?.[0] ?? study.removals[0]?.removed[0],
  );
  const current = alternate?.scope === scope ? alternate : study;
  const { passages, intact, removals } = current;
  // Use a passage ID as the page handle, never its position in the other study.
  const selected = removals.find((r) => page && r.removed.includes(page)) ?? {
    removed: [],
    result: intact,
  };
  const { removed, result } = selected;
  const pages = removals.map((removal) => {
    const docs = passages.filter((p) => removal.removed.includes(p.id));
    return {
      removal,
      name: [...new Set(docs.map((p) => p.publisher))].join(" / "),
      url: docs[0].url.split("#")[0],
    };
  });
  return (
    <dialog
      ref={dialog}
      className="withdraw"
      aria-labelledby="withdraw-title"
      aria-describedby="withdraw-info"
      onClose={onClose}
    >
      <div className="withdraw-top">
        <div>
          <div className="eyebrow">Offline re-audit · Fixed plan</div>
          <h2 id="withdraw-title">What if the original disappears?</h2>
        </div>
        <button
          className="quiet"
          aria-label="Close source test"
          onClick={() => dialog.current?.close()}
        >
          <Icon name="close" />
        </button>
      </div>
      <div className="withdraw-inside">
        <p id="withdraw-info">
          Each claim reuses its own saved plan. No new model call, Sentry trace
          or timing.
        </p>
        <div className="withdraw-claim">
          <p>{current.claim}</p>
          {alternate && (
            <div role="group" aria-label="Claim scope">
              {(["exact", "direction"] as const).map((s) => (
                <button
                  key={s}
                  aria-pressed={s === scope}
                  aria-controls="withdraw-impact withdraw-results"
                  onClick={() => setScope(s)}
                >
                  {s === "exact" ? "Exact figure" : "Direction only"}
                </button>
              ))}
            </div>
          )}
        </div>
        <div
          id="withdraw-impact"
          className="withdraw-impact"
          role="status"
          aria-atomic="true"
          ref={summary}
          tabIndex={-1}
        >
          <div>
            <div className="eyebrow">Intact</div>
            <strong>{plural(intact.groups.length, "origin")}</strong>
            <span>{verdicts[intact.verdict]}</span>
          </div>
          <Icon name="arrow" size={24} />
          <div className="withdraw-after">
            <div className="eyebrow">
              {removed.length ? "Withheld · " + removed.join(", ") : "Restored"}
            </div>
            <strong>{plural(result.groups.length, "origin")}</strong>
            <span>{verdicts[result.verdict]}</span>
          </div>
          <p>{impact(current, selected)}</p>
        </div>
        <IntactCheck data={current} />
        <div className="withdraw-body">
          <section aria-label="Source selection">
            <div className="withdraw-head">
              <h3>Remove one page</h3>
              <button
                className="text-button"
                aria-controls="withdraw-impact withdraw-results"
                aria-disabled={!removed.length}
                onClick={() => setPage(undefined)}
              >
                <Icon name="replay" size={14} />
                Restore all
              </button>
            </div>
            <div
              className="withdraw-choices"
              role="group"
              aria-label="Choose a page to withhold"
            >
              {pages.map(({ removal, name, url }) => {
                const active = selected === removal;
                const ids = removal.removed.join(", ");
                const duplicate = pages.some(
                  (p) => p.name === name && p.removal !== removal,
                );
                return (
                  <button
                    key={ids}
                    aria-label={
                      "Remove " + name + (duplicate ? " · " + ids : "")
                    }
                    aria-pressed={active}
                    aria-controls="withdraw-impact withdraw-results"
                    title={url}
                    onClick={() =>
                      setPage(active ? undefined : removal.removed[0])
                    }
                  >
                    <span>
                      <strong>{name}</strong>
                      <small>{url.replace(/^https:\/\//, "")}</small>
                    </span>
                    <span>{active ? "Removed" : ids}</span>
                  </button>
                );
              })}
            </div>
            <button
              className="withdraw-jump"
              aria-controls="withdraw-impact"
              onClick={() => {
                summary.current?.focus({ preventScroll: true });
                summary.current?.scrollIntoView({ block: "center" });
              }}
            >
              <span>
                {plural(result.groups.length, "origin")} ·{" "}
                {verdicts[result.verdict]}
              </span>
              <span>
                View impact <Icon name="down" size={14} />
              </span>
            </button>
          </section>
          <section id="withdraw-results" aria-label="Passage outcomes">
            <div className="withdraw-head">
              <h3>What changed?</h3>
              <span>Open a row to read it</span>
            </div>
            {passages.map((p) => {
              const missing = removed.includes(p.id);
              const before = label(p.id, intact);
              const after = missing ? "Removed" : label(p.id, result);
              return (
                <details
                  key={p.id}
                  className="withdraw-row"
                  data-changed={before !== after}
                >
                  <summary>
                    <span>
                      <Icon name="right" size={15} />
                      <b>{p.id}</b> {p.publisher}
                    </span>
                    <span>
                      {before !== after && (
                        <>
                          {before}
                          <span className="withdraw-to"> to </span>
                          <Icon name="arrow" size={14} />
                        </>
                      )}
                      <strong>{after}</strong>
                    </span>
                  </summary>
                  <div>
                    <p>{p.text}</p>
                    <p>
                      <b>Original proposal</b> {current.proposals[p.id]}
                    </p>
                    <p>
                      <b>Intact</b> {intact.notes[p.id]}
                    </p>
                    {removed.length > 0 && (
                      <p>
                        <b>After removal</b>{" "}
                        {missing
                          ? "Withheld with its source page."
                          : result.notes[p.id]}
                      </p>
                    )}
                  </div>
                </details>
              );
            })}
          </section>
        </div>
      </div>
      <div className="withdraw-foot">
        <div>
          Saved plan · {current.source_release} &nbsp; / &nbsp; Audit ·{" "}
          {current.auditor_release}
          <div>
            Source reference <code>{current.source_trace_id}</code>
          </div>
        </div>
        <JsonExport
          className="solid"
          label="Download comparison"
          name={
            current.case_id +
            (removed.length ? "-without-" + removed.join("-") : "-intact")
          }
          payload={() => comparison(current, selected)}
        />
      </div>
    </dialog>
  );
}
