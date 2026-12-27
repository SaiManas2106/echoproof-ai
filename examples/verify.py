"""Recheck recorded EchoProof results offline. Run with Python 3.10+."""

import json
from pathlib import Path
from statistics import median


def check(actual, expected, label):
    if actual != expected:
        raise ValueError(f"{label} expected {expected!r}, found {actual!r}")


def main():
    data = json.loads(Path(__file__).with_name("records.json").read_text("utf-8"))
    case = data["python"]
    docs = {p["id"]: p for p in case["reports"]}
    for p in docs.values():
        for other in p["links"]:
            if other not in docs:
                raise ValueError("Missing linked report")
    # These are saved model assignments. No model is run in this check.
    check(case["model_groups"], {"p1": "p1", "p2": "p1", "p3": "p1", "p4": "p4"}, "groups")
    roots = set(case["model_groups"].values())
    check(roots, {"p1", "p4"}, "distinct groups")
    check([docs[i]["links"] for i in ["p2", "p3"]], [["p1"], ["p1"]], "same source")
    for row, expected in zip(case["hosted"], [(2, 383), (1, 450), (2, 447)], strict=True):
        check((len(row["qualifying"]), row["input"] + row["output"]), expected, row["trace"])
        if not set(row["qualifying"]) <= roots:
            raise ValueError("Unknown group")
        print(
            row["trace"], row["policy"], len(row["qualifying"]), "counted,", expected[1], "tokens"
        )
    check(
        [r["qualifying"] for r in case["hosted"]],
        [["p1", "p4"], ["p1"], ["p1", "p4"]],
        "hosted count",
    )
    for run, n in zip(case["timers"], [0, 6], strict=True):
        intervals = run["checks"]
        check(len(intervals), 6, "checks")
        if any(start > end for start, end in intervals):
            raise ValueError("Invalid times")
        inside = sum(0 <= start <= end <= run["duration_ms"] for start, end in intervals)
        check(inside, n, run["trace"])
        print(run["trace"], inside, "of 6 inside", run["duration_ms"], "ms")
    check(max(end for _, end in case["timers"][0]["checks"]), -0.131, "last tool before")
    change = case["wording_control_local"]
    check(change[0]["claim"].replace("tested", "our"), change[1]["claim"], "wording")
    check([r["counted"] for r in change], [2, 0], "local evidence")
    check([r["proposed"] for r in change], [2, 2], "local proposals")
    print("Local only: tested 2, our 0")
    checks = case["frozen_replay"]
    check(checks[1]["p4"].replace("32%", "25%"), checks[2]["p4"], "amount control")
    check(
        [t["counts"] for t in checks],
        [[2, 1, 2, 2], [2, 1, 2, 2], [2, 2, 2, 2], [2, 1, 2, 1]],
        "offline outcomes",
    )
    runs = data["indexing"]["recorded"]
    x, y, z = runs
    check(x["claim"], y["claim"], "same claim")
    check(y["claim"].replace("by 50 ms", "by 200 ms"), z["claim"], "negative control")
    check([r["initial_answers"] for r in runs], [["No", "Yes"]] * 3, "first responses")
    check([r["action"] for r in runs], ["abstain", "inspect", "abstain"], "verdict")
    check([r["choice"] for r in runs], ["none", "b", "none"], "passage")
    check([r["tool_calls"] for r in runs], [4, 3, 3], "tools")
    check([sum(r["chat_tokens"]) for r in runs], [752, 468, 718], "totals")
    check(x["chat_tokens"], y["chat_tokens"] + [142, 142], "extra calls")
    check(y["chat_tokens"], [232, 236], "remaining calls")
    check(y["p99_before_ms"] - y["p99_after_ms"], 50, "p99 decrease")
    for run in runs:
        print(
            run["trace"],
            len(run["chat_tokens"]),
            "calls,",
            sum(run["chat_tokens"]),
            "tokens,",
            run["action"],
            run["choice"],
        )
    print("Tokens saved:", sum(x["chat_tokens"]) - sum(y["chat_tokens"]))
    samples = data["indexing"]["warm_local_ms"]
    for phase, m in (("before", 4107.5), ("after", 1798.5)):
        check(len(samples[phase]), 4, phase)
        check(median(samples[phase]), m, phase)
        print(phase, "median", round(m / 1000, 2), "s")
    print("PASS. Recorded comparisons and arithmetic only. No inference or external requests.")


if __name__ == "__main__":
    main()
