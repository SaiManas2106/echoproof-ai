import { JsonExport } from "./JsonExport";
import { StrictMode, useState, useEffect, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import replay from "./samples/replay.json";
import answers from "../../cases/answers.json";
import masked from "./samples/removal.json";
import { Withdrawal, type Study } from "./Withdrawal";
import {
  activeSteps,
  bestRun,
  checkRecording,
  duration,
  expectedVerdict,
  headline,
  policies,
  plural,
  exportData,
  sources,
  tokens,
  verdicts,
  type Answer,
  type Case,
  type Dataset,
  type Policy,
  type Run,
  type View,
} from "./domain";
import { ImportPacket, type LocalResult } from "./ImportPacket";
import { RetryNotice, useRetryDelay } from "./RetryNotice";
import { EvidenceMap, Inspector } from "./Map";
import { Icon, Mark, type IconName } from "./icons";
import { Playback, Trace } from "./Trace";
import { Hosted, type CaptureKey } from "./Hosted";
import { ReviewNote, SettingCheck } from "./ReviewNote";
import { WordingReview } from "./WordingReview";
import type { Wording } from "./wording";
import { MeasurementComparison } from "./MeasurementComparison";
import type { Measurements } from "./measurements";
import { applicability } from "./review";
import { QuickTour } from "./QuickTour";
import { EchoField } from "./EchoField";
import "./style.css";
import "./hosted.css";
import "./review.css";
import "./workbench.css";

const data = replay as unknown as Dataset;
const studies = masked as unknown as Record<string, Study>;
const archiveKeys: Record<string, Answer> = answers;
const caseOrder = [
  "python-exact",
  "python-broad",
  "python",
  "typescript",
  "independent",
  "mixed",
];
const cases = data.cases
  .filter((c) => data.runs.some((r) => r.case_id === c.id))
  .sort(
    (a, b) =>
      (caseOrder.indexOf(a.id) + 1 || 100) -
      (caseOrder.indexOf(b.id) + 1 || 100),
  );
const names = Object.keys(policies) as Policy[];
const views: Record<View, IconName> = {
  Evidence: "graph",
  Trace: "trace",
  Compare: "compare",
};
const descriptions = {
  conventional: "Model groups the passages",
  prompted: "Model with extra citation rules",
  links: "Follow references without a model",
  echoproof: "Model plan and evidence checks",
};
const shortcuts: Record<string, [string, string]> = {
  python: ["python-exact", "Add a fourth source"],
  "python-exact": ["python-broad", "Ask about any speedup"],
  "python-broad": ["python-exact", "Check the exact 25%"],
};

function Picker({
  caption,
  title,
  current,
  children,
  onChange,
  disabled = false,
}: {
  caption: string;
  title: string;
  current: string;
  children: ReactNode;
  onChange: (v: string) => void;
  disabled?: boolean;
}) {
  return (
    <label className="picker">
      <span>{title}</span>
      <Icon name="down" size={16} />
      <select
        value={current}
        onChange={(e) => onChange(e.target.value)}
        aria-label={caption}
        disabled={disabled}
      >
        {children}
      </select>
    </label>
  );
}

function Comparison({
  runs,
  select,
  switchExample,
}: {
  runs: Run[];
  select: (r: Run) => void;
  switchExample: (id: string) => void;
}) {
  const id = runs[0].case_id;
  const key = archiveKeys[id];
  const slowest = Math.max(1, ...runs.map((r) => r.latency_ms));
  const example =
    id === "python-exact"
      ? "holdout-c"
      : id === "holdout-c"
        ? "python-exact"
        : undefined;
  return (
    <div className="comparison">
      {key && (
        <div className="compare-key">
          <div aria-live="polite">
            <strong>Author’s key · {verdicts[expectedVerdict(key)]}</strong>
            <span>
              {id === "python-exact"
                ? "Phoronix measured a speedup but gave no 25% average in p4."
                : id === "holdout-c"
                  ? "EchoProof caught the dispute but missed Keel’s drop from 18 to 15 seconds in p4."
                  : key.groups.length
                    ? "Supporting evidence comes from " +
                      key.groups.map((group) => group[0]).join(", ") +
                      "."
                    : "The key identifies no supporting measurement."}
            </span>
          </div>
          {example && cases.some((c) => c.id === example) && (
            <button
              className="text-button"
              onClick={() => switchExample(example)}
            >
              {id === "python-exact"
                ? "Inspect a missed origin"
                : "Return to 25% claim"}
              <Icon name="arrow" size={15} />
            </button>
          )}
        </div>
      )}
      <div className="compare-row compare-titles eyebrow">
        <span>Policy</span>
        <span>Policy verdict</span>
        <span>Origins</span>
        <span>Tokens</span>
        <span>Latency</span>
      </div>
      {runs.map((r) => {
        const check = key && checkRecording(r, key);
        const match = check?.label === "Matches key";
        return (
          <button
            key={r.policy}
            className={"compare-row " + r.policy}
            onClick={() => select(r)}
          >
            <span>
              <strong>{policies[r.policy]}</strong>
              <small>{descriptions[r.policy]}</small>
            </span>
            <span className="compare-verdict">
              <span className={"tag " + (match ? r.verdict : "")}>
                {verdicts[r.verdict]}
              </span>
              {check && (
                <small className={match ? "key-match" : "key-difference"}>
                  <Icon name={match ? "check" : "decision"} size={13} />
                  {check.label}
                  {check.differences.length > 0 &&
                    " · " + check.differences.join(", ")}
                </small>
              )}
            </span>
            <span data-label="Origins">{r.groups.length}</span>
            <span data-label="Tokens">{r.model ? tokens(r) : "—"}</span>
            <span data-label="Latency">
              {duration(r.latency_ms)}
              <span className="latency-scale" aria-hidden="true">
                <i style={{ width: (100 * r.latency_ms) / slowest + "%" }} />
              </span>
            </span>
            <Icon name="right" />
          </button>
        );
      })}
      <p>
        One archived run per policy. The author’s key checks each passage and
        its origin. Listed IDs differ from the key. Open a row to inspect the
        assignments. Latency varies by run.
      </p>
    </div>
  );
}

function Investigation({
  item,
  run,
  onChange,
  view,
  onView,
  custom,
  live,
  obscured,
  busy,
}: {
  item: Case;
  run: Run;
  onChange: (policy: Policy) => void;
  view: View;
  onView: (v: View) => void;
  custom: boolean;
  live: boolean;
  obscured: boolean;
  busy: boolean;
}) {
  const { passages } = item;
  const [selected, select] = useState(
    passages.find((p) => p.id === "p4") ??
      passages.find((p) => p.links.length > 0) ??
      passages[0],
  );
  const [time, seek] = useState(run.latency_ms);
  const [playing, setPlaying] = useState(false);
  const replaying = playing || time < run.latency_ms;
  const canReview = view === "Evidence" && !replaying && !busy;
  const [wording, setWording] = useState<Wording>();
  const [measurements, setMeasurements] = useState<Measurements>();
  const source = custom ? "import" : live ? "live" : "replay";
  const active = replaying ? activeSteps(run, time).flatMap((s) => s.ids) : [];
  const onSeek = (t: number) => {
    setPlaying(false);
    seek(t);
  };
  function toggle() {
    if (!playing && time >= run.latency_ms) {
      seek(0);
    }
    setPlaying(!playing);
  }
  useEffect(() => {
    if (obscured) setPlaying(false);
  }, [obscured]);
  useEffect(() => {
    if (!playing) return;
    const stop = () => setPlaying(false);
    const modal = (event: FocusEvent) => {
      if (
        event.target instanceof Element &&
        event.target.closest("dialog[open]")
      )
        stop();
    };
    const visibility = () => {
      if (document.hidden) stop();
    };
    document.addEventListener("visibilitychange", visibility);
    document.addEventListener("focusin", modal);
    let frame: number;
    const started = performance.now() - time;
    const tick = (ts: number) => {
      const ms = Math.min(Math.max(0, ts - started), run.latency_ms);
      seek(ms);
      if (ms >= run.latency_ms) setPlaying(false);
      else frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(frame);
      document.removeEventListener("visibilitychange", visibility);
      document.removeEventListener("focusin", modal);
    };
  }, [playing, run]);
  return (
    <>
      {canReview && live && (
        <>
          <SettingCheck
            setting={applicability({ item, run, source })}
            showReasons
          />
          {!run.error && (
            <MeasurementComparison
              item={item}
              result={measurements}
              onResult={setMeasurements}
            />
          )}
          <WordingReview
            item={item}
            run={run}
            review={wording}
            onReview={setWording}
          />
        </>
      )}
      {view === "Evidence" ? (
        <div className="split">
          <EvidenceMap
            item={item}
            run={run}
            replaying={replaying}
            selected={selected}
            onSelect={select}
            active={active}
          />
          <Inspector
            item={item}
            run={run}
            replaying={replaying}
            custom={custom}
            baseline={
              live
                ? undefined
                : data.runs.find(
                    (r) =>
                      r.case_id === item.id &&
                      r.policy === "conventional" &&
                      !r.error,
                  )
            }
            selected={selected}
            onSelect={select}
          />
        </div>
      ) : (
        <Trace run={run} time={time} onSeek={onSeek} live={live} />
      )}
      <div className="instrument">
        <Playback
          run={run}
          time={time}
          playing={playing}
          onSeek={onSeek}
          onToggle={toggle}
        />
        <div className={canReview ? "metrics row review-ready" : "metrics row"}>
          {!replaying && (
            <span>{run.model ? tokens(run) + " tokens" : "No model"}</span>
          )}
          {canReview && <ReviewNote item={item} run={run} source={source} />}
          <button
            className="text-button"
            onClick={() => onView(view === "Trace" ? "Evidence" : "Trace")}
          >
            {view === "Trace" ? "View map" : "View trace"}{" "}
            <Icon name="arrow" size={15} />
          </button>
        </div>
      </div>
      {run.error && (
        <p role="alert" className="warning">
          Agent did not complete · {run.error}
        </p>
      )}
      {!live &&
        run.policy !== "echoproof" &&
        data.runs.some(
          (r) => r.case_id === item.id && r.policy === "echoproof",
        ) && (
          <div className="baseline">
            <span>{descriptions[run.policy]}</span>
            <button
              className="text-button"
              onClick={() => onChange("echoproof")}
            >
              Inspect EchoProof replay <Icon name="arrow" size={15} />
            </button>
          </div>
        )}
    </>
  );
}

function App() {
  const [archive, setItem] = useState(cases[0]);
  const [local, setLocal] = useState<LocalResult | null>(null);
  const item = local?.packet ?? archive;

  const [view, setView] = useState<View>("Evidence");
  const [tour, setTour] = useState(false);
  const [exampleVisit, setExampleVisit] = useState(0);
  const [proof, setProof] = useState<CaptureKey>();
  const [testing, setTesting] = useState(false);
  const [policy, setPolicy] = useState<Policy>("echoproof");
  const [liveRun, setLive] = useState<Run | null>(null);
  const live = local?.run ?? liveRun;
  const [enabled, setEnabled] = useState(false);
  const [busy, setBusy] = useState(false);
  const delay = useRetryDelay();
  const [message, setMessage] = useState("");
  const recordings = names.flatMap((p) =>
    data.runs
      .filter((r) => r.case_id === archive.id && r.policy === p)
      .slice(0, 1),
  );
  const run = live ?? bestRun(recordings, policy);
  const next = shortcuts[item.id];
  const comparison = view === "Compare";
  const candidate = live
    ? (live as Run & { withdrawal?: Study }).withdrawal
    : studies[item.id];
  const study =
    !comparison &&
    run.policy === "echoproof" &&
    candidate &&
    candidate.case_id === item.id &&
    candidate.source_trace_id === run.trace_id &&
    candidate.claim === item.claim
      ? candidate
      : undefined;
  const alternate =
    !live && study && (item.id === "python-exact" || item.id === "python-broad")
      ? studies[item.id === "python-exact" ? "python-broad" : "python-exact"]
      : undefined;
  const livePolicy = live && study?.source_release?.match(/^echoproof@(\d+)$/);
  const localLabel = livePolicy
    ? "Local policy v" + livePolicy[1]
    : "Local policy";
  const count = sources(item);
  const baseline = recordings.find(
    (r) => r.policy === "conventional" && !r.error,
  );
  const isAudit =
    run.policy === "echoproof" && !comparison && !live && !run.error;
  const capture =
    !live &&
    (item.id === "python-exact" && (comparison || run.policy === "conventional")
      ? "baseline"
      : item.id === "python-exact" && isAudit
        ? "exact"
        : item.id === "python-broad" && (comparison || isAudit)
          ? "broad"
          : undefined);

  useEffect(() => {
    if (
      location.protocol === "file:" ||
      !["localhost", "127.0.0.1", "[::1]"].includes(location.hostname)
    )
      return;
    const ctl = new AbortController();
    fetch("/api/health", { signal: ctl.signal })
      .then((response) => response.json())
      .then((health) => setEnabled(health.live === true))
      .catch(() => {});
    return () => ctl.abort();
  }, []);
  function change(v: View, p: Policy = run.policy, id = item.id) {
    if (busy) return;
    setLocal(null);
    setItem(cases.find((c) => c.id === id) ?? archive);
    setView(v);
    setPolicy(p);
    setLive(null);
    setMessage("");
  }
  function showWorkspace(v: View, p?: Policy) {
    if (p) change(v, p);
    else setView(v);
    requestAnimationFrame(() => {
      const heading = document.getElementById("work-title");
      heading?.focus({ preventScroll: true });
      if (heading && heading.getBoundingClientRect().top < 0)
        heading.scrollIntoView({ block: "start" });
    });
  }
  async function investigate() {
    if (busy || EchoRetry.getSnapshot()) return;
    setMessage("");
    setBusy(true);
    try {
      const res = await fetch("/api/run", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-EchoProof-Withdrawal": "1",
        },
        body: JSON.stringify({ case_id: item.id, policy: run.policy }),
      });
      if (EchoRetry.handle(res)) return;
      if (!res.ok) throw Error();
      const result: Run = await res.json();
      if (
        result.case_id !== item.id ||
        result.policy !== run.policy ||
        !Array.isArray(result.steps) ||
        !Array.isArray(result.groups) ||
        !result.trace_id
      )
        throw Error();
      setLive(result);
    } catch {
      setMessage(
        "Live run unavailable. Check the local API and Ollama. The displayed run has not changed.",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <header className="mast">
        <div className="frame bar">
          <div className="brand">
            <Mark /> EchoProof<span>AI</span>
          </div>
          <nav aria-label="Investigation views" className="row">
            {(Object.keys(views) as View[]).map((v) => (
              <button
                disabled={busy || (Boolean(live) && v === "Compare")}
                key={v}
                onClick={() => (v === "Compare" ? change(v) : setView(v))}
                aria-current={view === v ? "page" : undefined}
              >
                <Icon name={views[v]} />
                {v}
              </button>
            ))}
          </nav>
          <div className="utilities row">
            <span
              className={"mode " + (live ? "fresh" : "")}
              role="status"
              aria-label="Execution mode"
            >
              <i />
              {local
                ? "Local inference"
                : live
                  ? "Live result"
                  : "Recorded replay"}
            </span>
            <button
              type="button"
              className="tour-trigger"
              aria-label="Quick tour"
              aria-haspopup="dialog"
              onClick={() => setTour(true)}
              disabled={busy}
            >
              <Icon name="guide" size={18} />
              <span className="tour-full">Quick tour</span>
              <span className="tour-short">Tour</span>
            </button>
            <JsonExport
              compact
              className="quiet download"
              label="Download JSON"
              name={item.id}
              payload={() => exportData(item, comparison ? recordings : [run])}
            />
          </div>
        </div>
      </header>
      <main>
        <div className="summary-band">
          <EchoField />
          <div className="intro frame">
            <div className="finding">
              <div className="eyebrow context">
                <span>
                  {local
                    ? "Local packet"
                    : item.kind === "public"
                      ? "Public sources"
                      : "Synthetic test"}
                </span>
                <b> / </b>
                {item.scope === "exact" ? "Exact figure" : "Direction only"}
              </div>
              <h1 aria-live="polite">
                {comparison ? "Same claim." : plural(count, "source") + "."}{" "}
                <em>
                  {comparison
                    ? recordings.length === 4
                      ? "Four policies."
                      : recordings.length +
                        (recordings.length === 1 ? " policy." : " policies.")
                    : headline(run)}
                </em>
              </h1>
              <p className="claim">
                <span className="claim-label">Claim</span>
                {item.claim}
              </p>
              {isAudit &&
                baseline &&
                baseline.groups.length !== run.groups.length && (
                  <button
                    className="change"
                    disabled={busy}
                    onClick={() => showWorkspace("Compare")}
                  >
                    <span>
                      Conventional{" "}
                      <strong>
                        {plural(baseline.groups.length, "origin")}
                      </strong>
                    </span>
                    <Icon name="arrow" size={16} />
                    <span>
                      EchoProof{" "}
                      <strong>{plural(run.groups.length, "origin")}</strong>
                    </span>
                    <Icon name="right" size={14} />
                  </button>
                )}
            </div>
            {local ? (
              <div className="cases local">
                <strong>{item.title}</strong>
                <button
                  className="text-button"
                  onClick={() => change("Evidence", policy, archive.id)}
                >
                  Return to archive <Icon name="arrow" size={16} />
                </button>
              </div>
            ) : (
              <div className="cases">
                <div className="eyebrow">Investigation</div>
                <Picker
                  caption="Investigation"
                  title={item.title}
                  current={item.id}
                  disabled={busy || Boolean(live)}
                  onChange={(id) => change(view, run.policy, id)}
                >
                  {(["public", "synthetic"] as const).map((kind) => (
                    <optgroup
                      key={kind}
                      label={
                        kind === "public"
                          ? "Public sources · paraphrases"
                          : "Synthetic cases"
                      }
                    >
                      {cases.map(
                        (c) =>
                          c.kind === kind && (
                            <option key={c.id} value={c.id}>
                              {c.title}
                            </option>
                          ),
                      )}
                    </optgroup>
                  ))}
                </Picker>
                {!live && next && cases.some((c) => c.id === next[0]) && (
                  <button
                    disabled={busy}
                    className="text-button"
                    onClick={() => change(view, run.policy, next[0])}
                  >
                    {next[1]} <Icon name="arrow" size={15} />
                  </button>
                )}
              </div>
            )}
          </div>
        </div>
        <div className="frame workarea">
          <section
            className={local ? "paper custom" : "paper"}
            aria-labelledby="work-title"
          >
            <div className="toolbar row">
              <h2 className="row" id="work-title" tabIndex={-1}>
                <Icon name={views[view]} size={21} />
                {view === "Evidence"
                  ? "Evidence map"
                  : view === "Trace"
                    ? "Agent timeline"
                    : "Policy comparison"}
              </h2>
              {!comparison && !local && (
                <div className="row actions">
                  <span className="eyebrow">Policy</span>
                  <Picker
                    caption="Policy"
                    current={run.policy}
                    title={policies[run.policy]}
                    onChange={(p) => change(view, p as Policy)}
                    disabled={busy || Boolean(live)}
                  >
                    {recordings.map((r) => (
                      <option key={r.policy} value={r.policy}>
                        {policies[r.policy]}
                      </option>
                    ))}
                  </Picker>
                </div>
              )}
              {(study || capture || (!comparison && enabled && !local)) && (
                <div className="row work-tools">
                  {!comparison && (
                    <>
                      {enabled && !live && (
                        <ImportPacket
                          disabled={busy}
                          example={archive}
                          onResult={(result) => {
                            setLive(null);
                            setLocal(result);
                            setMessage("");
                            setView("Evidence");
                          }}
                        />
                      )}
                      {enabled && !live && (
                        <button
                          className="live-btn"
                          onClick={investigate}
                          disabled={busy || !!delay}
                        >
                          <Icon name="live" size={16} />
                          {busy ? "Running…" : "Run live"}
                        </button>
                      )}
                      {live && !local && (
                        <button
                          className="text-button"
                          onClick={() => change(view)}
                          disabled={busy}
                        >
                          Return to replay
                        </button>
                      )}
                    </>
                  )}
                  {study && (
                    <button
                      className="quiet withdraw-open"
                      type="button"
                      aria-haspopup="dialog"
                      disabled={busy}
                      onClick={() => setTesting(true)}
                    >
                      <Icon name="remove" size={16} /> Remove a source
                    </button>
                  )}
                  {capture && (
                    <button
                      type="button"
                      className="solid proof-open"
                      disabled={busy}
                      aria-haspopup="dialog"
                      onClick={() => setProof(capture)}
                    >
                      <Icon name="trace" size={17} /> Sentry evidence{" "}
                      <Icon name="right" size={14} />
                    </button>
                  )}
                </div>
              )}
            </div>
            {busy && (
              <div className="info" role="status">
                Running {policies[run.policy]} locally on this archive. Previous
                result shown until completion.
              </div>
            )}
            {live && (
              <p className="info">
                This result is outside the recorded comparison. Save the JSON
                before returning to the archive to change claims or policies.
              </p>
            )}
            <RetryNotice />
            {message && (
              <div role="alert" className="warning">
                {message}
              </div>
            )}
            {capture && view === "Trace" && (
              <p className="trace-context">
                This timeline uses the local v1 recording. Sentry evidence shows
                separate v2 and v6 runs of this case.
              </p>
            )}
            {comparison ? (
              <Comparison
                runs={recordings}
                select={(r) => showWorkspace("Evidence", r.policy)}
                switchExample={(id) => change("Compare", "echoproof", id)}
              />
            ) : (
              <Investigation
                key={
                  exampleVisit +
                  "-" +
                  (local ? "local-" : live ? "live-" : "") +
                  run.trace_id
                }
                custom={Boolean(local)}
                live={Boolean(live)}
                obscured={Boolean(proof) || testing || tour}
                busy={busy}
                item={item}
                run={run}
                onChange={(p) => showWorkspace(view, p)}
                view={view}
                onView={showWorkspace}
              />
            )}
          </section>
          <footer className="row space">
            {local ? (
              <span>
                {localLabel} / Local packet / Outside the benchmark / Built with
                Llama
              </span>
            ) : (
              <span>
                {live ? localLabel : "Recorded policy v1"} ·{" "}
                {item.kind === "public"
                  ? "Paraphrases of public sources"
                  : "Fictional test data"}{" "}
                · Built with Llama
              </span>
            )}
            <span>
              {comparison
                ? "Recorded policy decisions / v1"
                : run.mode === "local"
                  ? "Sentry SDK · Local capture only"
                  : "Sentry SDK · Hosted export enabled"}
            </span>
          </footer>
        </div>
      </main>
      {tour && (
        <QuickTour
          runs={data.runs}
          onClose={() => setTour(false)}
          onExplore={
            live
              ? undefined
              : (destination) => {
                  setTour(false);
                  if (destination === "proof") setProof("exact");
                  else {
                    // Enter at the completed finding even if this replay was paused.
                    setExampleVisit((n) => n + 1);
                    change("Evidence", "echoproof", "python-" + destination);
                    window.scrollTo(0, 0);
                  }
                }
          }
        />
      )}
      {proof && <Hosted initial={proof} onClose={() => setProof(undefined)} />}
      {testing && study && (
        <Withdrawal
          study={study}
          alternate={alternate}
          onClose={() => setTesting(false)}
        />
      )}
    </>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {cases.length ? <App /> : <p>No measured runs available.</p>}
  </StrictMode>,
);
