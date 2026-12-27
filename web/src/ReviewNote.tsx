import { useEffect, useRef, useState } from "react";
import { download } from "./domain";
import { Icon } from "./icons";
import { applicability, review, reviewText, type ReviewInput } from "./review";

// The note already includes each reason in its passage ledger. On the map,
// provide the same reasons in one keyboard-accessible disclosure.
export function SettingCheck({
  setting,
  showReasons = false,
}: {
  setting: ReturnType<typeof applicability>;
  showReasons?: boolean;
}) {
  if (!setting) return null;
  return (
    <section className="setting-check" aria-label="Does this apply?">
      <div className="setting-summary">
        <h3>Does this apply?</h3>
        {setting.checks.map((check) => (
          <span key={check.state} className={check.state}>
            {check.summary}
          </span>
        ))}
      </div>
      <p>{setting.action}</p>
      {showReasons && (
        <details>
          <summary>
            Why these settings? <Icon name="down" size={15} />
          </summary>
          {setting.checks.map(({ state, label, passages }) => (
            <div key={state}>
              {passages.map(({ id, publisher, reason }) => (
                <div className="setting-reason" key={id}>
                  <strong>
                    {id} · {publisher}
                  </strong>
                  <p>
                    <b>{label}.</b> {reason}
                  </p>
                </div>
              ))}
            </div>
          ))}
        </details>
      )}
    </section>
  );
}

export function ReviewNote(input: ReviewInput) {
  const panel = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (open) panel.current?.showModal();
  }, [open]);
  return (
    <>
      <button
        className="text-button"
        aria-haspopup="dialog"
        onClick={() => setOpen(true)}
      >
        <Icon name="paper" size={15} /> Review note
      </button>
      {open && (
        <dialog
          ref={panel}
          className="review-dialog"
          aria-labelledby="review-heading"
          onClose={() => setOpen(false)}
        >
          <div className="review-bar">
            <h2 id="review-heading">Review note</h2>
            <button
              className="quiet"
              aria-label="Close review note"
              onClick={() => panel.current?.close()}
            >
              <Icon name="close" />
            </button>
          </div>
          <ReviewBody {...input} />
          <ReviewActions {...input} />
        </dialog>
      )}
    </>
  );
}

// Mount the actions with the dialog. A late clipboard response cannot change a
// newly opened note, even when both refer to the same trace.
function ReviewActions(input: ReviewInput) {
  const [state, setState] = useState<"idle" | "copying" | "copied" | "manual">(
    "idle",
  );
  const field = useRef<HTMLTextAreaElement>(null);
  const text = reviewText(review(input));
  useEffect(() => {
    if (state === "manual") {
      field.current?.focus();
      field.current?.select();
    }
    if (state === "copied") {
      const timer = window.setTimeout(() => setState("idle"), 2500);
      return () => window.clearTimeout(timer);
    }
  }, [state]);
  function save() {
    try {
      const file = new Blob([text], { type: "text/plain;charset=utf-8" });
      download(
        "review-" + input.item.id + "-" + input.run.policy + ".txt",
        file,
      );
    } catch {
      setState("manual");
    }
  }
  async function copy() {
    if (state === "manual") {
      field.current?.focus();
      field.current?.select();
      return;
    }
    if (state === "copying") return;
    setState("copying");
    try {
      await navigator.clipboard.writeText(text);
      setState("copied");
    } catch {
      setState("manual");
    }
  }
  return (
    <div className="review-actions">
      {state === "manual" && (
        <div className="review-manual">
          <label htmlFor="review-plain">
            Use your device’s Copy command on the selected text.
          </label>
          <textarea
            id="review-plain"
            ref={field}
            value={text}
            readOnly
            spellCheck={false}
          />
        </div>
      )}
      <button className="quiet" onClick={copy} aria-live="polite">
        <Icon name={state === "copied" ? "check" : "copy"} size={16} />
        {state === "copied"
          ? "Copied"
          : state === "copying"
            ? "Copying…"
            : state === "manual"
              ? "Select all"
              : "Copy note"}
      </button>
      <button
        className="solid"
        onClick={save}
        aria-label="Download review note as plain text"
      >
        <Icon name="download" size={16} /> Download TXT
      </button>
    </div>
  );
}

export function ReviewBody(input: ReviewInput) {
  const {
    mode,
    claim,
    findings,
    warnings,
    setting,
    entries,
    draft,
    caveat,
    trace,
  } = review(input);
  return (
    <div
      className="review-body"
      role="region"
      aria-label="Review findings"
      tabIndex={0}
    >
      <div className="eyebrow">{mode}</div>
      <h3>Claim under review</h3>
      <p className="review-claim">{claim}</p>
      <strong className="review-result">{findings}</strong>
      {warnings.map((warning) => (
        <p className="review-flag" key={warning}>
          {warning}
        </p>
      ))}
      <SettingCheck setting={setting} />
      {draft && (
        <section className="review-draft">
          <div className="eyebrow">
            Editorial example for this recorded run only
          </div>
          <h3>Suggested migration wording</h3>
          <p>{draft.sentence}</p>
          <div className="review-avoid">
            <h3>Unsupported wording to avoid</h3>
            <p>“{draft.avoid}”</p>
            <p>{draft.why}</p>
          </div>
        </section>
      )}
      <h3>Passage ledger</h3>
      {entries.map((e) => (
        <details key={e.id}>
          <summary>
            <span>{e.title}</span>
            <span>{e.label}</span>
            <Icon name="down" size={16} />
          </summary>
          {e.note && <p>{e.note}</p>}
          {e.excerpt && (
            <p>
              <strong>Passage for manual review</strong> {e.excerpt}
            </p>
          )}
          <p>{e.url}</p>
        </details>
      ))}
      <p className="review-limit">{caveat}</p>
      <div className="review-id">Trace ID · {trace}</div>
    </div>
  );
}
