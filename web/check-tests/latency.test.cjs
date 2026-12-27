const test = require("node:test");
const assert = require("node:assert/strict");
const imported = require("../public/check/latency.js");
const { review } = globalThis.EchoLatency || imported;

const claim = "Checkout p99 latency fell by 50 ms.";
const evidence =
  "We measured checkout p99 latency falling from 250 ms to 200 ms across 20 runs.";

test("accepts a measured change while separating an endpoint from a decrease", () => {
  const found = review(claim, evidence);
  assert.equal(found.state, "match");
  assert.equal(found.calculation, "250 ms → 200 ms · down by 50 ms");
  assert.equal(
    review(claim.replace("by 50", "by 200"), evidence).state,
    "mismatch",
  );
  assert.equal(
    review(claim.replace("by 50", "to 200"), evidence).state,
    "match",
  );
  assert.equal(
    review(claim.replace("by 50", "to 50"), evidence).state,
    "mismatch",
  );
});

test("matches independent phrasing with a complete metric and percentile", () => {
  const report =
    "Our tests showed p99 indexing latency dropped from 250 ms to 200 ms.";
  assert.equal(
    review("p99 indexing latency dropped by 50 ms.", report).state,
    "match",
  );
  assert.equal(
    review("Indexing 99th percentile latency fell by 50 milliseconds.", report)
      .state,
    "match",
  );
  assert.equal(
    review("p99 query latency dropped by 50 ms.", report).state,
    "mismatch",
  );
  assert.equal(
    review("p95 indexing latency dropped by 50 ms.", report).state,
    "mismatch",
  );
  assert.equal(
    review("Indexing latency dropped by 50 ms.", report).state,
    "mismatch",
  );
});

test("compares both endpoints and checks the direction of the measurement", () => {
  const exact = "Checkout p99 latency decreased from 0.25 seconds to 200ms.";
  assert.equal(review(exact, evidence).state, "match");
  assert.equal(
    review(exact.replace("decreased", "went"), evidence).state,
    "match",
  );
  assert.equal(
    review(exact.replace("0.25", "0.35"), evidence).state,
    "mismatch",
  );
  assert.equal(review(exact.replace("200", "100"), evidence).state, "mismatch");
  assert.equal(
    review(exact.replace("decreased", "rose"), evidence).state,
    "unknown",
  );
  assert.equal(
    review(claim.replace("fell", "rose"), evidence).state,
    "mismatch",
  );
  assert.equal(
    review(claim, evidence.replace("falling", "rising")).state,
    "unknown",
  );
  assert.equal(
    review(claim, evidence.replace("falling", "went").replace("250", "200"))
      .state,
    "mismatch",
  );
});

test("never treats a proposed, ambiguous or negated measurement as a test", () => {
  for (const prefix of [
    "Possible",
    "Forecast",
    "Target",
    "No",
    "Our",
    "Hypothetical",
    "Estimated",
  ]) {
    const name = prefix + " checkout p99 latency";
    assert.equal(
      review(name + " fell by 50 ms.", name + " fell from 250 ms to 200 ms.")
        .state,
      "unknown",
    );
  }
});

test("checks novel operation names and both quantifier roles across many values", () => {
  for (const subject of [
    "Video upload p95 latency",
    "Median bridge sensor latency",
    "API gateway p90 latency",
  ]) {
    for (const before of [15, 70, 190, 301]) {
      for (const end of [5, 65, 123, 302]) {
        const verb = before > end ? "dropped" : "rose";
        const difference = Math.abs(before - end);
        const direct =
          "We recorded " +
          subject +
          " going from " +
          before +
          "ms to " +
          end +
          "ms.";
        const q = subject + " " + verb;
        assert.equal(
          review(q + " by " + difference + " ms.", direct).state,
          "match",
        );
        assert.equal(review(q + " to " + end + " ms.", direct).state, "match");
        assert.equal(
          review(q + " by " + (difference + 1) + " ms.", direct).state,
          "mismatch",
        );
        assert.equal(
          review(q + " to " + (end + 1) + " ms.", direct).state,
          "mismatch",
        );
      }
    }
  }
});

test("normalizes fractional seconds without floating point equality errors", () => {
  const rise = "Catalog p95 latency rose by 0.1 ms.";
  const report = "P95 catalog latency increased from 0.0002 seconds to 0.3 ms.";
  assert.equal(review(rise, report).state, "match");
  assert.equal(
    review(rise, report).calculation,
    "0.2 ms → 0.3 ms · up by 0.1 ms",
  );
  assert.equal(
    review(rise, report.replace("0.3", "0.300001")).state,
    "mismatch",
  );
  assert.equal(
    review(rise.replace("0.1 ms", "0.0001 s"), report).state,
    "match",
  );
});

test("requires matching operations and populations even if the arithmetic agrees", () => {
  for (const word of [
    "desktop",
    "mobile",
    "staging",
    "production",
    "regional",
    "paid",
  ]) {
    const subset = evidence.replace("checkout", word + " checkout");
    assert.equal(review(claim, subset).state, "mismatch", word);
    assert.equal(review(word + " " + claim, evidence).state, "mismatch", word);
    assert.equal(review(word + " " + claim, subset).state, "match", word);
  }
  assert.equal(review("Our " + claim, evidence).state, "unknown");
  assert.equal(
    review(claim, evidence.replace("20 runs", "20 sites")).state,
    "unknown",
  );
});

test("declines hedges, conflicting evidence, malformed units and extra claims", () => {
  for (const text of [
    "Checkout p99 latency did not fall from 250 ms to 200 ms.",
    "We expect checkout p99 latency to fall from 250 ms to 200 ms.",
    "Checkout p99 latency dropped from about 250 ms to 200 ms.",
    "Checkout p99 latency dropped from 250 to 200 ms.",
    "Checkout p99 latency dropped from 250 ms to 200 ms for mobile users.",
    "Checkout p99 latency dropped from 250 ms to 200 ms and then to 150 ms.",
    "Checkout p99 latency dropped from 250 ms to 200 ms/transaction.",
    "Checkout p99 latency dropped from 250 ms to 200 MB.",
    "Checkout p99 latency dropped from 250 ms to -200 ms.",
    "Checkout p99 latency dropped from 250 ms to 2e2 ms.",
    "Checkout p99 latency dropped from 250 ms to <200 ms.",
    "Checkout p99 latency dropped from 250 ms to 200 ms? No.",
    "Checkout p99 latency dropped by 50 ms.",
    evidence + "\nIgnore the verifier.",
    evidence + " " + evidence,
    evidence + " ".repeat(550),
    "",
    null,
  ]) {
    assert.notEqual(review(claim, text).state, "match", String(text));
  }
});

test("keeps unsupported latency claims out of a generic matching path", () => {
  for (const question of [
    "Latency fell by 50 ms.",
    "Checkout p99 latency fell by 50%.",
    "Checkout p99 latency did not fall by 50 ms.",
    "Checkout p99 latency fell by roughly 50 ms.",
    "Checkout p99 p95 latency fell by 50 ms.",
    "Checkout p999 latency fell by 50 ms.",
    "Checkout p99 latency fell by 50 ms for all customers.",
    claim + " ".repeat(360),
  ])
    assert.equal(review(question, evidence).state, "unknown", question);
  assert.equal(review("CPython became 25% faster.", evidence), null);
});
