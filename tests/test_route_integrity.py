"""Route integrity and presentation checks. No external model needed."""

import json

import pytest

from echoproof import explicit, reader, telemetry
from echoproof import measurement as m


def pair():
    return m.Pair(
        claim="Lynx chart render time fell by 80 ms.",
        a="Lynx chart render time fell from 100 ms to 20 ms.",
        b="Lynx export size rose from 20 KB to 30 KB.",
    )


@pytest.mark.parametrize(
    ("claim", "passage", "kind", "accepted"),
    [
        (
            "Store launch rate rose by 4 percentage points.",
            "Store launch rate rose from 90% to 94%.",
            "percent",
            True,
        ),
        ("Store launch rate rose by 4%.", "Store launch rate rose from 90% to 94%.", None, False),
        (
            "Store launch rate rose to 94%.",
            "Store launch rate rose from 90% to 94%.",
            "percent",
            True,
        ),
        ("Store launch rate rose to 94%.", "Store launch rate rose from 90% to 194%.", None, False),
        ("Average latency fell by 2 ms.", "Average latency fell from 8 to 6 ms.", None, False),
        ("Store latency fell to 2 ms.", "Store latency fell from 4 to 7 to 2 ms.", None, False),
        (
            "Store latency fell to 2 ms.",
            "Store latency fell from a range of 4 to 7 ms to 2 ms.",
            "range",
            True,
        ),
        (
            "Store latency fell by 2 ms.",
            "Store latency fell from a range of 4 to 7 ms to 2 ms.",
            None,
            False,
        ),
        ("Store latency fell by 4 ms.", "Store latency fell from 5 to 2 ms.", "transition", False),
        (
            "Store latency fell by 4 ms.",
            "Store latency fell from 5 to 1 ms after the fix.",
            "transition",
            True,
        ),
        (
            "Store latency fell by 4 ms.",
            "Store latency fell from 5 to 1 ms for new accounts.",
            None,
            False,
        ),
        ("Store latency fell by 4 ms.", "Store latency fell from 5 MB to 1 ms.", None, False),
        (
            "Atria detected the outage within one minute.",
            "Atria detected an incident within 60 seconds.",
            "detection",
            True,
        ),
        (
            "Atria detected the outage within one minute.",
            "Atria detected an incident within 1 second.",
            None,
            False,
        ),
        (
            "Atria detected the outage within one minute.",
            "Axis detected an incident within one minute.",
            None,
            False,
        ),
        (
            "Within 9 minutes, 95% of the Atlas network was back online.",
            "Within 540 seconds, 95% of Atlas's network was back to normal.",
            "recovery",
            True,
        ),
        (
            "Within 9 minutes, 95% of the Atlas network was back online.",
            "Within 540 seconds, 95% of Atlas's services were back to normal.",
            None,
            False,
        ),
        (
            "Within 9 minutes, 95% of the Atlas network was back online.",
            "Within 540 seconds, 90% of Atlas's network was back to normal.",
            None,
            False,
        ),
    ],
)
def test_literal_bounds(claim, passage, kind, accepted):
    item = explicit.prove(claim, passage)
    assert (item.kind if item else None) == kind
    assert bool(item and item.reading.result == "consistent") == accepted


@pytest.mark.parametrize(
    ("choice", "support", "status", "count", "route"),
    [
        ("none", "neither", "skipped", 1, "calculation"),
        ("none", "neither", "skipped", 2, "hold"),
        ("none", "neither", "weak", 1, "hold"),
        ("none", "both", "disagreement", 1, "hold"),
        ("none", "b", "skipped", 1, "hold"),
        ("b", "b", "skipped", 1, "hold"),
    ],
)
def test_isolated_route(choice, support, status, count, route):
    base = {"choice": choice, "support": support, "route": "no unique match"}
    state = {
        "choice": "none",
        "eligible": list("ab")[:count],
        "support": "neither",
        "comparison": {"status": status},
    }
    m.finalize(pair(), state, base)
    assert state["route"] == route
    assert state["choice"] == ("a" if route == "calculation" else "none")
    assert state["support"] == "neither"
    assert base["support"] == support


@pytest.mark.parametrize(("votes", "picked"), [("AB", "a"), ("AA", "none"), ("BA", "none")])
async def test_provisional_is_always_a_hold(monkeypatch, votes, picked):
    data = m.Pair(
        claim="Hedge search latency fell by 50 ms.",
        a="Hedge search latency was 0.25 seconds before the change and 200 ms afterward.",
        b="The weather was sunny.",
    )
    seq = iter(votes)

    async def read(prompt, text, phase):
        token = next(seq) if phase == "lead" else "No"
        with telemetry.model_span("llama3.2:3b") as span:
            span.set_data("echo.phase", phase)
            span.set_data("gen_ai.usage.input_tokens", 32)
            span.set_data("gen_ai.usage.output_tokens", 1)
        return {"token": token, "delta": 3 if token == "A" else -3, "in": 32, "out": 1}

    monkeypatch.setattr(reader, "read", read)
    r = await m.run(data)
    event = r["sdk"]
    out = m.response(r)
    assert out["choice"] == "none" and out["route"] == "hold"
    assert out["lead"]["side"] == picked
    assert ("check" in out["lead"]) == (picked == "a")
    assert out["calls"] == 4 and out["audit"]["held_back"] == 1
    assert event["spans"][0]["attributes"]["echo.review_leads"] == int(picked == "a")
    assert "Hedge" not in json.dumps(event)
