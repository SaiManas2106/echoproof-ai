"""Offline behavioral checks. Plans below are adversarial fixtures, never benchmark rows."""

import asyncio

import httpx
import pytest
from pydantic import ValidationError

from echoproof import telemetry
from echoproof.model import InvalidOutput, Plan, decode
from echoproof.runner import investigate
from echoproof.schema import Case, Policy, load_cases


async def independent(case: Case, policy: Policy) -> Plan:
    """Deliberately assume that every article ran its own benchmark."""
    await asyncio.sleep(0)
    return Plan(proposals={p.id: p.id for p in case.passages})


async def test_same_material_different_question() -> None:
    packets = load_cases()
    a, b = packets["python-exact"], packets["python-broad"]
    assert a.passages == b.passages
    narrow, broad = await asyncio.gather(
        investigate(a, planner=independent), investigate(b, planner=independent)
    )
    assert narrow.verdict == "single"
    assert narrow.groups == [["p1", "p2", "p3"]] and narrow.irrelevant == ["p4"]
    assert broad.verdict == "corroborated"
    assert broad.groups == [*narrow.groups, ["p4"]]
    assert narrow.trace_id != broad.trace_id
    for row in (narrow, broad):
        event = telemetry.get_event(row.trace_id)
        assert event is not None
        root = event["spans"][0]
        assert root["attributes"]["echo.verdict"] == row.verdict
        assert root["attributes"]["echo.origins"] == len(row.groups)
        assert all(span["trace_id"] == row.trace_id for span in event["spans"])


async def test_same_metric_wrong_quantity() -> None:
    packet = load_cases()["python"]
    packet.passages[0].text = packet.passages[0].text.replace("25%", "125%")
    row = await investigate(packet, planner=independent)
    assert row.irrelevant == ["p1"]
    assert set(row.unresolved) == {"p2", "p3"}
    assert row.verdict == "unresolved"


async def test_unlinked_reference_must_match_the_nominated_run() -> None:
    packet = load_cases()["plain-chain"]

    def nominate(pid: str):
        async def plan(case: Case, policy: Policy) -> Plan:
            return Plan(proposals={"p1": "p1", "p2": "p1", "p3": pid, "p4": "p4"})

        return plan

    right = await investigate(packet, planner=nominate("p1"))
    assert right.groups == [["p1", "p2", "p3"], ["p4"]]
    wrong = await investigate(packet, planner=nominate("p4"))
    assert wrong.unresolved == ["p3"]
    packet.passages[2].text = packet.passages[2].text.replace("R17", "")
    ambiguous = await investigate(packet, planner=nominate("p1"))
    assert ambiguous.unresolved == ["p3"]


async def test_independent_test_inside_citing_article() -> None:
    packet = load_cases()["replication"]

    async def no_inference(case: Case, policy: Policy) -> Plan:
        raise AssertionError("The links comparator must skip inference")

    links = await investigate(packet, "links", planner=no_inference)
    assert links.model is None and not any(s.kind == "model" for s in links.steps)
    assert links.groups == [["p1", "p2", "p3"]]
    audit = await investigate(packet, planner=independent)
    assert audit.groups == [["p1"], ["p2", "p3"]]


async def test_model_only_baselines_do_not_receive_audit_corrections() -> None:
    packet = load_cases()["python"]
    for policy in ("conventional", "prompted"):
        row = await investigate(packet, policy, planner=independent)
        assert row.groups == [["p1"], ["p2"], ["p3"]]
    audit = await investigate(packet, planner=independent)
    assert audit.groups == [["p1", "p2", "p3"]]


async def test_missing_and_circular_sources_cannot_corroborate() -> None:
    cases = load_cases()
    missing, cycle = cases["missing"], cases["cycle"]
    for packet in (missing, cycle):
        result = await investigate(packet, planner=independent)
        assert result.groups == []
        assert set(result.unresolved) == {p.id for p in packet.passages}
        assert result.verdict == "unresolved"
        assert len([s for s in result.steps if s.name == "follow_reference"]) <= len(
            packet.passages
        )
    broken = cases["python"]
    broken.passages[1].links.append("p99")
    result = await investigate(broken, planner=independent)
    assert result.unresolved == ["p2"] and result.groups == [["p1", "p3"]]


async def test_dispute_takes_priority() -> None:
    result = await investigate(load_cases()["conflict"], planner=independent)
    assert result.groups == [["p3", "p1"]] and result.opposing == ["p2"]
    assert result.verdict == "disputed"


async def test_model_arguments_drive_actions_without_duplicate_reads() -> None:
    async def shared(case: Case, policy: Policy) -> Plan:
        return Plan(proposals={p.id: "p1" for p in case.passages})

    result = await investigate(load_cases()["python"], planner=shared)
    assert any(step.name == "find_replication" for step in result.steps)
    reads = [step.ids[0] for step in result.steps if step.name == "inspect_methods"]
    assert reads.count("p1") == 1
    result.groups[0].append("p2")
    with pytest.raises(ValueError):
        result.validate_coverage(set(result.order))


async def test_plan_failures_do_not_create_evidence_or_usage() -> None:
    async def injected(case: Case, policy: Policy) -> Plan:
        return Plan(proposals={p.id: "p99" for p in case.passages}, input_tokens=27)

    async def timeout(case: Case, policy: Policy) -> Plan:
        raise httpx.ReadTimeout("transport failed")

    case = load_cases()["python"]
    a, b = await asyncio.gather(
        investigate(case, planner=injected), investigate(case, planner=timeout)
    )
    assert a.error == "invalid_plan" and a.input_tokens == 27
    assert b.error == "timeout" and b.input_tokens is None
    for row in (a, b):
        assert row.groups == [] and row.unresolved == row.order
        assert row.output_tokens is None
        assert all("p99" not in step.ids for step in row.steps)


def test_duplicate_ids_and_model_key_tampering() -> None:
    packet = load_cases()["python"].model_dump()
    packet["passages"][1]["id"] = "p1"
    with pytest.raises(ValidationError):
        Case.model_validate(packet)
    for invalid in (
        '{"p1":"opposes","p1":"p1"}',
        '{"p1":"p2"}',
        '{"p1":"p1","missing":"p1"}',
        '{"p1":["p1"]}',
        "{}",
    ):
        with pytest.raises(InvalidOutput):
            decode(invalid, ["p1"], {})
