"""A shared pronoun or matching platform cannot identify the user's workload."""

import json
from itertools import product

import httpx
import pytest

from echoproof import telemetry
from echoproof.evidence import SPECIAL
from echoproof.runner import investigate
from echoproof.schema import MODEL, Case, load_cases
from echoproof.withdrawal import _audit
from tools.check_traces import verify


def packet(target: str) -> Case:
    c = load_cases()["python-broad"]
    c.claim = f"CPython 3.11 ran faster than 3.10 {target}."
    return c


def self_plan(c: Case):
    return _audit(c, {p.id: p.id for p in c.passages}, frozenset())


@pytest.mark.parametrize(
    "target",
    [
        "on our workloads",
        "for our users",
        "on our Linux fleet",
        "on my own code",
        "for us",
        "when we deploy it",
        "under your peak traffic",
        "on customer traffic",
        "under real-user requests",
        "on production transactions",
        "on live sessions",
        "when you upgrade",
    ],
)
def test_benchmark_cannot_speak_for_a_customer(target):
    r = self_plan(packet(target))
    assert r.verdict == "unresolved" and not r.groups and not r.opposing


def test_all_proposals_hold_even_when_both_writers_say_our():
    c = packet("on our workloads")
    c.passages[0].text += " We ran these benchmarks on our workloads."
    ids = [p.id for p in c.passages]
    for votes in product([*ids, *sorted(SPECIAL)], repeat=len(ids)):
        r = _audit(c, dict(zip(ids, votes, strict=True)), frozenset())
        assert r.verdict == "unresolved" and not r.groups
        assert "Name the measured workload" in r.notes["p1"]


def test_named_workload_can_resolve_when_the_correct_data_arrives():
    c = packet("on the Rowan workload")
    assert not self_plan(c).groups
    c.passages[
        0
    ].text = "We measured a speedup for CPython 3.11 over 3.10 on the Rowan workload in 18 trials."
    assert self_plan(c).groups == [["p1"]]
    c.claim = c.claim.replace("Rowan", "Willow")
    assert not self_plan(c).groups


def test_matched_audience_can_qualify_but_a_mention_cannot():
    c = packet("on customer traffic")
    c.passages = c.passages[:1]
    c.passages[0].text += " Next year we will test on customer traffic."
    assert not self_plan(c).groups
    c.passages[
        0
    ].text = "We measured a speedup for CPython 3.11 over 3.10 on customer traffic in 18 trials."
    assert self_plan(c).groups == [["p1"]]


def test_benchmark_scope_still_works():
    assert len(self_plan(packet("on tested workloads")).groups) == 2
    assert len(self_plan(packet("on pyperformance")).groups) == 1


async def test_resolver_records_count_without_owner_or_claim(monkeypatch: pytest.MonkeyPatch):
    c = packet("on our Juniper fleet")

    async def propose(self: object, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "127.0.0.1"
        return httpx.Response(
            200,
            json={
                "model": MODEL,
                "done": True,
                "message": {"content": json.dumps({p.id: p.id for p in c.passages})},
                "prompt_eval_count": 84,
                "eval_count": 20,
            },
        )

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", propose)
    telemetry.configure(hosted=False)
    run = await investigate(c)
    assert run.verdict == "unresolved"
    event = telemetry.get_event(run.trace_id)
    assert event and "Juniper" not in json.dumps(event)
    verify(run.export(), event)
    span = next(s["attributes"] for s in event["spans"] if s["name"] == "resolve_origins")
    assert span["echo.blocked_owner"] == span["echo.setting_unverified"] == 2
    assert span["echo.origins"] == 0
