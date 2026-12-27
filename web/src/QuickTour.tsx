import { useEffect, useRef, useState } from "react";
import original from "./samples/original-exact.json";
import retest from "./samples/retest-exact.json";
import { auditWindow } from "./Hosted";
import { plural, type Run } from "./domain";
import { Icon, Mark } from "./icons";
import "./quicktour.css";

const steps = [
  {
    title: "Who measured 25%?",
    body: "An origin is the test behind a claim. AWS and Real Python cite the CPython team's benchmark. Phoronix ran fresh tests but its passage gives no 25% average.",
    label: "Open exact claim",
    destination: "exact",
  },
  {
    title: "What if any speedup counts?",
    body: "Keep the same four passages. Ask only whether CPython 3.11 was faster than 3.10. Now the independent Phoronix test counts as a second origin.",
    label: "Open broader claim",
    destination: "broad",
  },
  {
    title: "What did the timer miss?",
    body: "In a separate Sentry run, the resolver timer started after the checks finished. The retest timed the whole audit. The verdict stayed the same.",
    label: "Open Sentry evidence",
    destination: "proof",
  },
] as const;

function OriginCounts({ runs, broad }: { runs: Run[]; broad: boolean }) {
  const rows = broad
    ? [
        ["25% average", "python-exact", "echoproof"],
        ["Any speedup", "python-broad", "echoproof"],
      ]
    : [
        ["Conventional", "python-exact", "conventional"],
        ["EchoProof", "python-exact", "echoproof"],
      ];
  return (
    <>
      <div className="eyebrow">
        {broad ? "EchoProof" : "25% average"} · v1 replay
      </div>
      {rows.map(([label, id, policy]) => {
        const run = runs.find((r) => r.case_id === id && r.policy === policy);
        return (
          <div className="tour-reading" key={label}>
            <span>{label}</span>
            <span
              className="tour-symbols"
              data-policy={policy}
              aria-hidden="true"
            >
              {run?.groups.map((group) => (
                <Mark key={group[0]} />
              ))}
            </span>
            <strong>
              {run ? plural(run.groups.length, "origin") : "Unavailable"}
            </strong>
          </div>
        );
      })}
    </>
  );
}

function TimingCounts() {
  return (
    <>
      <div className="eyebrow">Checks inside the resolver span</div>
      {[original, retest].map(({ sdk }, i) => {
        const window = auditWindow(sdk.spans);
        return (
          <div className="tour-reading" key={i}>
            <span>{i === 0 ? "Original · v2" : "Retest · v6"}</span>
            <span className="tour-checks" aria-hidden="true">
              {window?.checks.map((check) => (
                <i
                  key={check.span_id}
                  className={
                    window.inside.includes(check) ? "inside" : undefined
                  }
                />
              ))}
            </span>
            <strong>{window?.coverage ?? "Unavailable"}</strong>
          </div>
        );
      })}
    </>
  );
}

export function QuickTour({
  runs,
  onClose,
  onExplore,
}: {
  runs: Run[];
  onClose: () => void;
  onExplore?: (destination: (typeof steps)[number]["destination"]) => void;
}) {
  const panel = useRef<HTMLDialogElement>(null);
  const [index, setIndex] = useState(0);
  const page = steps[index];
  const last = index === steps.length - 1;
  useEffect(() => {
    panel.current?.showModal();
  }, []);
  function move(to: number) {
    if (to < 0) return;
    if (to >= steps.length) return panel.current?.close();
    panel.current?.scrollTo(0, 0);
    setIndex(to);
  }
  return (
    <dialog
      className="tour"
      ref={panel}
      aria-label="Quick tour"
      aria-describedby="tour-title tour-summary"
      onClose={onClose}
      onClick={(e) => {
        if (e.target === e.currentTarget) e.currentTarget.close();
      }}
    >
      <div className="tour-top">
        <div className="eyebrow" aria-live="polite">
          Quick tour · 0{index + 1} / 0{steps.length}
        </div>
        <button
          aria-label="Close quick tour"
          onClick={() => panel.current?.close()}
        >
          <Icon name="close" />
        </button>
      </div>
      <div aria-live="polite" aria-atomic="true">
        <div className="tour-stage">
          <h2 id="tour-title">{page.title}</h2>
          <div className="tour-chart">
            {last ? (
              <TimingCounts />
            ) : (
              <OriginCounts runs={runs} broad={page.destination === "broad"} />
            )}
          </div>
        </div>
        <div className="tour-copy">
          <p id="tour-summary">{page.body}</p>
          {onExplore && (
            <button
              className="text-button"
              onClick={() => {
                panel.current?.close();
                onExplore(page.destination);
              }}
            >
              {page.label} <Icon name="arrow" size={16} />
            </button>
          )}
        </div>
      </div>
      <div className="tour-nav">
        <button
          className="quiet"
          aria-disabled={index === 0}
          onClick={() => move(index - 1)}
        >
          Back
        </button>
        <span className="tour-progress" aria-hidden="true">
          {steps.map((s, i) => (
            <i
              key={s.destination}
              className={i === index ? "current" : undefined}
            />
          ))}
        </span>
        <button className="solid" onClick={() => move(index + 1)}>
          {last ? "Finish" : "Next"}{" "}
          <Icon name={last ? "check" : "right"} size={16} />
        </button>
      </div>
    </dialog>
  );
}
