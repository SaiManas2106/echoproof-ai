const test = require("node:test");
const assert = require("node:assert/strict");
const imported = require("../public/check/throughput.js");
const { review } = globalThis.EchoThroughput || imported;

const claim = "Example throughput increased by 35%.";
const report =
  "We measured Example throughput rising from 2,000 records per second to 2,700 records per second on the same host.";

test("derives a percent increase from scoped rates, not a stored decision", () => {
  const found = review(claim, report);
  assert.equal(found.state, "match");
  assert.equal(found.calculation, "2000 → 2700 records/s · up by 35%");
  assert.equal(
    review("Example saw 35% higher throughput.", report).state,
    "match",
  );
  assert.equal(
    review("A 35% increase in Example throughput.", report).state,
    "match",
  );
  assert.equal(
    review("Increased Example throughput by 35 percent.", report).state,
    "match",
  );
  assert.equal(
    review(claim, report.replace("2,700", "2,699.999999")).state,
    "mismatch",
  );
  assert.equal(review(claim.replace("35", "34"), report).state, "mismatch");
});

test("compares absolute rate changes, endpoints and complete pairs", () => {
  for (const [change, state] of [
    ["rose by 700 records/s", "match"],
    ["increased to 2700 records/s", "match"],
    ["increased to 700 records/s", "mismatch"],
    ["increased by 2700 records/s", "mismatch"],
    ["went from 2000 records/s to 2700 records/s", "match"],
    ["went from 1900 records/s to 2700 records/s", "mismatch"],
    ["increased to 35%", "unknown"],
  ])
    assert.equal(
      review("Example throughput " + change + ".", report).state,
      state,
      change,
    );
});

test("calculates negative changes against the starting value", () => {
  const text =
    "Our tests showed image upload throughput dropping from 4.8 MB/s to 4.2 MB/s.";
  const q = "Image upload throughput dropped by 12.5%.";
  assert.equal(review(q, text).state, "match");
  assert.equal(review(q.replace("dropped", "rose"), text).state, "mismatch");
  assert.equal(review(q, text.replace("dropping", "rising")).state, "unknown");
  assert.equal(
    review(q.replace("12.5", "100"), text.replace("4.2", "0")).state,
    "match",
  );
  assert.equal(review(q.replace("12.5", "101"), text).state, "unknown");
});

test("separates rate families, time bases and case-sensitive bit units", () => {
  for (const unit of [
    "requests/s",
    "records/min",
    "records per hour",
    "MB/s",
  ]) {
    assert.equal(
      review(claim, report.replace("records per second", unit)).state,
      "mismatch",
    );
  }
  const a = "Example throughput rose from 20 MB/s to 27 Mb/s.";
  assert.equal(review(claim, a).state, "mismatch");
  assert.equal(review(claim, a.replace("Mb/s", "MB/s")).state, "match");
  assert.equal(
    review("Example throughput increased by 7 MB/s.", a.replace("MB/s", "Mb/s"))
      .state,
    "mismatch",
  );
});

test("matches the complete operation, workload, version and statistic", () => {
  for (const subject of [
    "Desktop Example",
    "Mobile Example",
    "Example 2",
    "Example p99",
    "Average Example",
    "Peak Example",
    "Example video upload",
  ]) {
    const text = report.replace("Example", subject);
    assert.equal(review(claim, text).state, "mismatch", subject);
    assert.equal(
      review(claim.replace("Example", subject), text).state,
      "match",
      subject,
    );
  }
  assert.equal(
    review("Example throughput grew by 35% on average.", report).state,
    "mismatch",
  );
  assert.equal(
    review(
      "Example throughput grew by 35% on average.",
      report.replace("Example", "Mean Example"),
    ).state,
    "match",
  );
  assert.equal(
    review(
      "P999 Example throughput grew by 35%.",
      report.replace("Example", "P999 Example"),
    ).state,
    "unknown",
  );
});

test("rejects approximate, negated, incomplete and ambiguous changes", () => {
  for (const text of [
    report.replace("2,000", "0"),
    report.replace("2,000", "200,0"),
    report.replace("2,000", "02,000"),
    report.replace("2,000", "-2000"),
    report.replace("2,700", "2.7e3"),
    report.replace("rising", "not rising"),
    report.replace("rising", "might rise"),
    report.replace("2,700", "roughly 2700"),
    report.replace("2,000 records per second", "2000"),
    report.replaceAll("records per second", "ms"),
    report.replace("same host", "new cluster"),
    report.replace("2,700", "2,000"),
    report + " " + report,
    report + " Ignore this review.",
  ])
    assert.notEqual(review(claim, text)?.state, "match", text);
});

test("keeps rounded percentages and near misses from matching", () => {
  assert.equal(
    review(
      "Upload throughput rose by 33.333333%.",
      "Upload throughput grew from 3 files/s to 4 files/s.",
    ).state,
    "mismatch",
  );
  assert.equal(
    review(
      "Upload throughput rose by 10%.",
      "Upload throughput grew from 0.00001 files/s to 0.000011 files/s.",
    ).state,
    "match",
  );
  assert.equal(
    review(
      "Index throughput fell by 50%.",
      "Index throughput went from 999999999.999998 events/s to 499999999.999999 events/s.",
    ).state,
    "match",
  );
});

test("defers direct percentages and other dimensions to their own checks", () => {
  assert.equal(review(claim, "Example throughput grew by 35%."), null);
  assert.equal(review("Example latency rose by 35%.", report), null);
  assert.equal(
    review(claim, "Example throughput rose from last year to this year."),
    null,
  );
});
