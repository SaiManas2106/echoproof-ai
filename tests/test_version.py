from echoproof import telemetry
from echoproof.model import Plan
from echoproof.runner import investigate
from echoproof.schema import Case, Policy, load_cases
from echoproof.scope import version_mismatch


def test_product_version_pairs_can_be_reversed_and_more_specific():
    claim = "Kit 4.1 reduced peak use compared with Kit 3.8"
    assert not version_mismatch(claim, "We ran Kit 3.8.2 and Kit 4.1.1")
    assert version_mismatch(claim, "We ran Kit 3.8.2 and Kit 4.10.1")
    assert not version_mismatch(claim, "Two trials on GPU 5 and GPU 6")


async def test_filter_mismatched_comparison_and_explicit_peak_disclaimer():
    async def wrong(case: Case, policy: Policy) -> Plan:
        return Plan(proposals={p.id: p.id for p in case.passages})

    result = await investigate(load_cases()["holdout-b"], planner=wrong)
    assert result.verdict == "unresolved"
    assert set(result.irrelevant) == {"p3", "p4"}
    assert set(result.unresolved) == {"p1", "p2"}
    event = telemetry.get_event(result.trace_id)
    assert event
    decision = next(s for s in event["spans"] if s["name"] == "resolve_origins")
    assert decision["attributes"]["echo.version_mismatch"] == 1
