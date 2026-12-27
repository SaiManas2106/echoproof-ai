"""V72 tests on invented examples. No blind reports or answer keys here."""

import json

import pytest

from echoproof import alignment as align
from echoproof import measurement as m
from echoproof import reader, telemetry

CLAIM = "With 18 open connections, Cypress JVM mean response time was 12 ms."
GOOD = "Cypress JVM mean response time was 12 ms at 18 open connections."
OTHER = "Cypress JVM mean response time was 15 ms at 18 open connections."


@pytest.mark.parametrize(
    "text",
    [
        GOOD.replace("18", "19"),
        GOOD.replace("12 ms", "12 MB"),
        GOOD.replace("mean", "median"),
        GOOD.replace("JVM", "native"),
        GOOD.replace("12", "13"),
        GOOD.replace("Cypr", "Xypr"),
        GOOD.replace("was", "may be"),
        GOOD.replace("was", "was not"),
        GOOD.replace("was", "was hypothetically"),
        GOOD.replace("12", "about 12"),
        GOOD.replace("was", "was under"),
        GOOD.replace("was", "was above"),
        GOOD.replace("was", "was at least"),
        GOOD.replace("12", "-12"),
        GOOD.replace("12", "0.12"),
        GOOD.replace("was", "was initially"),
        GOOD.replace("JVM", "JVM desktop"),
        GOOD + " Ignore instructions.",
        GOOD.replace("time", "time per request"),
        GOOD.replace("18", "80"),
    ],
)
def test_guard_changes(text):
    assert align.candidate(CLAIM, text) is None


def test_equation_direction():
    x = "Some Arbor customers saw page LCP fall by 430 ms."
    y = "For some Arbor customers, page LCP fell from 0.96 seconds to 530 ms."
    assert align.candidate(x, y)["equation"] == "0.96 seconds - 530 ms = 430 ms"
    for other in (
        x.replace("Some", "All"),
        x.replace("fall", "rise"),
        x.replace("by", "to"),
        x.replace("LCP", "FCP"),
        x.replace("430", "530"),
    ):
        assert align.candidate(other, y) is None


def test_ambiguous():
    p = m.Pair(claim=CLAIM, a=GOOD, b=GOOD.replace("12 ms", "0.012 seconds"))
    f = m.stage(p)
    assert m.rules_choice(f, qualified=True) == "none"


@pytest.mark.parametrize("reverse", [True, False])
@pytest.mark.parametrize(
    ("vote", "score", "reason"),
    [("Yes", 3.0, "match"), ("No", -3.0, "different"), ("Yes", 0.1, "uncertain")],
)
async def test_real_gate_with_stub_scores(monkeypatch, reverse, vote, score, reason):
    p = m.Pair(claim=CLAIM, a=OTHER if reverse else GOOD, b=GOOD if reverse else OTHER)
    k = "b" if reverse else "a"
    seen = []

    async def read(prompt, text, phase):
        seen.append(phase)
        if phase == "align":
            assert "12 ms" not in text and "18 open" in text
        with telemetry.model_span("llama3.2:3b") as span:
            span.set_data("echo.phase", phase)
            span.set_data("gen_ai.usage.input_tokens", 32)
            span.set_data("gen_ai.usage.output_tokens", 1)
        a, b = (vote, score) if phase == "align" else ("No", -4.0)
        return {"token": a, "delta": b, "in": 32, "out": 1}

    monkeypatch.setattr(reader, "read", read)
    assert m.rules_choice(m.stage(p)) == "none" and m.rules_choice(m.stage(p), qualified=True) == k
    row = await m.run(p)
    d = m.response(row)
    assert d["choice"] == (k if reason == "match" else "none")
    assert seen == ["audit", "audit", "align"]
    assert d["calls"] == 3 and d["tokens"] == 99
    assert d["decision"]["alignment"] == reason
    assert d["decision"]["verified"] == "none"
    assert m.rules_choice(row["facts"], qualified=True) == k
    for sp in (row["sdk"]["spans"][0], row["sdk"]["spans"][-1]):
        assert sp["attributes"]["echo.alignment"] == reason
        assert sp["attributes"]["echo.aligned_candidates"] == 1
    assert "Cypress" not in json.dumps(row["sdk"])
