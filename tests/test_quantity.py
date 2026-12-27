import pytest

from echoproof.quantity import filter_vote, read


@pytest.mark.parametrize(
    "claim,result",
    [
        ("Latency fell to 13 ms.", "consistent"),
        ("Latency fell by 13 ms.", "conflict"),
        ("Latency fell by 0.007 seconds.", "consistent"),
        ("Latency rose to 13 ms.", "conflict"),
        ("Latency fell to 0.012 seconds.", "conflict"),
        ("Latency fell by 7 MB.", "skip"),
        ("Latency fell by about 7 ms.", "skip"),
        ("Latency fell by 7%.", "skip"),
        ("Latency did not drop to 13 ms.", "skip"),
        ("Latency fell by 7 ms per request.", "skip"),
    ],
)
def test_one_way(claim, result):
    evidence = "Latency went from 20ms to 13 ms."
    assert read(claim, evidence).result == result
    assert filter_vote(claim, evidence, False) is False
    assert filter_vote(claim, evidence, True) == (result != "conflict")


@pytest.mark.parametrize(
    "text",
    [
        "Reduced from 80 ms to 75 ms and then to 63 ms.",
        "More than doubled from 1 ms to 5 ms.",
        "Latency fell from 30 to 20 ms.",
        "Latency went from 5 MB to 2 ms.",
        "Latency from 7 ms to ~5 ms.",
        "Latency fell from 7 ms to 5 ms/transaction.",
        "Latency fell from 7 ms to 5 ms and cost went from 7 MB to 5 MB.",
    ],
)
def test_skip(text):
    assert read("Latency fell to 5 ms.", text).result == "skip"


def test_byte_semantics():
    assert (
        read("Size dropped by 1.8 MiB.", "Size fell from 3.4 MiB to 1.6MiB.").result == "consistent"
    )
    assert (
        read("Size dropped by 1.6 MiB.", "Size fell from 3.4 MiB to 1.6MiB.").result == "conflict"
    )
    assert read("Size rose by 1 MB.", "It went from 1 MiB to 2 MiB.").result == "conflict"
    assert read("Size rose by 1 MiB.", "It went from 1024 KiB to 2 MiB.").result == "consistent"


def test_equal_end_and_change():
    assert read("Size dropped by 2 MB.", "It went from 4 MB to 2 MB.").result == "consistent"
    assert read("Size dropped to 2 MB.", "It went from 4 MB to 2 MB.").result == "consistent"
