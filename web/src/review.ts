import {
  plural,
  policies,
  role,
  roleNames,
  verdicts,
  type Case,
  type Run,
} from "./domain";

export type ReviewInput = {
  item: Case;
  run: Run;
  source: "replay" | "live" | "import";
};

// Only the audit can mark a setting. A matching setting alone says nothing
// about the direction, size or independence of the measured result.
const settings = [
  { state: "mismatch", label: "Different setting" },
  { state: "unverified", label: "Setting unclear" },
  { state: "confirmed", label: "Setting matches" },
] as const;

export function applicability({ item, run, source }: ReviewInput) {
  if (source === "replay" || run.error || item.id !== run.case_id) return;
  const checks = settings.flatMap(({ state, label }) => {
    const prefix = "Setting " + state + ". ";
    const passages = item.passages.flatMap(({ id, publisher }) => {
      const note = run.notes[id];
      if (!note?.startsWith(prefix)) return [];
      const reason = note.slice(prefix.length).trim();
      return reason ? [{ id, publisher, reason }] : [];
    });
    if (!passages.length) return [];
    return [
      {
        state,
        label,
        passages,
        summary: label + " · " + passages.map((p) => p.id).join(", "),
      },
    ];
  });
  if (!checks.length) return;

  const action = run.opposing.length
    ? "Review the opposing evidence before using this claim. A matching setting can still yield a different result."
    : !run.groups.length
      ? "Hold this claim. Look for a test that measures the requested result under these conditions."
      : checks.some((check) => check.state !== "confirmed")
        ? "Use only measurements from the requested setting. Check the original methods for missing details."
        : "Check the measured result before citing it. A matching setting alone cannot establish the claim.";
  return { action, checks };
}

// Handwritten examples belong only to these two audited outcomes. Matching an
// archive ID or a fresh run's verdict never grants it the editorial wording.
function editorial({ item, run, source }: ReviewInput) {
  if (
    source !== "replay" ||
    run.policy !== "echoproof" ||
    item.kind !== "public" ||
    run.case_id !== item.id ||
    run.error ||
    run.unresolved.length ||
    run.opposing.length
  )
    return;
  const [first, second] = run.groups;
  if (first?.join(",") !== "p1,p2,p3") return;
  if (
    item.id === "python-exact" &&
    item.scope === "exact" &&
    run.trace_id === "example-0004" &&
    run.verdict === "single" &&
    run.groups.length === 1 &&
    run.irrelevant.join(",") === "p4"
  ) {
    return {
      sentence:
        "The CPython team measured a 25% average speedup from 3.10 to 3.11 on pyperformance with GCC builds on Ubuntu Linux [p1].",
      avoid: "Two independent teams reproduced a 25% average speedup.",
      why: "AWS and Real Python cite the CPython benchmark [p2, p3]. The Phoronix summary reports a speedup without that average [p4].",
    };
  }
  if (
    item.id === "python-broad" &&
    item.scope === "direction" &&
    run.trace_id === "example-0061" &&
    run.verdict === "corroborated" &&
    run.groups.length === 2 &&
    second.join(",") === "p4" &&
    !run.irrelevant.length
  ) {
    return {
      sentence:
        "CPython 3.11 ran faster than 3.10 in the CPython team’s pyperformance tests and Phoronix’s Ryzen 9 5950X benchmarks [p1, p4].",
      avoid: "Our service will be 25% faster after the upgrade.",
      why: "The two summaries support the direction of the change. Benchmark our workload before forecasting a migration gain.",
    };
  }
}

const modes = {
  replay: "Recorded replay v1",
  live: "Local live run",
  import: "Imported packet · local run",
};
export function review(input: ReviewInput) {
  const { item, run, source } = input;
  const mode =
    modes[source] +
    " · " +
    (item.kind === "synthetic"
      ? "Synthetic test"
      : source === "import"
        ? "User-supplied passages"
        : "Public paraphrases");
  const result = run.error ? "Incomplete run" : verdicts[run.verdict];
  // Triage unresolved comparisons for a reader. These clues never vote on the verdict.
  const comparisons = item.passages
    .filter(
      (p) =>
        !run.error &&
        run.unresolved.includes(p.id) &&
        /\d/.test(p.text) &&
        /\b(?:faster|slower|higher|lower|more|less|fewer|longer|shorter|favou?rs?|as long|versus|compared)\b/i.test(
          p.text,
        ),
    )
    .map((p) => p.id);
  const findings = [
    policies[run.policy],
    result,
    run.verdict === "single" && !run.error && run.groups.length === 1
      ? run.groups[0][0]
      : plural(run.groups.length, "origin"),
  ].join(" · ");
  const warnings = [
    ...(run.error ? ["Agent error · " + run.error] : []),
    ...(run.opposing.length
      ? ["Opposing evidence · " + run.opposing.join(", ")]
      : []),
    ...(run.unresolved.length
      ? ["Unresolved · " + run.unresolved.join(", ")]
      : []),
    ...(comparisons.length
      ? [
          "Read " +
            comparisons.join(", ") +
            " before relying on this finding. These unresolved passages contain comparisons and numbers. Check which result belongs to each side.",
        ]
      : []),
    ...(run.irrelevant.length
      ? ["Out of scope · " + run.irrelevant.join(", ")]
      : []),
  ];
  const entries = item.passages.map((p) => {
    const kind = role(p, run);
    const origin = run.groups.find((group) => group.includes(p.id))?.[0];
    const label =
      kind === "cited" ? "Attributed to " + origin : roleNames[kind];
    return {
      id: p.id,
      title: p.id + " · " + p.publisher,
      url: p.url,
      label,
      note: run.notes[p.id],
      excerpt: comparisons.includes(p.id) ? p.text : undefined,
    };
  });
  const caveat =
    item.kind === "synthetic"
      ? "Fictional test data. These findings describe policy behavior only."
      : "The policy assessed the supplied passages. Check the original methods and scope before relying on its verdict.";
  return {
    mode,
    claim: item.claim,
    findings,
    warnings,
    setting: applicability(input),
    entries,
    draft: editorial(input),
    caveat,
    trace: run.trace_id,
  };
}

// Plain text keeps untrusted import fields inert. Each field stays on one line.
export function reviewText(note: ReturnType<typeof review>) {
  const { mode, claim, findings, warnings, entries, draft, caveat, trace } =
    note;
  return (
    [
      "EchoProof AI / Review note",
      mode,
      "",
      "Claim under review",
      claim,
      "",
      "Policy finding",
      findings,
      ...warnings,
      "",
      ...(note.setting
        ? [
            "Does this apply?",
            note.setting.action,
            ...note.setting.checks.map((check) => check.summary),
            "",
          ]
        : []),
      ...(draft
        ? [
            "Editorial example for this recorded run only",
            "Suggested migration wording",
            draft.sentence,
            "",
            "Unsupported wording to avoid",
            "“" + draft.avoid + "”",
            draft.why,
            "",
          ]
        : []),
      "Passage ledger",
      ...entries.flatMap((e) => [
        e.title + " · " + e.label,
        ...(e.note ? [e.note] : []),
        ...(e.excerpt ? ["Passage for manual review", e.excerpt] : []),
        e.url,
        "",
      ]),
      caveat,
      "Trace ID · " + trace,
    ]
      .map((line) => line.replace(/[\r\n\t\u2028\u2029]+/g, " "))
      .join("\r\n") + "\r\n"
  );
}
