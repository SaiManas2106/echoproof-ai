import { useEffect, useRef, useState } from "react";
import { download } from "./domain";
import { Icon } from "./icons";

// Use the same serialized snapshot for both the file and the manual fallback.
export function JsonExport({
  name,
  payload,
  label,
  compact = false,
  className = "quiet",
}: {
  name: string;
  payload: () => unknown;
  label: string;
  compact?: boolean;
  className?: string;
}) {
  const [manual, setManual] = useState("");
  const panel = useRef<HTMLDialogElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    if (!manual) return;
    panel.current?.showModal();
    field.current?.focus();
    field.current?.select();
  }, [manual]);
  function save() {
    const text = JSON.stringify(payload(), null, 2);
    try {
      download(name + ".json", new Blob([text], { type: "application/json" }));
    } catch {
      setManual(text);
    }
  }
  return (
    <>
      <button
        type="button"
        className={className}
        aria-label={label}
        title={label}
        onClick={save}
      >
        <Icon name="download" size={compact ? 18 : 16} />
        <span>{compact ? "JSON" : label}</span>
      </button>
      {manual && (
        <dialog
          className="export-fallback"
          aria-label="Copy JSON"
          ref={panel}
          onClose={() => setManual("")}
        >
          <h2>Copy JSON</h2>
          <p>
            The download couldn’t start. Copy the selected text and save it as a
            JSON file.
          </p>
          <textarea
            aria-label="JSON export"
            readOnly
            value={manual}
            ref={field}
            spellCheck={false}
          />
          <div className="row end-actions">
            <button className="quiet" onClick={() => field.current?.select()}>
              Select all
            </button>
            <button className="solid" onClick={() => panel.current?.close()}>
              Done
            </button>
          </div>
        </dialog>
      )}
    </>
  );
}
