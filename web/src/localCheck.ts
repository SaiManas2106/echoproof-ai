import { useEffect, useRef, useState } from "react";
import type { Case } from "./domain";

export type Findings = { support: string[]; opposing: string[] };
export type LocalCheck = {
  case_id: string;
  trace_id: string;
  latency_ms: number;
  input_tokens: number | null;
  output_tokens: number | null;
  assisted: Findings;
};

export function record(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
export function text(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0;
}
export function milliseconds(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) && value >= 0;
}
function tokenCount(value: unknown) {
  return (
    value === null ||
    (typeof value === "number" && Number.isSafeInteger(value) && value >= 0)
  );
}

// Check every source against this packet before displaying a partial result.
// Passage IDs can recur across investigations.
export function validCheck<K extends "baseline" | "rules">(
  data: unknown,
  item: Case,
  before: K,
): data is LocalCheck &
  Record<K, Findings> &
  Record<string, unknown> & {
    checks: (Record<string, unknown> & { id: string; reason: string })[];
  } {
  const ids = new Set(item.passages.map((p) => p.id));
  function findings(value: unknown) {
    if (
      !record(value) ||
      !Array.isArray(value.support) ||
      !Array.isArray(value.opposing)
    )
      return false;
    const listed = [...value.support, ...value.opposing];
    return (
      new Set(listed).size === listed.length &&
      listed.every((id) => ids.has(id))
    );
  }
  if (
    !record(data) ||
    data.case_id !== item.id ||
    !text(data.trace_id) ||
    !milliseconds(data.latency_ms) ||
    !tokenCount(data.input_tokens) ||
    !tokenCount(data.output_tokens) ||
    !findings(data[before]) ||
    !findings(data.assisted) ||
    !Array.isArray(data.checks)
  )
    return false;
  for (const check of data.checks) {
    if (
      !record(check) ||
      !text(check.id) ||
      !text(check.reason) ||
      !ids.delete(check.id)
    )
      return false;
  }
  return ids.size === 0;
}

// Only a button press starts a request. Hiding the panel (including during
// playback) cancels the wait, so a late response cannot update the investigation.
export function useLocalCheck<T>(
  item: Case,
  endpoint: "/api/review" | "/api/compare",
  validate: (data: unknown, item: Case) => data is T,
  onResult: (result: T) => void,
) {
  const pending = useRef<AbortController | null>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => () => pending.current?.abort(), [item]);

  function cancel() {
    pending.current?.abort();
    pending.current = null;
    setBusy(false);
    trigger.current?.focus();
  }
  async function check() {
    if (pending.current) return;
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setError("");
    try {
      const response = await fetch(endpoint, {
        method: "POST",
        mode: "same-origin",
        redirect: "error",
        credentials: "omit",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ packet: item }),
        signal: controller.signal,
      });
      if (controller.signal.aborted) return;
      if (response.status === 409) {
        setError(
          "The local agent is busy. Wait for the current run to finish, then try again.",
        );
        return;
      }
      if (!response.ok) throw Error();
      const result: unknown = await response.json();
      if (controller.signal.aborted) return;
      if (!validate(result, item)) {
        setError(
          "The check did not match this packet and its passages. No suggestions were applied.",
        );
        return;
      }
      onResult(result);
    } catch {
      if (!controller.signal.aborted)
        setError(
          (endpoint === "/api/review"
            ? "Wording check"
            : "Measurement comparison") +
            " unavailable. Check the local API and Ollama, then try again.",
        );
    } finally {
      if (pending.current === controller) {
        pending.current = null;
        setBusy(false);
      }
    }
  }
  return { busy, error, trigger, check, cancel };
}
