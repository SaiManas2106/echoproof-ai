"""Regression tests for the audit clock. All inference is stubbed here."""

import json
from copy import deepcopy

import httpx
import pytest

from echoproof import telemetry, tracecheck
from echoproof.api import app
from echoproof.schema import MODEL, ROOT


def sample():
    bundle = json.loads((ROOT / "artifacts/verification16/browser.json").read_bytes())
    return bundle["runs"][0], bundle["events"][0]


def timer(event):
    return next(s for s in event["spans"] if s["name"] == "resolve_origins")


def checks(event):
    return [
        s for s in event["spans"] if s["attributes"].get("gen_ai.tool.name") in tracecheck.CHECKS
    ]


def test_projection_contains_no_text_and_does_not_change_results():
    run, event = sample()
    run["notes"]["p1"] = "PRIVATE source context"
    snapshot = deepcopy((run, event))
    summary = tracecheck.assess(run, event)
    assert summary["status"] == "covered" and summary["inside"] == 6
    assert summary["measured"] == 2 and summary["origins"] == 1 and summary["rejected"] == 1
    assert summary["tools"] == 7
    assert 0 < summary["tool_union_ms"] <= summary["window_ms"]
    assert "PRIVATE" not in json.dumps(summary)
    assert (run, event) == snapshot


@pytest.mark.parametrize("side", ["left", "right", "both"])
def test_bad_boundary_does_not_need_an_error_span(side):
    run, event = sample()
    window = timer(event)
    tools = checks(event)
    if side != "right":
        window["start_timestamp"] = tools[0]["end_timestamp"]
    if side != "left":
        window["end_timestamp"] = tools[-1]["start_timestamp"]
    view = tracecheck.assess(run, event)
    assert view["status"] == "gap" and view["inside"] == (4 if side == "both" else 5)
    assert all(s["status"] == "ok" for s in event["spans"])
    assert view["origins"] == 1


def test_identical_boundaries_and_partial_overlap():
    run, event = sample()
    window = timer(event)
    tools = checks(event)
    window["start_timestamp"] = tools[0]["start_timestamp"]
    window["end_timestamp"] = tools[-1]["end_timestamp"]
    assert tracecheck.assess(run, event)["inside"] == 6
    window["start_timestamp"] += 0.00000025
    assert tracecheck.assess(run, event)["status"] == "gap"


def test_union_never_counts_parallel_work_twice():
    assert tracecheck._union([]) == 0
    assert tracecheck._union([(10, 11), (0, 4), (1, 3), (3, 7), (7, 8)]) == 9
    run, event = sample()
    tools = checks(event)
    tools[0]["end_timestamp"] = tools[-1]["end_timestamp"]
    summary = tracecheck.assess(run, event)
    assert summary["status"] == "covered"
    assert summary["tool_union_ms"] == round(
        1000 * (tools[-1]["end_timestamp"] - tools[0]["start_timestamp"]), 3
    )


@pytest.mark.parametrize(
    "fault",
    [
        "none",
        "missing",
        "duplicate",
        "trace",
        "root",
        "parent",
        "order",
        "name",
        "token",
        "wrongtool",
        "wrongcount",
        "ledger",
        "missing_both",
        "decision",
        "rejected",
        "plan",
        "invalid_time",
        "unbounded",
        "reversed",
        "interval",
        "unhealthy",
        "error",
        "user_text",
        "scope",
        "invalid_mode",
    ],
)
def test_bad_or_unavailable_data_cannot_pass(fault):
    run, event = sample()
    spans = event["spans"]
    tool = checks(event)[-1]
    if fault == "none":
        event = None
    if fault == "missing":
        spans.remove(tool)
    if fault == "duplicate":
        spans.append(tool)
    if fault == "trace":
        event["trace_id"] = "c" * 32
    if fault == "root":
        spans[0]["is_segment"] = False
    if fault == "parent":
        tool["parent_span_id"] = "a" * 16
    if fault == "order":
        run["order"] = []
    if fault == "name":
        timer(event)["name"] = "filtered"
    if fault == "token":
        run["input_tokens"] += 1
    if fault == "wrongtool":
        tool["name"] = "execute_tool find_replication"
    if fault == "wrongcount":
        tool["attributes"]["echo.passages"] = 0
    if fault == "ledger":
        run["steps"].pop(2)
    if fault == "missing_both":
        spans.remove(tool)
        run["steps"].pop(-3)
    if fault == "decision":
        spans[0]["attributes"]["echo.verdict"] = "disputed"
    if fault == "rejected":
        timer(event)["attributes"]["echo.rejected"] = True
    if fault == "plan":
        run["proposals"]["p4"] = "p1"
    if fault == "invalid_time":
        tool["start_timestamp"] = float("nan")
    if fault == "unbounded":
        tool["end_timestamp"] = spans[0]["end_timestamp"] + 1
    if fault == "reversed":
        tool["end_timestamp"] = tool["start_timestamp"] - 1
    if fault == "interval":
        timer(event)["start_timestamp"] = spans[0]["start_timestamp"]
    if fault == "unhealthy":
        tool["status"] = "error"
    if fault == "error":
        run["error"] = "invalid_plan"
    if fault == "user_text":
        tool["attributes"]["gen_ai.tool.name"] = "PRIVATE"
    if fault == "scope":
        spans[0]["attributes"]["echo.scope"] = "PRIVATE"
    if fault == "invalid_mode":
        run["mode"] = "bad"
    assert tracecheck.assess(run, event) == {"status": "incomplete"}


@pytest.mark.parametrize("mode", ["no-header", "include", "unavailable", "wrong-origin"])
async def test_live_summary_is_opt_in_and_never_reruns_the_model(monkeypatch, mode):
    calls = []

    async def dispatch(self, request):
        calls.append(request.url.path)
        return httpx.Response(
            200,
            json={
                "model": MODEL,
                "done": True,
                "message": {"content": '{"p1":"p1","p2":"p1","p3":"p1","p4":"p4"}'},
                "prompt_eval_count": 419,
                "eval_count": 42,
            },
        )

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", dispatch)
    if mode == "unavailable":
        monkeypatch.setattr(telemetry, "get_event", lambda _: None)
    headers = {} if mode == "no-header" else {"x-echoproof-timing": "1"}
    if mode == "wrong-origin":
        headers["origin"] = "https://example.invalid"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
    ) as client:
        res = await client.post(
            "/api/run", json={"case_id": "python-exact", "policy": "echoproof"}, headers=headers
        )
    if mode == "wrong-origin":
        assert res.status_code == 403 and not calls
        return
    assert calls == ["/api/chat"] and res.status_code == 200
    payload = res.json()
    assert payload["verdict"] == "single"
    if mode == "no-header":
        assert "timing" not in payload
    elif mode == "unavailable":
        assert payload["timing"] == {"status": "incomplete"}
    else:
        summary = payload["timing"]
        assert summary["status"] == "covered" and summary["trace"] == payload["trace_id"]
        assert len(summary["checks"]) == summary["inside"] == 6
        assert summary["input"] + summary["output"] == 461
        assert "CPython" not in json.dumps(summary)
