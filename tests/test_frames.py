import pytest

from echoproof import frames

CLAIM = "Merchant checkout latency dropped by 120 ms."
REPORT = "Merchant checkout latency went from 0.32 s to 200 ms."


def test_operation_conversion():
    proof = frames.prove(CLAIM, REPORT)
    assert proof["bound"] and proof["equation"] == "0.32 s - 200 ms = 120 ms"
    assert frames.prove(CLAIM.replace("by", "to"), REPORT) is None
    assert frames.prove(CLAIM.replace("by 120", "to 200"), REPORT)["bound"]


@pytest.mark.parametrize(
    "report",
    [
        REPORT.replace("0.32 s to 200 ms", "200 ms to 0.32 s"),
        REPORT.replace("went", "never went"),
        REPORT.replace("Merchant", "Retail"),
        REPORT.replace("200 ms", "under 200 ms"),
        REPORT.replace("200 ms", "200 MB"),
        REPORT.replace("Merchant", "Merchant P90"),
        REPORT.replace("0.32 s", "0.32 ss"),
        REPORT.replace("went", "might have gone"),
    ],
)
def test_reject_invalid(report):
    assert frames.prove(CLAIM, report) is None


def test_direction_role():
    assert (
        frames.prove(
            "Oslo to Paris checkout latency dropped by 120 ms.",
            REPORT.replace("Merchant", "Paris to Oslo"),
        )
        is None
    )
