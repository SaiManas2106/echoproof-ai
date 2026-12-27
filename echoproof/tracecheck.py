"""Check one completed EchoProof investigation against its own Sentry SDK spans.

The resolver and its tools are siblings. Parentage alone says nothing about coverage.
Only measurements and approved labels leave this function, never passage text.
"""

import math
import re
from collections import Counter
from typing import Any

Row = dict[str, Any]
CHECKS = {
    "check_incident",
    "compare_benchmarks",
    "inspect_methods",
    "follow_reference",
    "find_replication",
    "read_passage",
}
MODEL = "chat llama3.2:3b"


def _need(condition: bool) -> None:
    if not condition:
        raise ValueError("Incomplete trace or ledger")


def _number(t: Any) -> bool:
    return type(t) in (float, int) and math.isfinite(t) and t >= 0


def _count(v: Any) -> int:
    _need(type(v) is int and v >= 0)
    return int(v)


def _ms(a: float, b: float) -> float:
    return round((b - a) * 1000, 3)


def _union(intervals: list[tuple[float, float]]) -> float:
    """Seconds in at least one interval, counting overlap just once."""
    total = 0.0
    right = -math.inf
    for start, end in sorted(intervals):
        total += max(0.0, end - max(start, right))
        right = max(right, end)
    return total


def _inspect(run: Row, event: Row) -> Row:
    trace = event["trace_id"]
    _need(bool(re.fullmatch("[0-9a-f]{32}", trace)) and trace == run["trace_id"])
    _need(run["policy"] in ("echoproof", "conventional") and run["error"] is None)
    root, *children = event["spans"]
    _need(root["name"] == "invoke_agent EchoProof" and root.get("parent_span_id") is None)
    attr = root["attributes"]
    _need(attr["sentry.op"] == "gen_ai.invoke_agent" and attr["echo.policy"] == run["policy"])
    _need(run["mode"] in ("local", "hosted") and attr.get("echo.mode", run["mode"]) == run["mode"])
    _need(attr["echo.scope"] in ("direction", "exact"))
    start, end = root["start_timestamp"], root["end_timestamp"]
    _need(_number(start) and _number(end) and start < end)
    seen: set[str] = set()
    for s in event["spans"]:
        sid = s["span_id"]
        _need(bool(re.fullmatch("[0-9a-f]{16}", sid)) and sid not in seen)
        seen.add(sid)
        _need(s["trace_id"] == trace and s["status"] == "ok" and s["is_segment"] is (s is root))
        _need(s is root or s["parent_span_id"] == root["span_id"])
        a, b = s["start_timestamp"], s["end_timestamp"]
        _need(_number(a) and _number(b) and start <= a <= b <= end)
    (chat,) = [s for s in children if s["name"] == MODEL]
    (decision,) = [s for s in children if s["name"] == "validate_claim"]
    _need(chat["attributes"]["sentry.op"] == "gen_ai.chat")
    _need(decision["attributes"]["sentry.op"] == "echo.decision")
    ca = chat["attributes"]
    for key in ("input_tokens", "output_tokens"):
        _need(_count(ca["gen_ai.usage." + key]) == _count(run[key]))
    origins = len(run["groups"])
    for attributes in (attr, decision["attributes"]):
        _need(_count(attributes["echo.origins"]) == origins)
        _need(attributes["echo.verdict"] == run["verdict"])
    plan = run["proposals"]
    _need(set(plan) == set(run["order"]) and len(plan) == len(run["order"]) > 0)
    _need(set(plan.values()) <= set(plan) | {"opposes", "irrelevant", "unclear"})
    _need(_count(ca["echo.measured"]) == sum(i == j for i, j in plan.items()))
    audit = run["policy"] == "echoproof"
    by_name = [s for s in children if s["name"] == "resolve_origins"]
    _need(len(by_name) == int(audit))
    tools = sorted(
        [s for s in children if s["attributes"]["sentry.op"] == "gen_ai.execute_tool"],
        key=lambda s: s["start_timestamp"],
    )
    _need(len(children) == len(tools) + len(by_name) + 2)
    steps = run["steps"]
    tool_steps = [s for s in steps if s["kind"] == "tool"]
    other = Counter((s["kind"], s["name"]) for s in steps if s["kind"] != "tool")
    expected = Counter([("model", MODEL), ("decision", "validate_claim")])
    if audit:
        expected["decision", "resolve_origins"] += 1
    _need(other == expected and len(tools) > 0)
    for i, (tool, step) in enumerate(zip(tools, tool_steps, strict=True)):
        name = step["name"]
        _need(name == "search_passages" if not i else name in CHECKS)
        _need(tool["name"] == "execute_tool " + name)
        _need(tool["attributes"]["gen_ai.tool.name"] == name)
        _need(_count(tool["attributes"]["echo.passages"]) == len(step["ids"]))
    _need(tools[0]["end_timestamp"] <= chat["start_timestamp"])
    _need(chat["end_timestamp"] <= decision["start_timestamp"])
    base = {
        "trace": trace,
        "root_ms": _ms(start, end),
        "chat_ms": _ms(chat["start_timestamp"], chat["end_timestamp"]),
        "tools": len(tools),
        "measured": ca["echo.measured"],
        "origins": origins,
        "input": run["input_tokens"],
        "output": run["output_tokens"],
        "scope": attr["echo.scope"],
    }
    if not audit:
        _need(len(tools) == 1)
        return {**base, "status": "baseline"}
    (timer,) = by_name
    left, right = timer["start_timestamp"], timer["end_timestamp"]
    _need(chat["end_timestamp"] <= left < right <= decision["start_timestamp"])
    ra = timer["attributes"]
    _need(ra["sentry.op"] == "echo.decision" and _count(ra["echo.origins"]) == origins)
    labels = {p: g[0] for g in run["groups"] for p in g}
    for key, label in (
        ("irrelevant", "irrelevant"),
        ("opposing", "opposes"),
        ("unresolved", "unclear"),
    ):
        labels.update(dict.fromkeys(run[key], label))
    _need(set(labels) == set(plan))
    _need(
        sum(map(len, run["groups"]))
        + sum(len(run[k]) for k in ("opposing", "irrelevant", "unresolved"))
        == len(plan)
    )
    _need(_count(attr["echo.passages"]) == len(plan))
    _need(tool_steps[0]["ids"] == run["order"])
    _need(all(set(s["ids"]) <= set(plan) for s in tool_steps))
    _need(_count(ra["echo.rejected"]) == sum(labels[k] != v for k, v in plan.items()))
    _need(
        _count(ra["echo.references"])
        == sum(s["name"] == "execute_tool follow_reference" for s in tools)
    )
    counters = {
        tag: _count(ra["echo.blocked_" + tag])
        for tag in ("intervention", "metric", "relation")
        if "echo.blocked_" + tag in ra
    }
    _need(sum(counters.values()) <= len(plan))
    checks, clips = [], []
    for tool in tools[1:]:
        a, b = tool["start_timestamp"], tool["end_timestamp"]
        _need(chat["end_timestamp"] <= a <= b <= decision["start_timestamp"])
        # Test the original timestamps. Rounding first can conceal a sub-microsecond miss.
        inside = left <= a and b <= right
        if max(left, a) < min(right, b):
            clips.append((max(left, a), min(right, b)))
        checks.append(
            {
                "tool": tool["attributes"]["gen_ai.tool.name"],
                "start_ms": _ms(left, a),
                "end_ms": _ms(left, b),
                "inside": inside,
            }
        )
    count = sum(c["inside"] for c in checks)
    return {
        **base,
        "status": "empty" if not checks else "covered" if count == len(checks) else "gap",
        "inside": count,
        "checks": checks,
        "rejected": ra["echo.rejected"],
        **({"blocked": counters} if counters else {}),
        "window_ms": _ms(left, right),
        "tool_union_ms": round(1000 * _union(clips), 3),
    }


def assess(run: Row, event: Row | None) -> Row:
    """A missing or inconsistent capture is inconclusive, never a successful check."""
    try:
        if event is not None:
            return _inspect(run, event)
    except (TypeError, AttributeError, IndexError, KeyError, ValueError, OverflowError):
        pass
    return {"status": "incomplete"}
