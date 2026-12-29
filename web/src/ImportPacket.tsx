import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { plural, type Case, type Run } from "./domain";
import { Icon } from "./icons";
import { RetryNotice, useRetryDelay } from "./RetryNotice";
import "./packet.css";

const fileLimit = 64 * 1024;
const encoder = new TextEncoder();
const budget = 2300;

// The API is authoritative. Only the packet is sent, even for an exported replay.
function parse(text: string) {
  if (text.length > fileLimit)
    throw new Error(
      "Paste up to 65,536 characters or choose a JSON file up to 64 KiB.",
    );
  let parsed;
  try {
    parsed = JSON.parse(text);
  } catch {
    throw new Error("Paste valid JSON or choose a JSON file.");
  }
  const item =
    Array.isArray(parsed?.cases) && parsed.cases.length === 1
      ? parsed.cases[0]
      : parsed;
  if (
    !item ||
    typeof item.claim !== "string" ||
    !Array.isArray(item.passages) ||
    item.passages.length === 0 ||
    item.passages.length > 8 ||
    !item.passages.every(
      (p: unknown) =>
        typeof p === "object" &&
        p !== null &&
        "publisher" in p &&
        typeof p.publisher === "string" &&
        "text" in p &&
        typeof p.text === "string",
    )
  ) {
    throw new Error(
      "Include a claim and one to eight passages. Use the example to check the packet format.",
    );
  }
  const packet: Case = item;
  const size = encoder.encode(
    packet.claim.trim() +
      packet.passages.map((p) => p.publisher.trim() + p.text.trim()).join(""),
  ).length;
  return { packet, size };
}

function validate({ packet, size }: ReturnType<typeof parse>) {
  if (size > budget)
    throw new Error(
      "Shorten the claim, publisher names or passage text by " +
        plural(size - budget, "UTF-8 byte") +
        " to fit the 2,300-byte limit.",
    );
  if (!packet.claim.trim() || Array.from(packet.claim).length > 240)
    throw new Error("Use a claim between 1 and 240 characters.");
  if (
    typeof packet.id !== "string" ||
    !/^[a-z0-9][a-z0-9-]{0,47}$/.test(packet.id)
  )
    throw new Error(
      "Use a case ID of 1–48 lowercase letters, numbers or hyphens, starting with a letter or number.",
    );
  if (
    typeof packet.title !== "string" ||
    !packet.title.trim() ||
    Array.from(packet.title).length > 120
  )
    throw new Error("Use a title between 1 and 120 characters.");
  if (!["public", "synthetic"].includes(packet.kind))
    throw new Error("Set kind to public or synthetic.");
  if (!["exact", "direction"].includes(packet.scope))
    throw new Error(
      "Set scope to exact for a figure or direction for a trend.",
    );
  const validID = (value: unknown) =>
    typeof value === "string" && /^p[1-9][0-9]?$/.test(value);
  const ids = new Set<string>();
  for (const [index, p] of packet.passages.entries()) {
    const passage = "Passage " + (index + 1);
    if (!validID(p.id) || ids.has(p.id))
      throw new Error(passage + " needs a unique ID from p1 to p99.");
    ids.add(p.id);
    if (!p.text.trim() || Array.from(p.text).length > 420)
      throw new Error(passage + " needs text between 1 and 420 characters.");
    if (!p.publisher.trim() || Array.from(p.publisher).length > 90)
      throw new Error(
        passage + " needs a publisher name between 1 and 90 characters.",
      );
    if (
      typeof p.url !== "string" ||
      Array.from(p.url).length > 400 ||
      !/^https:\/\/\S+$/i.test(p.url.trim())
    )
      throw new Error(passage + " needs an HTTPS source URL.");
    if (
      !Array.isArray(p.links) ||
      p.links.length > 8 ||
      !p.links.every(validID) ||
      new Set(p.links).size !== p.links.length
    )
      throw new Error(
        passage +
          " needs a links array with up to 8 distinct passage IDs. Use [] for no links.",
      );
  }
  return packet;
}

export type LocalResult = { packet: Case; run: Run };
export function ImportPacket({
  example,
  disabled,
  onResult,
}: {
  example: Case;
  disabled: boolean;
  onResult: (result: LocalResult) => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const file = useRef<HTMLInputElement>(null);
  const editor = useRef<HTMLTextAreaElement>(null);
  const pending = useRef<AbortController | null>(null);
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [reading, setReading] = useState(false);
  const delay = useRetryDelay();
  const preview = useMemo(() => {
    if (!text.trim()) return null;
    try {
      return parse(text);
    } catch (e) {
      return e as Error;
    }
  }, [text]);
  useEffect(() => () => pending.current?.abort(), []);

  function reset() {
    pending.current?.abort();
    pending.current = null;
    setReading(false);
    setBusy(false);
    setText("");
    setError("");
  }
  function close() {
    reset();
    ref.current?.close();
  }
  function edit(source: string) {
    if (busy) return;
    pending.current?.abort();
    pending.current = null;
    setReading(false);
    setText(source);
    setError("");
  }
  async function load(f: File) {
    if (busy) return;
    edit("");
    if (f.size > fileLimit) {
      setError("Choose a JSON file up to 64 KiB.");
      return;
    }
    const controller = new AbortController();
    pending.current = controller;
    setReading(true);
    try {
      const source = await f.text();
      if (controller.signal.aborted || !ref.current?.open) return;
      if (!source.trim())
        setError("That file is empty. Choose a file containing one packet.");
      else setText(source);
    } catch {
      if (!controller.signal.aborted)
        setError("Could not read the file. Try pasting the JSON instead.");
    } finally {
      if (pending.current === controller) {
        setReading(false);
        pending.current = null;
      }
    }
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (
      pending.current ||
      !preview ||
      !ref.current?.open ||
      EchoRetry.getSnapshot()
    )
      return;
    let packet;
    try {
      if (preview instanceof Error) throw preview;
      packet = validate(preview);
    } catch (e) {
      setError((e as Error).message);
      editor.current?.focus();
      return;
    }
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/investigate", {
        method: "POST",
        mode: "same-origin",
        redirect: "error",
        credentials: "omit",
        signal: controller.signal,
        headers: {
          "Content-Type": "application/json",
          "X-EchoProof-Withdrawal": "1",
        },
        body: JSON.stringify({ packet, policy: "echoproof" }),
      });
      if (controller.signal.aborted || !ref.current?.open) return;
      if (
        response.status === 422 ||
        response.status === 413 ||
        response.status === 400
      ) {
        setError(
          "Packet rejected. Check field names, lengths, unique passage IDs, HTTPS URLs and reference lists against the example.",
        );
        return;
      }
      if (EchoRetry.handle(response)) return;
      if (!response.ok) throw Error();
      const run: Run = await response.json();
      if (controller.signal.aborted || !ref.current?.open) return;
      if (
        run.case_id !== packet.id ||
        run.mode !== "local" ||
        run.policy !== "echoproof" ||
        !Array.isArray(run.groups) ||
        !Array.isArray(run.steps) ||
        !run.trace_id
      )
        throw Error();
      close();
      onResult({ packet, run });
    } catch {
      if (!controller.signal.aborted)
        setError(
          "Local investigation failed. Check Ollama and the API, then retry.",
        );
    } finally {
      if (pending.current === controller) {
        pending.current = null;
        setBusy(false);
      }
    }
  }
  return (
    <>
      <button
        className="quiet"
        disabled={disabled}
        aria-haspopup="dialog"
        onClick={() => {
          ref.current?.showModal();
          editor.current?.focus({ preventScroll: true });
          ref.current?.scrollTo(0, 0);
        }}
      >
        <Icon name="paper" size={16} /> Import packet
      </button>
      <dialog
        ref={ref}
        className="packet-dialog"
        aria-labelledby="packet-title"
        aria-describedby="packet-description"
        onCancel={reset}
        onClose={() => {
          if (!ref.current?.open) reset();
        }}
      >
        <form onSubmit={submit}>
          <div className="row space">
            <div className="eyebrow">Local inference</div>
            <button
              type="button"
              className="quiet"
              aria-label="Close dialog"
              onClick={close}
            >
              <Icon name="close" />
            </button>
          </div>
          <h2 id="packet-title">Investigate your own evidence</h2>
          <p id="packet-description">
            Use public or fictional text only. EchoProof reads passages locally,
            leaves URLs inactive and keeps your run separate from the benchmark.
          </p>
          <div className="row space">
            <label htmlFor="packet-json">Evidence JSON</label>
            <button
              type="button"
              disabled={busy}
              className="text-button"
              onClick={() => {
                edit(
                  JSON.stringify({ ...example, id: "local-claim" }, null, 2),
                );
                editor.current?.focus();
              }}
            >
              Use example
            </button>
            <input
              type="file"
              accept=".json,application/json"
              hidden
              ref={file}
              onChange={(event) => {
                const f = event.target.files?.[0];
                event.target.value = "";
                if (f) void load(f);
              }}
            />
            <button
              type="button"
              disabled={busy}
              className="text-button"
              onClick={() => file.current?.click()}
            >
              Choose file
            </button>
          </div>
          <textarea
            id="packet-json"
            ref={editor}
            aria-describedby={
              error ? "packet-error packet-limits" : "packet-limits"
            }
            aria-keyshortcuts="Control+Enter Meta+Enter"
            spellCheck={false}
            autoCorrect="off"
            autoCapitalize="off"
            autoComplete="off"
            value={text}
            readOnly={busy}
            onChange={(event) => edit(event.target.value)}
            onKeyDown={(event) => {
              if (
                event.key === "Enter" &&
                (event.ctrlKey || event.metaKey) &&
                !event.nativeEvent.isComposing
              ) {
                event.preventDefault();
                event.currentTarget.form?.requestSubmit();
              }
            }}
            placeholder="Paste one case or an exported investigation."
          />
          <div id="packet-limits">
            {preview && !(preview instanceof Error) && (
              <div className="packet-budget" data-over={preview.size > budget}>
                <span>{plural(preview.packet.passages.length, "passage")}</span>
                <span>
                  {preview.size.toLocaleString("en-US")} / 2,300 UTF-8 bytes
                </span>
              </div>
            )}
            <small>
              Use 1–8 passages of up to 420 characters each. The claim,
              publisher names and text share a 2,300-byte UTF-8 limit.
            </small>
          </div>
          <RetryNotice />
          {error && (
            <p role="alert" id="packet-error" className="warning">
              {error}
            </p>
          )}
          {reading && <p role="status">Reading file…</p>}
          {busy && (
            <p role="status">
              Running EchoProof locally. Closing stops waiting. Ollama may
              continue processing.
            </p>
          )}
          <div className="row end-actions">
            <small>Ctrl / ⌘ + Enter</small>
            <button type="button" className="quiet" onClick={close}>
              Cancel
            </button>
            <button
              className="solid"
              disabled={busy || reading || !preview || !!delay}
              type="submit"
            >
              {busy ? "Running…" : "Investigate locally"}
              <Icon name="arrow" size={15} />
            </button>
          </div>
        </form>
      </dialog>
    </>
  );
}
