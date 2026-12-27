import { useRef, useState } from "react";
import {
  activeSteps,
  nextStep,
  num,
  plural,
  tokens,
  type Run,
  type Step,
} from "./domain";
import { Icon } from "./icons";
import "./trace.css";

interface ClockProps {
  run: Run;
  time: number;
  playing: boolean;
  onSeek: (ms: number) => void;
  onToggle: () => void;
}
export function Playback({ run, time, playing, onSeek, onToggle }: ClockProps) {
  const done = time >= run.latency_ms;
  const active = activeSteps(run, time);
  const label = done ? "Replay run" : playing ? "Pause" : "Resume";
  const current = active.at(-1);
  const next = nextStep(run, time);
  return (
    <div className="player">
      <div className="row">
        <button className="solid" onClick={onToggle} aria-label={label}>
          <Icon name={playing ? "pause" : "play"} size={15} />
          <span>{label}</span>
        </button>
        <button
          className="quiet next"
          onClick={() => onSeek(next?.start_ms ?? (done ? 0 : run.latency_ms))}
          aria-label={done ? "Rewind to start" : "Next step"}
          title={done ? "Rewind to start" : "Next step"}
        >
          <Icon name={done ? "replay" : "next"} size={16} />
        </button>
        <div className="seek">
          <input
            aria-label="Elapsed time"
            type="range"
            min={0}
            max={run.latency_ms}
            step="any"
            value={time}
            onChange={(e) => onSeek(Number(e.target.value))}
            aria-valuetext={elapsed(time)}
          />
          <div className="seekline" aria-hidden="true">
            <div
              className="progress"
              style={{ width: (100 * time) / (run.latency_ms || 1) + "%" }}
            />
            {run.steps.map((s, i) => (
              <span
                key={i}
                style={{
                  left: (100 * s.start_ms) / (run.latency_ms || 1) + "%",
                }}
              />
            ))}
          </div>
        </div>
        <time>
          {done
            ? elapsed(run.latency_ms)
            : elapsed(time) + " / " + elapsed(run.latency_ms)}
        </time>
      </div>
      {!done && (
        <div className="player-info">
          {current
            ? current.name.replaceAll("_", " ") + " · In progress at cursor"
            : "Between steps"}
        </div>
      )}
    </div>
  );
}

// Preserve sub-millisecond differences between local tool calls.
function elapsed(ms: number) {
  if (ms === 0) return "0ms";
  if (ms < 0.01) return "<0.01ms";
  if (ms < 1000) return Number(ms.toFixed(2)) + "ms";
  return (ms / 1000).toFixed(3) + "s";
}

function modelShare(step: Step, total: number) {
  const share = (100 * step.duration_ms) / total;
  if (share > 99.9 && share < 100) return ">99.9%";
  if (share > 0 && share < 0.1) return "<0.1%";
  return Number(share.toFixed(1)) + "%";
}

function isCheck(step: Step) {
  return step.kind === "tool" && step.name !== "search_passages";
}

function StepRows({
  label,
  steps,
  start,
  end,
  time,
  finished,
  current,
  inspect,
}: {
  label: string;
  steps: Step[];
  start: number;
  end: number;
  time: number;
  finished: boolean;
  current: Step;
  inspect: (step: Step) => void;
}) {
  const interval = end - start;
  const percent = (ms: number) => (100 * ms) / (interval || 1) + "%";
  const cursor = !finished && time >= start && time < end;
  return (
    <div className="trace-phase" role="group" aria-label={label}>
      <div className="trace-ruler">
        <strong>{label}</strong>
        <div>
          <span>{start ? "+0ms" : "0ms"}</span>
          <span>
            {start ? "+" : ""}
            {elapsed(interval)}
          </span>
        </div>
        <span>Duration</span>
      </div>
      {steps.map((step, index) => {
        const name = step.name.replaceAll("_", " ");
        const id = finished && isCheck(step) && step.ids[0];
        return (
          <button
            key={index}
            className={"spanrow " + step.kind}
            aria-pressed={current === step}
            title={name + " · " + step.duration_ms + "ms"}
            onClick={() => inspect(step)}
          >
            <span className="trace-name">
              <Icon name={step.kind} size={16} />
              <span>{name}</span>
              {id && <small>{id}</small>}
            </span>
            <span className="trace-track" aria-hidden="true">
              <span
                className="trace-bar"
                style={{
                  left:
                    "min(calc(100% - 3px), " +
                    percent(step.start_ms - start) +
                    ")",
                  width: percent(step.duration_ms),
                }}
              />
              {cursor && <i style={{ left: percent(time - start) }} />}
            </span>
            <time>{elapsed(step.duration_ms)}</time>
          </button>
        );
      })}
    </div>
  );
}

export function Trace({
  run,
  time,
  onSeek,
  live = false,
}: {
  run: Run;
  time: number;
  onSeek: (ms: number) => void;
  live?: boolean;
}) {
  const [chosen, setChosen] = useState<Step>();
  const [fullRun, setFullRun] = useState(false);
  const chart = useRef<HTMLElement>(null);
  const detail = useRef<HTMLElement>(null);
  const finished = time >= run.latency_ms;
  const steps = [...run.steps].sort(
    (a, b) => a.start_ms - b.start_ms || b.duration_ms - a.duration_ms,
  );
  const model = steps.find((s) => s.kind === "model");
  const decision =
    steps.find((s) => s.name === "validate_claim") ??
    steps.findLast((s) => s.kind === "decision");
  const current = finished
    ? (chosen ?? model ?? steps[0])
    : (activeSteps(run, time).at(-1) ??
      steps.findLast((s) => s.start_ms <= time) ??
      steps[0]);
  if (!current) return <p>No steps captured.</p>;
  const complete = finished || time >= current.start_ms + current.duration_ms;
  const checks = steps.filter(isCheck);
  const position = checks.indexOf(current);
  const passage = current.ids[0];

  // Split only at a clean boundary. Nested spans stay on one clock and
  // gaps between calls remain visible, including the wait after the model.
  const boundary = model ? model.start_ms + model.duration_ms : 0;
  const cut = steps.findIndex((s) => s.start_ms >= boundary);
  const canSplit =
    cut > 0 &&
    boundary < run.latency_ms &&
    steps.slice(0, cut).every((s) => s.start_ms + s.duration_ms <= boundary);
  const split = canSplit && !fullRun;

  function inspect(step: Step) {
    setChosen(step);
    onSeek(run.latency_ms);
    // In a stacked layout the inspector can sit well below the selected row.
    if (
      chart.current &&
      detail.current &&
      detail.current.getBoundingClientRect().top >
        chart.current.getBoundingClientRect().top
    ) {
      detail.current.focus({ preventScroll: true });
      detail.current.scrollIntoView({ block: "start" });
    }
  }

  const shared = { time, finished, current, inspect };
  return (
    <div className="split trace-view">
      <section ref={chart} className="waterfall" aria-label="Recorded steps">
        <div className="trace-overview">
          <div className="trace-summary">
            <Icon name={model ? "model" : "timer"} size={20} />
            <div>
              {model && run.latency_ms > 0 ? (
                <>
                  <strong>
                    Model time · {modelShare(model, run.latency_ms)}
                  </strong>
                  <span>
                    {elapsed(model.duration_ms)} of {elapsed(run.latency_ms)}{" "}
                    total
                  </span>
                </>
              ) : (
                <>
                  <strong>{elapsed(run.latency_ms)} total</strong>
                  <span>
                    {plural(steps.length, "step")} ·{" "}
                    {model ? "Model call" : "No model call"}
                  </span>
                </>
              )}
            </div>
          </div>
          {canSplit && (
            <div className="trace-scale" role="group" aria-label="Time scale">
              <button aria-pressed={split} onClick={() => setFullRun(false)}>
                By phase
              </button>
              <button aria-pressed={!split} onClick={() => setFullRun(true)}>
                Full run
              </button>
            </div>
          )}
        </div>
        {split ? (
          <>
            <StepRows
              {...shared}
              label="Model phase"
              steps={steps.slice(0, cut)}
              start={0}
              end={boundary}
            />
            <StepRows
              {...shared}
              label="After model"
              steps={steps.slice(cut)}
              start={boundary}
              end={run.latency_ms}
            />
          </>
        ) : (
          <StepRows
            {...shared}
            label="App step"
            steps={steps}
            start={0}
            end={run.latency_ms}
          />
        )}
        <div className="trace-legend">
          {(["tool", "model", "decision"] as const).map(
            (kind) =>
              steps.some((s) => s.kind === kind) && (
                <span key={kind} className={kind}>
                  <Icon name={kind} size={15} />
                  {kind}
                </span>
              ),
          )}
          {split && <span>Second scale starts at model completion</span>}
        </div>
      </section>
      <aside
        ref={detail}
        className="inspector trace-detail"
        aria-live="polite"
        tabIndex={-1}
        aria-label="Step details"
      >
        {finished && checks.length > 0 && (
          <div className="audit-nav">
            <button
              className="text-button"
              onClick={() => setChosen(checks[(position + 1) % checks.length])}
            >
              {position < 0
                ? "Step through audit"
                : position + 1 === checks.length
                  ? "First check"
                  : "Next check"}
              <Icon name="next" size={16} />
            </button>
            <span>
              {position < 0
                ? plural(checks.length, "check")
                : position + 1 + " / " + checks.length}
            </span>
          </div>
        )}
        <div className="trace-selection">
          <div className={"trace-kind " + current.kind}>
            <Icon name={current.kind} size={16} />
            {current.kind}
          </div>
          <span>
            Step {steps.indexOf(current) + 1} of {steps.length}
          </span>
        </div>
        <h3>
          {current.name.replaceAll("_", " ")}
          {complete && position >= 0 && passage && " · " + passage}
        </h3>
        <div className="trace-clock">
          <strong>{elapsed(current.duration_ms)}</strong>
          <span>
            {num(current.start_ms)} →{" "}
            {num(current.start_ms + current.duration_ms)} ms
          </span>
        </div>
        <p>
          {complete
            ? current.detail
            : time < current.start_ms
              ? "This step has not started at the selected time."
              : "In progress at the selected time. Results appear when this step finishes."}
        </p>
        {finished && position >= 0 && passage && run.notes[passage] && (
          <p className="audit-finding">
            <strong>Final review · {passage}</strong> {run.notes[passage]}
          </p>
        )}
        {current.name === "resolve_origins" && (
          <p className="trace-caveat">
            {live
              ? "This step includes traversal. Its time overlaps the tool calls inside it."
              : "This recording timed the summary only. The agent had already resolved the origins."}
          </p>
        )}
        {complete && current.kind === "model" && (
          <dl className="token-count">
            <div>
              <dt>Input tokens</dt>
              <dd>
                {current.input_tokens == null
                  ? "Unknown"
                  : num(current.input_tokens)}
              </dd>
            </div>
            <div>
              <dt>Output tokens</dt>
              <dd>
                {current.output_tokens == null
                  ? "Unknown"
                  : num(current.output_tokens)}
              </dd>
            </div>
          </dl>
        )}
        {(model || decision) && (
          <div className="trace-jump">
            <span>Jump to</span>
            {model && (
              <button className="text-button" onClick={() => inspect(model)}>
                Model
              </button>
            )}
            {decision && (
              <button className="text-button" onClick={() => inspect(decision)}>
                Final decision
              </button>
            )}
          </div>
        )}
        <button
          className="trace-return text-button"
          onClick={() => {
            chart.current
              ?.querySelector<HTMLButtonElement>("[aria-pressed=true].spanrow")
              ?.focus();
          }}
        >
          Back to selected step
        </button>
        <div className="note">
          <div className="eyebrow">Trace ID</div>
          <code>{run.trace_id}</code>
          <p>
            {run.mode === "local"
              ? "Local SDK capture. Nothing was sent to Sentry."
              : "Hosted export enabled. Receipt is unverified."}{" "}
            This timeline uses the app's clock.
          </p>
        </div>
        <p>
          {run.model ?? "Deterministic"} ·{" "}
          {!run.model
            ? "No model call"
            : finished
              ? tokens(run) + " tokens"
              : "Final usage shown after playback"}
        </p>
      </aside>
    </div>
  );
}
