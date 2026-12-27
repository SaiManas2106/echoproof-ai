export const policies = {
  conventional: "Conventional",
  prompted: "Stricter prompt",
  links: "Links only",
  echoproof: "EchoProof",
} as const;
export type Policy = keyof typeof policies;
export type Passage = {
  id: string;
  publisher: string;
  url: string;
  text: string;
  links: string[];
};
export type Case = {
  id: string;
  title: string;
  claim: string;
  kind: "public" | "synthetic";
  scope: "exact" | "direction";
  passages: Passage[];
};
export type Step = {
  name: string;
  kind: "model" | "tool" | "decision";
  start_ms: number;
  duration_ms: number;
  detail: string;
  ids: string[];
  input_tokens?: number | null;
  output_tokens?: number | null;
};
export type Run = {
  case_id: string;
  proposals: Record<string, string>;
  error: string | null;
  trial: number;
  order: string[];
  policy: Policy;
  verdict: "corroborated" | "single" | "unresolved" | "disputed";
  groups: string[][];
  unresolved: string[];
  opposing: string[];
  irrelevant: string[];
  notes: Record<string, string>;
  trace_id: string;
  latency_ms: number;
  input_tokens: number | null;
  output_tokens: number | null;
  steps: Step[];
  mode: "local" | "hosted";
  model: string | null;
};
export type Dataset = { cases: Case[]; runs: Run[] };
export type View = "Evidence" | "Trace" | "Compare";
export const verdicts = {
  single: "Single origin",
  corroborated: "Corroborated",
  disputed: "Disputed",
  unresolved: "Unresolved",
};
export type Answer = Pick<
  Run,
  "groups" | "unresolved" | "opposing" | "irrelevant"
>;

// Match evaluation.partition: a citation's target matters, as does each
// non-supporting disposition. Group order and citation order do not.
function assignments(answer: Answer) {
  const labels = new Map<string, string>();
  for (const group of answer.groups) {
    for (const id of group) labels.set(id, group[0]);
  }
  for (const label of ["opposing", "irrelevant", "unresolved"] as const) {
    for (const id of answer[label]) labels.set(id, label);
  }
  return labels;
}

export function expectedVerdict(key: Answer): Run["verdict"] {
  if (key.opposing.length) return "disputed";
  if (key.groups.length > 1) return "corroborated";
  return key.groups.length ? "single" : "unresolved";
}

export function checkRecording(run: Run, key: Answer) {
  const actual = assignments(run);
  const expected = assignments(key);
  const differences = Array.from(
    new Set([...expected.keys(), ...actual.keys()]),
  )
    .filter((id) => actual.get(id) !== expected.get(id))
    .sort();
  const label = run.error
    ? "Incomplete run"
    : run.verdict !== expectedVerdict(key)
      ? "Verdict differs"
      : differences.length
        ? "Verdict only"
        : "Matches key";
  return { label, differences };
}

export const roleNames = {
  origin: "Origin",
  cited: "Attributed",
  opposing: "Opposes",
  irrelevant: "Out of scope",
  unresolved: "Unresolved",
};
export type Role = keyof typeof roleNames;
export function role(p: Passage, r: Run): Role {
  if (r.opposing.includes(p.id)) return "opposing";
  if (r.irrelevant.includes(p.id)) return "irrelevant";
  const group = r.groups.find((g) => g.includes(p.id));
  return group ? (group[0] === p.id ? "origin" : "cited") : "unresolved";
}
export function sources(c: Case) {
  return new Set(
    c.passages.map((p) => {
      try {
        const url = new URL(p.url);
        // Mirror the audit's page identity without folding path case or dropping queries.
        const suffix = p.url.split("#")[0].replace(/^https:\/\/[^/?#]+/i, "");
        return url.host + (suffix.startsWith("/") ? suffix : "/" + suffix);
      } catch {
        return p.url.split("#")[0];
      }
    }),
  ).size;
}
export function origins(c: Case, r: Run) {
  return r.groups
    .map((ids, i) => ({
      id: ids[0],
      ids,
      label: "Origin " + (i + 1),
      kind: "origin" as Role,
    }))
    .concat(
      (["opposing", "unresolved", "irrelevant"] as const).flatMap((kind) => {
        const ids = c.passages
          .filter((p) => role(p, r) === kind)
          .map((p) => p.id);
        return ids.length
          ? [{ id: ids[0], ids, label: roleNames[kind], kind }]
          : [];
      }),
    );
}
export function num(n: number) {
  return n.toLocaleString("en-US");
}
export function plural(n: number, noun: string) {
  return num(n) + " " + noun + (n === 1 ? "" : "s");
}
export function seconds(t: number) {
  return (t / 1000).toFixed(2) + "s";
}
export function tokens(r: Run | Step) {
  return r.input_tokens == null || r.output_tokens == null
    ? "Unknown"
    : num(r.input_tokens + r.output_tokens);
}
export function duration(t: number) {
  return t < 1 ? "<1ms" : t >= 1000 ? seconds(t) : Math.round(t) + "ms";
}
export function activeSteps(r: Run, ms: number) {
  // Resolve can wrap tool calls. Put the most recently started step last
  // regardless of the order in which the ledger received completed steps.
  return r.steps
    .filter((s) => s.start_ms <= ms && ms < s.start_ms + s.duration_ms)
    .sort((a, b) => a.start_ms - b.start_ms || b.duration_ms - a.duration_ms);
}
export function nextStep(r: Run, ms: number) {
  return r.steps
    .filter((s) => s.start_ms > ms)
    .sort((a, b) => a.start_ms - b.start_ms)[0];
}
export function bestRun(runs: Run[], policy: Policy) {
  return (
    runs.find((r) => r.policy === policy) ??
    runs.find((r) => r.policy === "echoproof") ??
    runs[0]
  );
}
export function headline(r: Run) {
  if (r.verdict === "disputed") return "Conflicting results.";
  if (r.verdict === "unresolved") return "Still unresolved.";
  if (r.groups.length === 1) return "One origin.";
  return plural(r.groups.length, "origin") + ".";
}
export function exportData(c: Case, runs: Run[]): Dataset {
  // The optional sensitivity study has its own export. Keep the recorded run schema unchanged.
  return {
    cases: [c],
    runs: runs.map((r) => {
      const { withdrawal, ...run } = r as Run & { withdrawal?: unknown };
      return run;
    }),
  };
}
export function download(filename: string, file: Blob) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(file);
  a.download = "echoproof-" + filename;
  try {
    a.click();
  } finally {
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
}
export function safeUrl(url: string): boolean {
  try {
    return new URL(url).protocol === "https:";
  } catch {
    return false;
  }
}
