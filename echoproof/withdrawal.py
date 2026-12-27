"""Remove a source after planning. No model call, network, SDK trace or clock claims."""

from collections.abc import Callable
from typing import Any

from . import telemetry
from .evidence import SPECIAL, Archive, page_identity
from .ledger import Ledger
from .schema import Case, Result, Run


class _ReplayLedger(Ledger):
    """Reuse the real evidence checks, never mint spans for a hypothetical result."""

    def tool[T](
        self, name: str, ids: list[str], fn: Callable[[], T], describe: Callable[[T], str]
    ) -> T:
        return fn()


def _audit(case: Case, plan: dict[str, str], absent: frozenset[str]) -> Result:
    passages = [p for p in case.passages if p.id not in absent]
    if not passages:
        return Result(groups=[], opposing=[], unresolved=[], irrelevant=[], notes={})
    packet = case.model_copy(update={"passages": passages})
    projected = {pid: origin for pid, origin in plan.items() if pid not in absent}
    # Keep inbound links and nominated targets unchanged, even if they now dangle.
    # Losing access does not erase the registry of publishers known at planning time.
    archive = Archive(packet, _ReplayLedger())
    archive.publishers = {p.publisher for p in case.passages}
    result = archive._resolve("echoproof", projected)
    result.validate_coverage(set(projected))
    return result


def recheck(case: Case, plan: dict[str, str]) -> tuple[Result, list[tuple[list[str], Result]]]:
    """Group by document, not passage. A removed page can contain multiple measurements."""
    ids = {p.id for p in case.passages}
    if set(plan) != ids or set(plan.values()) - ids - SPECIAL:
        raise ValueError("A complete valid plan for the intact packet is required")
    pages: dict[str, list[str]] = {}
    for p in case.passages:
        page = page_identity(p.url)
        if not page:
            raise ValueError("Invalid source page")
        pages.setdefault(page, []).append(p.id)
    intact = _audit(case, plan, frozenset())
    return intact, [(ids, _audit(case, plan, frozenset(ids))) for ids in pages.values()]


def outcome(result: Result) -> dict[str, Any]:
    return {**result.model_dump(), "verdict": result.verdict}


def study(case: Case, run: Run, *, source_release: str) -> dict[str, Any]:
    """Recompute both sides under the current auditor, keeping the recorded answer immutable."""
    if (
        run.error
        or run.policy != "echoproof"
        or case.id != run.case_id
        or [p.id for p in case.passages] != run.order
    ):
        raise ValueError("The study requires an intact, matching EchoProof record")
    run.validate_coverage(set(run.order))
    intact, removals = recheck(case, run.proposals)
    return {
        "case_id": case.id,
        "claim": case.claim,
        "scope": case.scope,
        "passages": [p.model_dump() for p in case.passages],
        "source_trace_id": run.trace_id,
        "source_release": source_release,
        "auditor_release": telemetry.RELEASE,
        "proposals": dict(run.proposals),
        "intact": outcome(intact),
        "removals": [{"removed": ids, "result": outcome(answer)} for ids, answer in removals],
    }
