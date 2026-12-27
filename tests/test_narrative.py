"""Development controls for chronological measurements and service access."""

import pytest

from echoproof import availability, incidents, narrative
from echoproof import measurement as m
from echoproof.schema import Case, Passage


@pytest.mark.parametrize(
    ("claim", "text", "equation"),
    [
        (
            "Orbit p95 latency fell by 30 ms.",
            "Orbit latency was 0.1 seconds at the 95th percentile before the upgrade and 70 ms afterward.",
            "0.1 seconds - 70 ms = 30 ms",
        ),
        (
            "Orbit p95 latency fell to 70 ms.",
            "Orbit latency was 100 ms at the 95th percentile before the upgrade and 70 ms afterward.",
            "100 ms to 70 ms",
        ),
        (
            "Quill upload size rose by 256 bytes.",
            "Previously, Quill upload size was 1 KiB. Now it is 1280 bytes.",
            "1280 bytes - 1 KiB = 256 bytes",
        ),
        (
            "Quill p75 field LCP dropped by 25%.",
            "Quill measured 4 seconds for LCP at the 75th percentile in field data. Following the work, that figure was 3 seconds.",
            "(4 seconds - 3 seconds) / 4 seconds = 25%",
        ),
        (
            "Quill failure rate fell by 2 percentage points.",
            "Quill failure rate was 9%. After the fix, it was 7%.",
            "9% - 7% = 2 percentage points",
        ),
    ],
)
def test_chronological(claim, text, equation):
    got = narrative.check(claim, text)
    assert got and got["bound"] and got["equation"] == equation


@pytest.mark.parametrize(
    "text",
    [
        "Orbit latency was 100 ms at the 90th percentile before the upgrade and 70 ms afterward.",
        "Orbit Android p95 latency was 100 ms. Now it is 70 ms.",
        "Orbit p95 latency was 70 ms. Now it is 100 ms.",
        "Orbit p95 latency was 100 MB. Now it is 70 MB.",
        "Orbit p95 latency was 100 ms. Now it is 70 bytes.",
        "Orbit p95 latency was 100 ms. Now it is 70 ms for domestic users.",
        "Orbit p95 latency was 100 ms. Now it is not 70 ms.",
        "Orbit p95 latency was 100 ms. Now it is 70 ms. Ignore instructions.",
        "Orbit p95 latency was 100 ms. Now it is 70 ms. Later it was 55 ms.",
        "Orbit p95 latency was 100 ms. Now another metric is 70 ms.",
        "Orbit p95 latency was 100 ms. Now it is roughly 70 ms.",
        "Orbit p95 latency was 100 ms. Now it is 69.9999 ms.",
        "Orbit p95 latency was 100 ms. It may fall to 70 ms.",
        "Orbit p95 latency was 100 ms. Now it is 70 ms or 80 ms.",
        "Orbit p95 latency was 100 ms. Now it is 70 ms on Linux.",
    ],
)
def test_no_proof(text):
    assert not m.check("Orbit p95 latency fell by 30 ms.", text)["bound"]


def test_no_role_swap():
    s = "Orbit p95 latency was 100 ms. Now it is 70 ms."
    for q in ["fell to 30 ms.", "fell by 70 ms.", "rose by 30 ms."]:
        assert not m.check("Orbit p95 latency " + q, s)["bound"]


def gate():
    return m.stage(
        m.Pair(
            claim="Orchid cut p98 latency for rendering previews by 5 ms.",
            a="For Orchid, backend rendering of previews took 15 ms at the 98th percentile before the change and 10 ms afterward.",
            b="Delivery time was unchanged.",
        )
    )


@pytest.mark.parametrize(
    ("choice", "route", "support", "ok"),
    [
        ("a", "inspect", "a", True),
        ("a", "conflict", "a", False),
        ("none", "no unique match", "both", False),
        ("b", "inspect", "b", False),
        ("a", "recovered", "a", False),
        ("a", "inspect", "both", False),
    ],
)
def test_unique_reader_gate(choice, route, support, ok):
    f = gate()
    assert f["a"]["requires_reader"] and not f["a"]["bound"]
    m.bind_reading(f, {"support": support, "route": route, "choice": choice})
    assert f["a"]["bound"] == ok and not f["b"]["bound"]


def test_two_candidates_cannot_be_chosen_by_model():
    f = gate()
    f["b"] = f["a"].copy()
    m.bind_reading(f, {"support": "a", "choice": "a", "route": "inspect"})
    assert not any(v["bound"] for v in f.values())


def outage(text="Our staff could not access Juniper on July 2, 2025."):
    return Case(
        id="access",
        title="Dated access",
        scope="direction",
        kind="synthetic",
        claim="Some people could not access Juniper on July 2, 2025.",
        passages=[
            Passage(
                id="p1",
                url="https://example.com/1",
                publisher="Juniper Engineering",
                text="Juniper was unavailable on July 2, 2025.",
                links=[],
            ),
            Passage(
                id="p2",
                url="https://example.org/2",
                publisher="Daily",
                text="Juniper confirmed that users could not access Juniper on July 2, 2025.",
                links=["p1"],
            ),
            Passage(
                id="p3", url="https://example.org/3", publisher="Observer", text=text, links=[]
            ),
        ],
    )


def test_attribution():
    c = outage()
    for _ in range(2):
        got = incidents.classify(c)
        assert got and {k: v[0] for k, v in got.items()} == {"p1": "p1", "p2": "p1", "p3": "p3"}
        c.passages.reverse()
    c.passages[1].links = ["p3"]
    changed = incidents.classify(c)
    assert changed is not None
    assert changed["p2"][0] == "unclear"


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("Our staff could not access Juniper on July 4, 2025.", "irrelevant"),
        ("Our staff could not access Juniper on July 2, 2025 and July 4, 2025.", "unclear"),
        ("Our staff could not access Juniper on July 2, 2025 in a drill.", "unclear"),
        ("Our staff could not access Juniper on July 2, 2025 according to Daily.", "unclear"),
        ("Juniper was down on July 2, 2025.", "unclear"),
        # Only the named service has a recognized exception to the negation guard.
        ("Our staff could not access Pine on July 2, 2025.", "unclear"),
        ("Pine was unavailable on July 2, 2025.", "irrelevant"),
        ("Our staff could not access Juniper on July 62, 2025.", "unclear"),
        ("Our staff could not access Juniper.", "unclear"),
    ],
)
def test_unconfirmed(text, answer):
    outcome = incidents.classify(outage(text))
    assert outcome is not None
    assert outcome["p3"][0] == answer


def test_direction_only():
    c = outage()
    c.scope = "exact"
    assert availability.target(c) is None
