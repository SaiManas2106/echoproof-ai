"""Regression tests use fictitious tools, with ground truth in each assertion."""

import pytest

from echoproof.performance import classify
from echoproof.schema import Case, Passage

CLAIM = "In JPEG processing tests, Paint-Pro was faster than Paint."
PRIMARY = "We benchmarked JPEG images in five runs. Paint-Pro took 420 ms and Paint took 1 second."


def packet(claim, *texts, links=None, scope="direction"):
    passages = [
        Passage(
            id=f"p{i}",
            publisher=f"Lab {i}",
            url=f"https://lab{i}.example.org/bench",
            text=text,
            links=(links or {}).get(i, []),
        )
        for i, text in enumerate(texts, 1)
    ]
    return Case(
        id="pair", title="Review", kind="synthetic", claim=claim, scope=scope, passages=passages
    )


def labels(case):
    results = classify(case)
    assert results is not None
    assert set(results) == {p.id for p in case.passages}
    assert all(why for _, why in results.values())
    return {pid: label for pid, (label, _) in results.items()}


@pytest.mark.parametrize(
    "sentence,expected",
    [
        ("Paint took 1 second and Paint-Pro took 720 ms.", "p1"),
        ("Paint-Pro took 2 seconds and Paint took 720 ms.", "opposes"),
        ("Paint took 0.1 seconds and Paint-Pro took 100 ms.", "unclear"),
        ("The fastest run took 320 ms using Paint-Pro and 1.2 seconds using Paint.", "p1"),
        ("The fastest run took 0.2 s with Paint and 900 ms with Paint-Pro.", "opposes"),
        ("Paint-Pro took 2 ms and Paint-Pro-Max took 7 ms.", "irrelevant"),
        ("Paint-Pro took 1 s and Paint took 4 MB.", "unclear"),
        ("Paint-Pro took 1 s for JPEG and Paint took 4 s for PNG.", "unclear"),
        ("Paint-Pro took 1 s on the GPU and Paint took 4 s.", "unclear"),
        ("Paint-Pro took 1 s and Paint took 4 s on another host.", "unclear"),
        ("Paint-Pro took 1 s and Paint took 4 s. It was not significant.", "unclear"),
        ("Paint-Pro took 1 s and Paint took 4 s. Paint took 2 s.", "unclear"),
        ("Paint-Pro took 0 ms and Paint took 1 s.", "unclear"),
        ("Paint-Pro took 1 s and Paint took 5 s per frame.", "unclear"),
        ("Paint-Pro took 1 s per loop and Paint took 5 s.", "unclear"),
        ("Paint-Pro averaged 1 s and Paint took 5 s.", "unclear"),
        ("Paint-Pro took 2 µs and Paint took 0.003 ms.", "p1"),
        ("Paint-Pro took 1 s and Paint took 5 s. Paint-Pro was slower than Paint.", "unclear"),
        ("With cold and warm caches, Paint-Pro took 1 s and Paint took 5 s.", "unclear"),
        ("We predicted Paint-Pro was faster than Paint.", "unclear"),
        ("Another team measured Paint-Pro was faster than Paint.", "unclear"),
    ],
)
def test_durations(sentence, expected):
    assert labels(packet(CLAIM, "We ran ten JPEG image tests. " + sentence)) == {"p1": expected}


def test_format_and_operation():
    png = "On one server, we measured a large PNG resize at 270 ms with Paint-Pro and 510 ms with Paint."
    assert labels(packet(CLAIM, PRIMARY, png)) == {"p1": "p1", "p2": "irrelevant"}
    claim = "For large PNG resizing, Paint-Pro was faster than Paint."
    assert labels(packet(claim, PRIMARY, png)) == {"p1": "irrelevant", "p2": "p2"}
    assert labels(packet(claim, png.replace("resize", "decode"))) == {"p1": "irrelevant"}


def test_interval_and_independent_timing():
    claim = "Paint-Pro was 2 to 3 times faster than Paint in an image resizing benchmark."
    primary = (
        "We measured image resizing on a server. Paint-Pro was 2 to 3 times faster than Paint."
    )
    secondary = (
        "Lab 2 cites Lab 1 for a 2 to 3 times speedup in image resizing with Paint-Pro over Paint."
    )
    separate = (
        "I timed image resizing over six runs. My Paint-Pro pipeline averaged 2.4 ms per loop "
        "and the Prism tensor pipeline averaged 3.5 ms."
    )
    case = packet(claim, primary, secondary, separate, scope="exact", links={2: ["p1"], 3: ["p2"]})
    assert labels(case) == {"p1": "p1", "p2": "p1", "p3": "irrelevant"}
    case.claim = claim.replace("2 to 3", "1.5 to 3")
    assert set(labels(case).values()) == {"irrelevant"}
    case.scope = "direction"
    case.claim = "Published tests measured Paint-Pro image resizing performance."
    assert labels(case) == {"p1": "p1", "p2": "p1", "p3": "p3"}
    case.passages.reverse()
    assert labels(case) == {"p1": "p1", "p2": "p1", "p3": "p3"}
    case.passages[1].text = secondary.replace("2 to 3", "5 to 6")
    assert labels(case)["p2"] == "unclear"


def test_only_first_hand_and_unique_sources_count():
    echo = "According to Lab 1, Paint-Pro was faster than Paint in JPEG tests."
    case = packet(CLAIM, PRIMARY, PRIMARY, PRIMARY.replace("420", "490"), echo)
    case.passages[2].url = case.passages[0].url + "#table"
    assert labels(case) == {"p1": "p1", "p2": "p1", "p3": "p1", "p4": "unclear"}


def test_link_must_identify_the_reported_measurement():
    echo = "According to Lab 1, for JPEG images Paint-Pro took 420 ms and Paint took 1 second."
    links = {2: ["p1"], 3: ["p1"], 4: ["p1"]}
    case = packet(
        CLAIM,
        PRIMARY,
        echo,
        echo.replace("420", "400"),
        echo.replace("Lab 1", "Lab 9"),
        links=links,
    )
    assert labels(case) == {"p1": "p1", "p2": "p1", "p3": "unclear", "p4": "unclear"}


def test_head_to_head_without_image_workload():
    report = "We timed 400 queries. Atlas took 1200 ms and Comet took 1 second."
    assert labels(packet("Comet was faster than Atlas in tests.", report)) == {"p1": "p1"}
    assert labels(packet("Comet was slower than Atlas in tests.", report)) == {"p1": "opposes"}


@pytest.mark.parametrize(
    "claim",
    [
        "Comet was faster than Atlas on our laptop.",
        "Comet is faster than Atlas for every image.",
        "Comet processed files 30% faster than Atlas.",
        "Comet 3 ran faster than Comet 2.",
        "Rendering time fell by 12 ms.",
        "Comet was faster than Atlas on Linux.",
    ],
)
def test_outside_grammar_defers(claim):
    assert classify(packet(claim, PRIMARY)) is None
