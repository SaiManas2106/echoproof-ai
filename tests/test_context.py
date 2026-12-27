import pytest

from echoproof.measurement import check


@pytest.mark.parametrize(
    "claim,report,expected",
    [
        ("P95 latency fell to 50 ms.", "P95 latency fell 75% from 200 ms to 50 ms.", True),
        ("P95 latency fell to 50 ms.", "P95 latency fell 74% from 200 ms to 50 ms.", False),
        ("P95 latency fell to 50 ms.", "P95 upload latency fell 75% from 200 ms to 50 ms.", False),
        ("P95 latency fell to 50 ms.", "P95 latency rose 75% from 200 ms to 50 ms.", False),
        (
            "P95 latency fell to 50 ms.",
            "P95 latency fell from 200 ms to 50 ms, a 4-fold reduction.",
            True,
        ),
        (
            "P95 latency fell to 50 ms.",
            "P95 latency fell from 200 ms to 50 ms, a 5-fold reduction.",
            False,
        ),
        (
            "P95 latency fell to 50 ms.",
            "P95 latency fell from 200 ms to 50 ms, a 4-fold increase.",
            False,
        ),
        (
            "P95 latency fell to 50 ms.",
            "P95 latency fell 75% from 200 ms to 50 ms, a 4-fold reduction.",
            False,
        ),
        (
            "P95 latency fell to 50 ms.",
            "P95 latency fell 75% from 200 ms to 50 ms after 4 trials.",
            False,
        ),
        (
            "P95 latency fell to 50 ms.",
            "P95 latency fell from 0 ms to 50 ms, a 2-fold reduction.",
            False,
        ),
        (
            "Compressed video size rose by 4 MB.",
            "Video size (compressed) increased from 2 MB to 6 MB.",
            True,
        ),
        ("Video size rose by 4 MB.", "Video size (compressed) increased from 2 MB to 6 MB.", False),
        (
            "P95 latency fell by 1 second.",
            "P95 latency improved 33.3% from 3 seconds to 2 seconds.",
            True,
        ),
        (
            "P95 latency fell by 1 second.",
            "P95 latency improved 33.2% from 3 seconds to 2 seconds.",
            False,
        ),
    ],
)
def test_summary_arithmetic(claim, report, expected):
    assert check(claim, report)["bound"] is expected
