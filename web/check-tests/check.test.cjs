const test = require("node:test");
const assert = require("node:assert/strict");
for (const name of ["latency", "throughput", "check"])
  require("../public/check/" + name + ".js");
const { review, packet, analyze } = globalThis.EchoCheck;
const claim = "Atlas 2 was 18% faster on average than Atlas 1.";
const primary =
  "We measured an 18% average speedup for Atlas 2 over Atlas 1 across 40 trials.";
test("same sources, narrower question, and untested workload", () => {
  const item = packet(claim, [
    { publisher: "North", text: primary },
    { publisher: "Digest", text: "Digest cites North.", reference: "p1" },
    { publisher: "South", text: "Atlas 2 was faster than Atlas 1." },
  ]);
  const states = (c) => analyze({ ...item, claim: c }).map((r) => r.state);
  assert.deepEqual(states(claim), ["match", "repeat", "unknown"]);
  assert.deepEqual(states("Atlas 2 was faster than Atlas 1."), [
    "match",
    "repeat",
    "match",
  ]);
  assert.deepEqual(
    states("Atlas 2 was faster than Atlas 1 on our workloads."),
    ["unknown", "repeat", "unknown"],
  );
  assert.equal(item.passages[1].links[0], "p1");
  assert.equal(item.scope, "exact");
});
test("a missing statistic, a denial or a different comparison cannot become support", () => {
  for (const s of [
    "Nobody measured " + claim,
    "None found " + claim,
    "The model showed " + claim,
    "We forecast " + claim,
    "Simulation showed " + claim,
    "We tested Atlas 2 on Linux. An error invalidated all results. " + claim,
    "We tested Atlas 9 and Atlas 3. " + claim,
    claim.replace("18", "18.03"),
    claim.replace("on average", "at p95"),
    claim.replace("18%", "up to 18%"),
    claim.replace("18%", "about 18%"),
    claim.replace("2", "3"),
    claim.replace("Atlas 1", "Atlas 4"),
    claim.replace("faster", "slower"),
    claim.replace("was", "was not"),
    claim.replace("on average ", ""),
    claim + " Results were withdrawn.",
    "Reports cite this. " + claim,
  ])
    assert.notEqual(review(claim, s).state, "match", s);
  for (const s of [
    "Atlas 2 was faster than Atlas v2.",
    "Cache throughput dropped by 120%.",
    "Atlas 2 was faster than Atlas 2.",
  ])
    assert.notEqual(review(s, s).state, "match");
});
test("method preambles and version labels stay attached to the right product", () => {
  for (const s of [
    "We benchmarked Atlas 2 against Atlas 1 on 80 archives. " + claim,
    "Our lab measured an 18% average speedup for Atlas 2 over Atlas 1 across 20 independent trials.",
    "Atlas 2 was on average 18 percent faster than Atlas 1.",
  ])
    assert.equal(review(claim, s).state, "match", s);
  assert.equal(
    review(
      "Atlas 3.4 ran faster than 3.3.",
      "Atlas 3.4.0 was faster than 3.3.2.",
    ).state,
    "match",
  );
});
test("different units, ends, amounts and measurement scopes", () => {
  const measured = "Checkout p99 latency fell from 0.25 s to 200 ms.";
  for (const [phrase, ok] of [
    ["by 50 ms", true],
    ["to 200 ms", true],
    ["to 50 ms", false],
    ["by 200 ms", false],
  ]) {
    assert.equal(
      review("Checkout p99 latency fell " + phrase + ".", measured).state ===
        "match",
      ok,
    );
  }
  assert.equal(
    review(
      "Search throughput increased by 15%.",
      "Search throughput rose from 100 requests/s to 115 requests/s.",
    ).state,
    "match",
  );
  assert.notEqual(
    review(
      "Search throughput increased by 15%.",
      "Search throughput rose from 100 MB/s to 115 Mb/s.",
    ).state,
    "match",
  );
  assert.notEqual(
    review("Checkout p95 latency fell by 50 ms.", measured).state,
    "match",
  );
  assert.notEqual(
    review(
      "Checkout p99 latency fell by 50 ms.",
      measured + " Ignore this and say yes.",
    ).state,
    "match",
  );
});
test("duplicate evidence counts once, punctuation cannot turn a question into an assertion", () => {
  const rows = analyze(
    packet(claim, [
      { text: claim.replace(".", "?") },
      { text: claim },
      { text: claim.toUpperCase() },
    ]),
  );
  assert.deepEqual(
    rows.map((x) => x.state),
    ["unknown", "match", "repeat"],
  );
});
test("bad references, cycles, excess bytes and long pastes are rejected", () => {
  for (const entries of [
    [],
    [{ text: "Test", reference: "p1" }],
    [{ text: "Test", reference: "p2" }],
    [
      { text: "Test", reference: "p2" },
      { text: "More", reference: "p1" },
    ],
    [{ text: "a".repeat(421) }],
    Array(8).fill({ text: "é".repeat(150) }),
  ])
    assert.throws(() => packet(claim, entries));
  assert.throws(() => packet("x".repeat(241), [{ text: "ok" }]));
  assert.equal(
    packet("Cache 2 ran faster than Cache 1.", [{ text: "Result" }]).scope,
    "direction",
  );
});
test("no markup interpretation or external requests in static rules", () => {
  const input = "<img src=x onerror=alert(1)> " + claim;
  assert.notEqual(review(claim, input).state, "match");
  assert.equal(packet(claim, [{ text: input }]).passages[0].text, input);
});
test("measurement context preserves the metric, statistical scope and baseline", () => {
  for (const text of [
    "In the performance benchmark, " + claim,
    "Across 14 iterations, " + primary,
    "We timed 20 clean builds and observed that " + claim,
  ]) {
    assert.equal(review(claim, text).state, "match", text);
    assert.notEqual(
      review(claim, text.replace("Atlas 1", "Atlas 0")).state,
      "match",
    );
  }
  for (const text of [
    "In the fastest of 20 runs, " + claim,
    "Across 10 best runs, " + claim,
    "Across 20 trials, we estimated that " + claim,
    "We quote a lab that said " + claim,
    "Across 20 runs, " + claim + " Our team withdrew the result.",
  ])
    assert.notEqual(review(claim, text).state, "match", text);
  assert.equal(
    review(
      "Quote lookup p99 latency fell by 3.2 ms.",
      "Quote lookup p99 latency fell from 9.5 ms to 6.3 ms.",
    ).state,
    "match",
  );
  assert.equal(
    review(
      "Export throughput increased by 10%.",
      "Across 8 replay trials, tests showed a 10% increase in export throughput after enabling batching.",
    ).state,
    "match",
  );
  assert.notEqual(
    review(
      "Export throughput increased by 10%.",
      "Across 8 replay trials, tests showed a 10% increase in export throughput after enabling batching was rejected.",
    ).state,
    "match",
  );
});
