"""Handwritten probes deliberately over-nominate every passage, without any real inference."""

import pytest
from pydantic import ValidationError

from echoproof import evidence, telemetry
from echoproof.model import Plan
from echoproof.runner import investigate
from echoproof.schema import Case, Policy, load_cases


async def nominate_all(case: Case, policy: Policy) -> Plan:
    return Plan(proposals={p.id: p.id for p in case.passages})


def packet() -> Case:
    case = load_cases()["independent"]
    case.passages.pop()
    return case


@pytest.mark.parametrize(
    "report",
    [
        "We measured throughput on a server for Nova 1 and Nova 2. A 25% change was measured.",
        "We measured a 25% throughput gain on a server going from Nova 2 to Nova 1.",
        "We measured 25% higher throughput in Vale 2 than Vale 1 on our server.",
        "We measured 25% higher throughput in Nova 1 than Nova 2 on our x86 server.",
        "We ran Nova 2 and Nova 1 on our server. We did not observe 25% higher throughput.",
        "We measured 25% less memory use on our server in Nova 2 versus Nova 1. Throughput was unchanged.",
        "We ran Nova 2 and Nova 1 on our server. A 25% throughput gain remains a projection.",
        "We compared servers for a planned test of Nova 2 versus Nova 1 with a 25% throughput target.",
        "We measured throughput on a server with Nova 2 and Nova 1. Memory rose 25% but throughput rose 5%.",
        "We measured 25% throughput gains in Nova 2 versus Nova 3 on our cluster.",
        "Our blog cites Dune Lab, which measured 25% higher throughput for Nova 2 than Nova 1 on a server.",
    ],
)
async def test_bad_self_nomination_never_makes_two_measurements(report: str):
    case = packet()
    case.passages[1].text = report
    run = await investigate(case, planner=nominate_all)
    assert run.verdict != "corroborated" and len(run.groups) == 1
    assert run.groups[0][0] == "p1"


@pytest.mark.parametrize(
    ("reported", "expected"),
    [
        ("20 seconds", "single"),
        ("90 ms", "single"),
        ("0.020 seconds", "corroborated"),
        ("20.00 ms", "corroborated"),
        ("120 ms", "single"),
    ],
)
async def test_exact_unit_and_magnitude(reported: str, expected: str):
    case = packet()
    case.claim = "Nova 2 had median latency of 20 ms."
    case.passages[0].text = "We measured median latency of 20 ms for Nova 2 on a cluster."
    case.passages[1].text = f"Our lab measured median latency of {reported} for Nova 2 on a server."
    assert (await investigate(case, planner=nominate_all)).verdict == expected


async def test_same_run_in_two_phrasings_does_not_count_twice():
    case = packet()
    primary, article = case.passages
    primary.text += " Run R17."
    article.publisher = primary.publisher
    article.url = primary.url + "#chart"
    article.text = "Our server in run R17 measured 25% higher throughput in Nova 2 than Nova 1."
    for order in [case.passages, case.passages[::-1]]:
        result = await investigate(
            case.model_copy(update={"passages": order}), planner=nominate_all
        )
        assert result.groups == [["p1", "p2"]]
    article.text = article.text.replace("R17", "R21")
    assert (await investigate(case, planner=nominate_all)).verdict == "corroborated"


async def test_competing_metrics_and_rumored_dissent():
    case = packet()
    doc = case.passages[1]
    doc.text = (
        "We ran Nova 2 and Nova 1 on our server. Memory use fell by 3% and throughput rose by 25%."
    )
    assert (await investigate(case, planner=nominate_all)).verdict == "corroborated"
    doc.text = (
        "Rumor has it that throughput in Nova 2 fell by 25% compared to Nova 1. No test was run."
    )
    result = await investigate(case, planner=nominate_all)
    assert result.verdict == "single" and result.unresolved == ["p2"]


async def test_compare_raw_rate_values_and_implicit_version():
    case = load_cases()["mixed"]
    case.passages[
        1
    ].text = "We measured throughput on a server with our photo set. Flux 4 processed 45 images per second versus 100 for Flux 3."
    run = await investigate(case, planner=nominate_all)
    assert run.verdict == "disputed" and "p2" in run.opposing
    case = load_cases()["python-exact"]
    case.passages[
        3
    ].text = "We measured a 25% average speedup for CPython 3.10 over 3.9 on our workload."
    assert (await investigate(case, planner=nominate_all)).verdict == "single"


async def test_measured_resolution_contains_the_real_checks(monkeypatch: pytest.MonkeyPatch):
    # A probe inside the scope check, compared with actual SDK timestamps.
    from time import perf_counter_ns

    calls = []
    check = evidence.scope_check

    def observed(case, doc):
        calls.append(perf_counter_ns())
        return check(case, doc)

    monkeypatch.setattr(evidence, "scope_check", observed)
    row = await investigate(packet(), planner=nominate_all)
    event = telemetry.get_event(row.trace_id)
    assert event and len(calls) == 2
    resolver = next(s for s in event["spans"] if s["name"] == "resolve_origins")
    assert resolver["end_timestamp"] - resolver["start_timestamp"] >= (calls[-1] - calls[0]) / 1e9
    children = [s for s in event["spans"] if s["name"] == "execute_tool inspect_methods"]
    assert children and all(
        resolver["start_timestamp"]
        <= s["start_timestamp"]
        <= s["end_timestamp"]
        <= resolver["end_timestamp"]
        for s in children
    )


async def test_counterexample_hidden_by_a_correct_verdict():
    case = load_cases()["holdout-c"]
    run = await investigate(case, planner=nominate_all)
    assert run.verdict == "disputed" and run.opposing == ["p1"]
    assert run.groups == [["p4", "p2"]] and run.irrelevant == ["p3"]


def test_blank_fields_are_not_evidence():
    case = packet().model_dump()
    for field in ("claim", "title"):
        with pytest.raises(ValidationError):
            Case.model_validate({**case, field: "   "})
    case["passages"][0]["text"] = "\t "
    with pytest.raises(ValidationError):
        Case.model_validate(case)


async def test_unrecognized_direction_abstains_and_duplicate_page_needs_a_distinct_run():
    case = packet()
    case.scope = "direction"
    case.claim = "Nova 2 measured throughput on two platforms."
    assert (await investigate(case, planner=nominate_all)).verdict == "unresolved"

    case = packet()
    first, other = case.passages
    first.text += " Trial N46."
    other.url = first.url + "#appendix"
    other.publisher = first.publisher
    assert (await investigate(case, planner=nominate_all)).verdict == "single"


async def test_scope_binds_metric_version_setting_and_workload_after_renaming():
    # A shorthand version is not a sample count, dataset or operating point.
    case = packet()
    case.claim = "Vireo CLI 5 lowered p95 read latency by 20% compared with version 4 on the Cypress workload at quality 60."
    valid = (
        "We measured 500 reads per version of Vireo CLI on Cypress at quality 60. "
        "The p95 read latency dropped 20% with version 5 versus 4."
    )
    case.passages[0].text = valid
    case.passages[1].text = valid.replace("500", "900")
    assert (await investigate(case, planner=nominate_all)).verdict == "corroborated"
    for old, new in (
        ("read latency", "write latency"),
        ("Vireo", "Plover"),
        ("Cypress", "Juniper"),
        ("60", "90"),
        ("versus 4", "versus 2"),
    ):
        case.passages[1].text = valid.replace(old, new)
        assert (await investigate(case, planner=nominate_all)).verdict == "single", old


@pytest.mark.parametrize(
    ("case_id", "finding"),
    [
        ("python-broad", "no average speedup"),
        ("python-broad", "no measurable speedup"),
        ("python-broad", "no overall speedup"),
        ("python-broad", "no performance gain"),
        ("python-broad", "neither a speedup nor a slowdown"),
        ("python-exact", "no average speedup of 25%"),
        ("python-exact", "no 25% average speedup"),
        ("python-exact", "not a 25% average speedup"),
        ("python-exact", "no measurable 25% average speedup"),
        ("python-exact", "no 25 percent average speedup"),
    ],
)
async def test_negated_result_is_not_independent_support(case_id: str, finding: str):
    # Synthetic variants. Keep the two links to the original measurement.
    case = load_cases()[case_id]
    case.passages[3].text = (
        "We ran fresh benchmarks on a Ryzen 9 server with GCC 12 and Ubuntu 22.10. "
        f"We measured {finding} for CPython 3.11 over 3.10 in these tests."
    )
    run = await investigate(case, planner=nominate_all)
    assert run.verdict == "single"
    assert run.groups == [["p1", "p2", "p3"]]
    assert run.unresolved == ["p4"]


@pytest.mark.parametrize(
    "finding",
    [
        "no 25% throughput gain",
        "no 25% increase in throughput",
        "no measurable 25% increase in throughput",
        "no throughput improvement of 25%",
        "no 25% higher throughput",
    ],
)
async def test_negated_throughput_claim_is_unresolved(finding: str):
    case = packet()
    case.passages[1].text = f"We measured {finding} for Nova 2 over Nova 1 on a server."
    run = await investigate(case, planner=nominate_all)
    assert run.verdict == "single" and run.groups == [["p1"]]
    assert run.unresolved == ["p2"]


@pytest.mark.parametrize(
    "report",
    [
        "We measured 25% higher throughput with no errors for Nova 2 over Nova 1 on a server.",
        "We ran Nova 2 and Nova 1 on a server with no retries. Throughput rose by 25%.",
        "We measured a 25% throughput gain for Nova 2 over Nova 1 on a server, not a simulator.",
        "We measured a 25% throughput gain for Nova 2 over Nova 1 on a server.",
    ],
)
async def test_unrelated_negation_does_not_veto_a_positive_measurement(report: str):
    case = packet()
    case.passages[1].text = report
    run = await investigate(case, planner=nominate_all)
    assert run.verdict == "corroborated" and run.groups == [["p1"], ["p2"]]
