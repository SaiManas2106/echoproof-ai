const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = readFileSync(
  join(__dirname, "../public/check/retry.js"),
  "utf8",
);

function harness() {
  let now = 0;
  const timers = new Map();
  const sandbox = {
    performance: { now: () => now },
    setTimeout(fn, delay) {
      timers.set(fn, now + delay);
      return fn;
    },
    clearTimeout(fn) {
      timers.delete(fn);
    },
  };
  vm.runInNewContext(source, sandbox);
  return {
    ...sandbox.EchoRetry,
    // Simulate a backgrounded tab waking up after more than one tick.
    advance(ms) {
      now += ms;
      for (const [fn, at] of [...timers]) {
        if (at > now) continue;
        timers.delete(fn);
        fn();
      }
    },
  };
}

function reply(status, hint) {
  return new Response(null, {
    status,
    headers: hint === undefined ? {} : { "Retry-After": hint },
  });
}

test("ordinary errors and invalid 503 hints do not imply stuck cleanup", () => {
  const retry = harness();
  for (const hint of [
    undefined,
    "",
    "-1",
    "3s",
    "0",
    "1.5",
    "1e2",
    "9".repeat(30),
  ]) {
    assert.equal(retry.handle(reply(503, hint)), false);
  }
  assert.equal(retry.handle(reply(422, "5")), false);
  assert.equal(retry.getSnapshot(), null);
});

test("older servers returning a bare conflict get a short, bounded pause", () => {
  const retry = harness();
  assert.equal(retry.handle(reply(409)), true);
  assert.equal(retry.getSnapshot().countdown, "Try again in 2 seconds.");
  retry.advance(2000);
  assert.equal(retry.getSnapshot(), null);
});

test("overlapping replies never shorten a delay and a late timer uses elapsed time", () => {
  const retry = harness();
  let calls = 0;
  const unsubscribe = retry.subscribe(() => calls++);
  retry.handle(reply(409, "2"));
  retry.advance(500);
  retry.handle(reply(503, "5"));
  retry.handle(reply(409, "1"));
  assert.equal(calls, 2);
  unsubscribe();
  retry.advance(4200);
  assert.match(retry.getSnapshot().reason, /cleaning up/);
  assert.equal(retry.getSnapshot().countdown, "Try again in 1 second.");
  retry.advance(800);
  assert.equal(retry.getSnapshot(), null);
  assert.equal(calls, 2);
});
