"""The right amount and workload can still describe a different intervention."""

import json

import pytest

from echoproof import binding, telemetry
from echoproof.model import Plan
from echoproof.runner import investigate
from echoproof.schema import Case, Passage
from echoproof.withdrawal import _audit

CLAIM = "Gzip reduced file size by 68.11% on the Calculator workload."
TEXT = "We measured gzip on the Calculator workload. Gzip reduced file size by 68.11% in our packaging test."


def packet(claim=CLAIM, report=TEXT):
    return Case(
        id="guard",
        kind="synthetic",
        title="Compression budget",
        scope="exact",
        claim=claim,
        passages=[
            Passage(
                id="p1",
                url="https://evidence.invalid/sample",
                publisher="Bench",
                text=report,
                links=[],
            )
        ],
    )


@pytest.mark.parametrize(
    "old,new,tag",
    [
        ("Gzip", "Zstd", "intervention"),
        ("Gzip", "Parallel gzip", "intervention"),
        ("file size", "download duration", "metric"),
        ("file size", "median file size", "metric"),
        ("file size", "upload cost", "metric"),
    ],
)
async def test_wrong_binding_has_its_own_counter(old, new, tag):
    async def planner(case, policy):
        return Plan(proposals={"p1": "p1"})

    case = packet(CLAIM.replace(old, new))
    result = await investigate(case, planner=planner)
    assert result.verdict == "unresolved" and not result.groups
    event = telemetry.get_event(result.trace_id)
    assert event
    attrs = next(s["attributes"] for s in event["spans"] if s["name"] == "resolve_origins")
    assert attrs["echo.blocked_" + tag] == 1 and attrs["echo.rejected"] == 1
    assert attrs["echo.origins"] == 0 and new not in json.dumps(event)


@pytest.mark.parametrize(
    "verb,outcome",
    [
        ("reduced", "single"),
        ("lowered", "single"),
        ("cut", "single"),
        ("increased", "disputed"),
        ("raised", "disputed"),
        ("boosted", "disputed"),
    ],
)
def test_valid_equivalents_and_reversed_change(verb, outcome):
    case = packet(CLAIM.replace("reduced", verb))
    result = _audit(case, {"p1": "p1"}, frozenset())
    assert result.verdict == outcome


@pytest.mark.parametrize(
    "source",
    [
        "We measured Atlas but Birch cut queue depth by 16%.",
        "Atlas cut retries by 8%. Birch cut queue depth by 16%.",
        "Atlas cut retries by 16%.",
        "Atlas cut queue depth to 16%.",
        "Atlas cut queue depth by 16% to 32%.",
        "Atlas cut queue depth by 16% under a hypothetical load.",
        "Atlas cut queue depth by 16% and file size also fell.",
        "We never confirmed that Atlas cut queue depth by 16%.",
        "Atlas and Birch cut queue depth by 16%.",
        "We recorded a queue depth change of 16%.",
    ],
)
def test_do_not_join_context_across_claims(source):
    assert binding.mismatch("Atlas cut queue depth by 16%.", source)


@pytest.mark.parametrize(
    "source",
    [
        "Atlas lowered queue depth by 16 percent.",
        "We measured that Atlas cut the queue depth by 16%.",
        "In the trial, Atlas decreased queue depth by 16.0%.",
        "We ran two tests. The Atlas cut queue depth by 16% in the second test.",
    ],
)
def test_plain_active_clauses(source):
    assert binding.mismatch("Atlas cut queue depth by 16%.", source) is None


def test_mixed_magnitude_cannot_be_substituted():
    assert not _audit(packet(CLAIM.replace("68.11%", "67%")), {"p1": "p1"}, frozenset()).groups


def test_baseline_and_follow_up_are_separate():
    for proposal in ("unclear", "opposes", "irrelevant", "p1"):
        case = packet(CLAIM.replace("Gzip", "Storm"))
        assert not _audit(case, {"p1": proposal}, frozenset()).groups


@pytest.mark.parametrize(
    "change,expected",
    [
        ("reduced message count by 18%", "single"),
        ("increased message count by 18%", "disputed"),
        ("reduced payload volume by 18%", "unresolved"),
        ("reduced message count by 19%", "unresolved"),
    ],
)
def test_measured_change_in_a_with_clause(change, expected):
    report = "We measured message count on the Delta workload. With coalescing, message count fell by 18%."
    case = packet(f"Coalescing {change} on the Delta workload.", report)
    assert _audit(case, {"p1": "p1"}, frozenset()).verdict == expected


@pytest.mark.parametrize(
    "line",
    [
        "With pooling, queue time rose by 8%.",
        "Using pooling, the queue time increased by 8 percent.",
        "With the pooling, queue time grew by 8%.",
        "In our test, with pooling, queue time rose by 8%.",
    ],
)
def test_fronted_interventions_on_either_side(line):
    claim = "Pooling increased queue time by 8%."
    assert binding.mismatch(claim, line) is None
    assert binding.mismatch(line, claim) is None
    assert binding.mismatch(line, claim.replace("Pooling", "Sharding")) == "intervention"
    assert binding.mismatch(line, claim.replace("queue time", "service time")) == "metric"


@pytest.mark.parametrize(
    "line",
    [
        "Without pooling, queue time fell by 8%.",
        "With pooling and sharding, queue time fell by 8%.",
        "With pooling, queue time fell by 8% to 11%.",
        "With pooling, queue time fell to 8%.",
        "With pooling, queue time never fell by 8%.",
        "With pooling, queue time fell by 8 percentage points.",
        "With pooling, queue time fell by 8% in an estimated run.",
        "With pooling, queue time fell by 8% on A but rose on B.",
        "With pooling, service time fell by 8%.",
        "Using caching, queue time fell by 8%.",
        "With pooling, queue time fell by 8% on average.",
        "Pooling ran. Queue time fell by 8%.",
        "With pooling, queue time fell by 8%. Caching saved 7%.",
    ],
)
def test_fronted_changes_do_not_borrow_qualifications(line):
    assert binding.mismatch("Pooling reduced queue time by 8%.", line)


async def test_fronted_assignment_reaches_the_trace():
    async def planner(case, policy):
        return Plan(proposals={"p1": "p1"})

    result = await investigate(
        packet(
            "Buffering reduced queue time by 14% on the Lake workload.",
            "We measured queue time on the Lake workload. With pooling, queue time fell by 14%.",
        ),
        planner=planner,
    )
    assert result.verdict == "unresolved" and not result.groups
    event = telemetry.get_event(result.trace_id)
    assert event
    spans = event["spans"]
    assert spans[0]["attributes"]["sentry.release"] == "echoproof@24"
    attrs = next(s["attributes"] for s in spans if s["name"] == "resolve_origins")
    assert attrs["echo.blocked_intervention"] == 1
    assert "Buffering" not in json.dumps(event)


@pytest.mark.parametrize("word", ["declined", "shrank", "fell"])
@pytest.mark.parametrize("unit", ["%", " percent", " PERCENT"])
@pytest.mark.parametrize(
    "change,expected",
    [
        ("reduced object size by 12%", "single"),
        ("increased object size by 12%", "disputed"),
        ("reduced object size by 13%", "unresolved"),
        ("reduced download time by 12%", "unresolved"),
    ],
)
def test_result_detection_is_consistent_across_percent_spellings(word, unit, change, expected):
    report = f"We measured object size on the Orion workload. With packing, object size {word} by 12{unit}."
    case = packet(f"Packing {change} on the Orion workload.", report)
    assert _audit(case, {"p1": "p1"}, frozenset()).verdict == expected


@pytest.mark.parametrize(
    "line",
    [
        "The queue time rose by 8% with pooling.",
        "Queue time grew by 8 percent using pooling.",
        "In our test, the queue time increased by 8% with the pooling.",
        "The queue time rose by 8% with pooling on the Delta workload.",
    ],
)
def test_method_follows_the_percentage(line):
    claim = "Pooling increased queue time by 8%."
    assert binding.mismatch(claim, line) is None
    assert binding.mismatch(line, claim) is None
    report = f"We measured queue time on the Delta workload. {line}"
    for text, expected in [
        ("Pooling increased queue time by 8% on the Delta workload.", "single"),
        ("Pooling reduced queue time by 8% on the Delta workload.", "disputed"),
        ("Pooling increased queue time by 8% on the Theta workload.", "unresolved"),
        ("Caching increased queue time by 8% on the Delta workload.", "unresolved"),
    ]:
        assert _audit(packet(text, report), {"p1": "p1"}, frozenset()).verdict == expected


@pytest.mark.parametrize(
    "line",
    [
        "Queue time rose by 8% without pooling.",
        "Queue time rose by 8% with pooling and caching.",
        "Queue time did not rise by 8% with pooling.",
        "Queue time rose by 8% with pooling disabled.",
        "Queue time rose by 8% with pooling on average.",
        "Queue time rose by 8 percent points with pooling.",
        "Queue time rose to 8% with pooling.",
        "Queue time rose by 8% with pooling but results were withdrawn.",
        "Queue time rose by 8% with pooling. Workers rose by 7%.",
        "Queue time rose by 8% with pooling. Queue time fell by 8% with pooling.",
        "Queue time rose by 8% with pooling. Queue time rose by 9 percent with pooling.",
        "Queue time rose by 8% with pooling. The run was repeated with a 10% decrease.",
        "Queue time rose by 8%. With pooling, we measured throughput.",
        "Queue time rose by 8% with projected pooling.",
        "Queue time rose by 8% using connection pooling.",
        "With queue time, pooling rose by 8%.",
        "Queue time rose by 8% with pooling on a future trial.",
    ],
)
def test_no_unsafe_suffix_match(line):
    claim = "Pooling increased queue time by 8%."
    assert binding.mismatch(claim, line)
    report = "We measured queue time on the Delta workload. " + line
    case = packet(claim[:-1] + " on the Delta workload.", report)
    assert _audit(case, {"p1": "p1"}, frozenset()).verdict == "unresolved"


async def test_suffix_rejection_recorded_without_passage():
    async def planner(case, policy):
        return Plan(proposals={"p1": "p1"})

    result = await investigate(
        packet(
            "Buffering reduced queue time by 14% on the Valley workload.",
            "We measured queue time on the Valley workload. Queue time fell by 14% with connection pooling.",
        ),
        planner=planner,
    )
    assert result.verdict == "unresolved"
    event = telemetry.get_event(result.trace_id)
    assert event
    spans = event["spans"]
    assert spans[0]["attributes"]["sentry.release"] == "echoproof@24"
    attrs = next(s["attributes"] for s in spans if s["name"] == "resolve_origins")
    assert attrs["echo.blocked_intervention"] == 1
    assert "connection pooling" not in json.dumps(event)
