import type { CSSProperties } from "react";
import {
  origins,
  plural,
  role,
  roleNames,
  safeUrl,
  type Case,
  type Passage,
  type Run,
} from "./domain";
import { Icon, type IconName } from "./icons";

const publishers = new Map<string, IconName>([
  ["Python documentation", "book"],
  ["AWS Compute Blog", "cloud"],
  ["Real Python", "code"],
  ["Phoronix", "pulse"],
  ["TypeScript Blog", "code"],
]);

// In the stacked layout the inspector can be a whole screen below the map.
function showPanel(selector: string, block: ScrollLogicalPosition = "start") {
  if (!window.matchMedia("(max-width: 880px)").matches) return;
  requestAnimationFrame(() => {
    const panel = document.querySelector<HTMLElement>(selector);
    panel?.focus({ preventScroll: true });
    panel?.scrollIntoView({ block });
  });
}

function number(i: number) {
  return (i + 1).toString().padStart(2, "0");
}

interface MapProps {
  item: Case;
  run: Run;
  selected: Passage;
  onSelect: (p: Passage) => void;
  active: string[];
  replaying?: boolean;
}

export function EvidenceMap({
  item,
  run,
  selected,
  onSelect,
  active,
  replaying = false,
}: MapProps) {
  const { passages } = item;
  const nodes = origins(item, run);
  const pos = (i: number, n: number) => ((i + 0.5) * 100) / n;
  const selectedNode = nodes.find((node) => node.ids.includes(selected.id));
  function inspect(p: Passage) {
    onSelect(p);
    showPanel(".passage-panel");
  }
  return (
    <section
      className="graph dotted"
      aria-label="Passages grouped by the selected policy"
    >
      <div className="graph-label eyebrow">
        <span>Passages · {number(passages.length - 1)}</span>
        <span>{replaying ? "Final map" : "Agent finding"}</span>
      </div>
      <div
        className="diagram"
        style={
          { "--rows": Math.max(nodes.length, passages.length) } as CSSProperties
        }
      >
        <div className="col left">
          {passages.map((passage) => {
            const kind = role(passage, run);
            const icon =
              item.kind === "public"
                ? publishers.get(passage.publisher)
                : undefined;
            return (
              <div key={passage.id} className="node">
                <button
                  className={
                    "source " +
                    kind +
                    (active.includes(passage.id) ? " pending" : "")
                  }
                  onClick={() => inspect(passage)}
                  aria-controls="passage-panel"
                  aria-pressed={selected.id === passage.id}
                >
                  <span
                    className={"flag " + (icon ?? "file")}
                    aria-hidden="true"
                  >
                    <Icon name={icon ?? "paper"} size={20} />
                  </span>
                  <span className="source-name">
                    <strong>{passage.publisher}</strong>
                    <small>
                      <span className="passage-id">{passage.id}</span>
                      {roleNames[kind]}
                    </small>
                  </span>
                  <Icon name="right" size={16} />
                </button>
              </div>
            );
          })}
        </div>
        <div aria-hidden="true" className="wiring">
          <svg viewBox="0 0 100 100" preserveAspectRatio="none">
            {passages.map((p, i) => {
              const n = nodes.findIndex((node) => node.ids.includes(p.id));
              if (n < 0) return null;
              const y = pos(i, passages.length),
                to = pos(n, nodes.length);
              const d = "M0," + y + " C46," + y + " 54," + to + " 100," + to;
              return (
                <path
                  key={p.id}
                  className={
                    nodes[n].kind +
                    " " +
                    (active.includes(p.id)
                      ? "tracking"
                      : p.id === selected.id
                        ? "emphasis"
                        : "")
                  }
                  d={d}
                  vectorEffect="non-scaling-stroke"
                />
              );
            })}
          </svg>
          {passages.map((p, i) => (
            <i
              key={p.id}
              className={
                "dot " + role(p, run) + (p.id === selected.id ? " chosen" : "")
              }
              style={{ top: pos(i, passages.length) + "%" }}
            />
          ))}
          {nodes.map((node, i) => (
            <i
              key={node.id}
              className={
                "dot end " +
                node.kind +
                (selectedNode === node ? " chosen" : "")
              }
              style={{ top: pos(i, nodes.length) + "%" }}
            />
          ))}
        </div>
        <div className="col right">
          {nodes.map((node, i) => {
            const p = passages.find((item) => item.id === node.id);
            if (!p) return null;
            const isOrigin = node.kind === "origin";
            return (
              <div className="node" key={node.id}>
                <button
                  className={
                    "target " +
                    node.kind +
                    (selectedNode === node ? " selected" : "") +
                    (nodes.length === 1 ? " solo" : "")
                  }
                  onClick={() => inspect(p)}
                  aria-controls="passage-panel"
                  aria-label={"Inspect " + node.label + " · " + p.publisher}
                >
                  {(nodes.length === 1 || isOrigin) && (
                    <svg
                      className="rings"
                      viewBox="0 0 170 170"
                      aria-hidden="true"
                    >
                      {[16, 29, 42, 55, 68, 81].map((r) => (
                        <circle key={r} r={r} cx="85" cy="85" />
                      ))}
                    </svg>
                  )}
                  <span className="eyebrow">
                    <Icon
                      name={
                        isOrigin
                          ? "graph"
                          : node.kind === "irrelevant"
                            ? "remove"
                            : "decision"
                      }
                      size={14}
                    />
                    {isOrigin ? "Origin " + number(i) : "Other evidence"}
                  </span>
                  <strong>{isOrigin ? p.publisher : node.label}</strong>
                  <small>{plural(node.ids.length, "passage")}</small>
                </button>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}

export function Inspector({
  item,
  run,
  selected,
  onSelect,
  baseline,
  custom = false,
  replaying = false,
}: Omit<MapProps, "active"> & { baseline?: Run; custom?: boolean }) {
  const before = baseline && role(selected, baseline);
  const proposal = run.proposals[selected.id];
  const target = item.passages.find((p) => p.id === proposal);
  const proposed =
    proposal === selected.id
      ? "this passage as the origin"
      : target
        ? target.publisher + " (" + target.id + ")"
        : proposal;

  const { passages } = item;
  const kind = role(selected, run);
  const n = passages.indexOf(selected);
  const urls = selected.links
    .map((id) => passages.find((p) => p.id === id))
    .filter((p) => p !== undefined);
  const note = run.notes[selected.id];
  const explanation =
    baseline &&
    run.policy === "echoproof" &&
    selected.id === "p4" &&
    item.id === "python-exact" &&
    kind === "irrelevant"
      ? "Phoronix measured a speedup, but this passage gives no 25% average."
      : baseline &&
          run.policy === "echoproof" &&
          selected.id === "p4" &&
          item.id === "python-broad" &&
          kind === "origin"
        ? "Here any measured speedup counts. Phoronix ran its own benchmarks."
        : note;
  function move(delta: number) {
    onSelect(passages[(n + passages.length + delta) % passages.length]);
  }
  const url =
    !custom && safeUrl(selected.url) && item.kind === "public"
      ? selected.url
      : null;
  return (
    <aside
      id="passage-panel"
      className="inspector passage-panel"
      tabIndex={-1}
      aria-label="Passage details"
      aria-live="polite"
    >
      <div className="passage-controls row space">
        <button
          className="text-button back-map"
          onClick={() => showPanel('.source[aria-pressed="true"]', "center")}
        >
          <Icon name="up" size={14} /> Back to map
        </button>
        <span className="eyebrow">
          {custom ? selected.id + " · " : "Passage "}
          {number(n)} / {number(passages.length - 1)}
        </span>
        {passages.length > 1 && (
          <div className="pager row">
            <button
              onClick={() => move(-1)}
              aria-label="Previous passage"
              title="Previous passage"
            >
              <Icon name="left" size={16} />
            </button>
            <button
              onClick={() => move(1)}
              aria-label="Next passage"
              title="Next passage"
            >
              <Icon name="right" size={16} />
            </button>
          </div>
        )}
      </div>
      <div className="passage-title row space">
        <h3>{selected.publisher}</h3>
        <span className={"tag " + kind}>{roleNames[kind]}</span>
      </div>
      <p className="passage">{selected.text}</p>
      <div className="reference">
        {url ? (
          <a href={url} target="_blank" rel="noreferrer">
            Read original <Icon name="ext" size={14} />
          </a>
        ) : (
          <span>{custom ? "Imported passage" : "Fictional source"}</span>
        )}
        <span>
          {custom
            ? "Links disabled"
            : item.kind === "public"
              ? "Paraphrased"
              : "Test passage"}
        </span>
      </div>
      {replaying && (
        <p className="note">
          The map shows the final groups. Highlights track the recorded steps.
          Finish playback to inspect the reasoning.
        </p>
      )}
      {!replaying && note && (
        <div className="note">
          <div className="eyebrow">Policy reasoning</div>
          <p>{explanation}</p>
          {run.policy === "echoproof" && proposed && (
            <div className="proposal">
              Model proposed <strong>{proposed}</strong>.
            </div>
          )}
        </div>
      )}
      {!replaying &&
        run.policy === "echoproof" &&
        before &&
        before !== kind && (
          <div className="before-after">
            <div>
              <span>Conventional replay</span>
              <strong>{roleNames[before]}</strong>
            </div>
            <div>
              <span>EchoProof</span>
              <strong>{roleNames[kind]}</strong>
            </div>
          </div>
        )}
      {urls.length > 0 && (
        <div className="source-links">
          <div className="eyebrow">Reference in passage</div>
          {urls.map((p) => (
            <button
              key={p.id}
              className="text-button"
              onClick={() => {
                onSelect(p);
                document
                  .getElementById("passage-panel")
                  ?.focus({ preventScroll: true });
                showPanel(".passage-panel");
              }}
            >
              <Icon name="link" size={15} />
              {p.publisher}
              <Icon name="arrow" size={15} />
            </button>
          ))}
        </div>
      )}
      {urls.length < selected.links.length && (
        <p className="note">
          This packet omits{" "}
          {selected.links
            .filter((id) => !passages.some((p) => p.id === id))
            .join(", ")}
        </p>
      )}
    </aside>
  );
}
