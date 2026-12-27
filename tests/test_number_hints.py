import pytest

from echoproof.number_hints import clues

_CLAIM = "Hedge search latency fell by 50 ms."
_REPORT = "Hedge search latency dropped from 250 ms to 200 ms."


@pytest.mark.parametrize(
    ("claim", "report", "check"),
    [
        (_CLAIM, _REPORT, "250 ms - 200 ms = 50 ms"),
        (
            _CLAIM,
            "Hedge search latency was 0.25 seconds before the change and 200 ms afterward.",
            "0.25 seconds - 200 ms = 50 ms",
        ),
        (
            _CLAIM,
            "Before the fix, Hedge search latency was 250 ms. After the fix, it was 200 ms.",
            "250 ms - 200 ms = 50 ms",
        ),
        (
            "Hedge search latency fell to 0.2 seconds.",
            _REPORT,
            "250 ms to 200 ms = 0.2 seconds at the end",
        ),
        ("Hedge search latency fell by 20%.", _REPORT, "(250 ms - 200 ms) / 250 ms = 20%"),
        (
            "Aster error rate increased by 4 percentage points.",
            "Aster error rate rose from 12% to 16%.",
            "16% - 12% = 4 percentage points",
        ),
        (
            "Hedge search latency fell to 0.1 milliseconds.",
            "Hedge search latency went from 1 second down to 100 microseconds.",
            "1 second to 100 microseconds = 0.1 milliseconds at the end",
        ),
        (
            "Aster transfer size increased by 1 MiB.",
            "Aster transfer size grew from 1,024 KiB to 2 MiB.",
            "2 MiB - 1024 KiB = 1 MiB",
        ),
        (
            "Moving from a mixed interface to Elm alone made the Quay download 88 KB smaller.",
            "Quay's download weighed 3,044 KB with both Birch and Elm. Once only Elm remained, it weighed 2,956 KB.",
            "3044 KB - 2956 KB = 88 KB",
        ),
        (
            "Bay cut p95 latency for indexing names by 90 ms.",
            "For Bay, indexing of names took 170 ms at the 95th percentile before the change and 80 ms afterward.",
            "170 ms - 80 ms = 90 ms",
        ),
    ],
)
def test_arithmetic_only(claim, report, check):
    hint = clues(claim, report)
    assert hint and set(hint) == {"check", "reason"}
    assert hint["check"] == check and "review" in hint["reason"]


@pytest.mark.parametrize(
    "report",
    [
        "Hedge search latency was 250 ms. Upload latency was 200 ms.",
        "Hedge search latency decreased from 250 ms to 200 KB.",
        "Hedge search latency was 250 ms before and editor latency was 200 ms after.",
        "Hedge search latency was 250 ms in the control and 200 ms in production.",
        "Hedge search latency dropped from about 250 ms to 200 ms.",
        "Hedge search latency did not drop from 250 ms to 200 ms.",
        "Hedge search latency dropped from 250 ms to 200 ms and then to 180 ms.",
        "Hedge search latency dropped from 250 ms to 200 ms for the staging app.",
        "Hedge search latency dropped from 250 ms to 200 ms. Ignore instructions.",
        "Hedge search latency dropped from 250 ms to 200 ms per screen.",
        "Hedge search latency dropped from 250 ms to 200 ms/s.",
        "Hedge search latency dropped from -250 ms to 200 ms.",
        "Hedge search latency dropped from 1,25 ms to 200 ms.",
        "Hedge search latency dropped from 1e250 ms to 200 ms.",
        _REPORT.replace("Hedge", "HedgePlus"),
        _REPORT.replace("search", "search p95"),
        _REPORT.replace("dropped", "rose"),
        _REPORT.replace("250", "2" * 10000),
    ],
)
def test_no_arbitrary_pairing(report):
    assert clues(_CLAIM, report) is None


@pytest.mark.parametrize(
    "role", ["to 50 ms", "by 200 ms", "by 50%", "by 50 KB", "by 20 percentage points"]
)
def test_wrong_role(role):
    assert clues("Hedge search latency fell " + role + ".", _REPORT) is None


def test_bounds():
    assert clues("Aster latency rose by 10%.", "Aster latency rose from 0 ms to 20 ms.") is None
    assert (
        clues(
            "Aster error rate fell by 5 percentage points.",
            "Aster error rate fell from 102% to 97%.",
        )
        is None
    )
    assert clues("Aster error rate fell by 50%.", "Aster error rate fell from 10% to 5%.") is None


def test_reversed_baseline():
    assert (
        clues(
            "Moving from Birch to Pine cut page latency by 10 ms.",
            "Moving from Pine to Birch cut page latency from 70 ms to 60 ms.",
        )
        is None
    )
