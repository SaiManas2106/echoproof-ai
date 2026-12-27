import asyncio
from collections.abc import Awaitable, Callable

import httpx

from . import telemetry
from .evidence import Archive, page_identity
from .ledger import Ledger
from .model import InvalidOutput, Plan, propose
from .schema import MODEL, Case, Policy, Result, Run

Planner = Callable[[Case, Policy], Awaitable[Plan]]


async def investigate(
    case: Case,
    policy: Policy = "echoproof",
    *,
    trial: int = 1,
    planner: Planner = propose,
    hosted: bool = False,
) -> Run:
    """One bounded investigation. No source, step or plan is shared between calls."""
    ledger = Ledger()
    archive = Archive(case, ledger)
    proposals: dict[str, str] = {}
    error = None
    usage: dict[str, int | None] = {"input_tokens": None, "output_tokens": None}
    with telemetry.investigation(policy, hosted=hosted) as root:
        packet = archive.search()
        ids = [p.id for p in packet]
        root.set_data("echo.scope", case.scope)
        root.set_data("echo.documents", len({page_identity(p.url) for p in packet}))
        root.set_data("echo.passages", len(ids))
        if policy != "links":
            at = ledger.now()
            try:
                async with asyncio.timeout(95):
                    plan = await planner(case.model_copy(update={"passages": packet}), policy)
                usage = {"input_tokens": plan.input_tokens, "output_tokens": plan.output_tokens}
                if set(plan.proposals) != set(ids) or set(plan.proposals.values()) - set(ids) - {
                    "opposes",
                    "irrelevant",
                    "unclear",
                }:
                    raise InvalidOutput(usage)
                proposals = plan.proposals
            except InvalidOutput as exc:
                error = "invalid_plan"
                usage.update(exc.usage)
            except (ValueError, httpx.HTTPError, TimeoutError) as exc:
                error = (
                    "timeout"
                    if isinstance(exc, (TimeoutError, httpx.TimeoutException))
                    else "model_unavailable"
                )
            assignments = ", ".join(f"{p} → {v}" for p, v in proposals.items())
            ledger.record(
                "chat " + MODEL,
                "model",
                ids,
                at,
                ("Proposed " + assignments) if not error else f"Plan rejected ({error}).",
                **usage,
            )
        if error:
            root.set_status("error")
            root.set_data("echo.invalid", 1)
            root.set_data("error.type", error)
            result = Result(
                groups=[],
                unresolved=ids,
                opposing=[],
                irrelevant=[],
                notes={i: "The model did not produce a valid plan." for i in ids},
            )
        else:
            result = archive.resolve(policy, proposals)
        at = ledger.now()
        with telemetry.decision_span("validate_claim") as span:
            result.validate_coverage(set(ids))
            for node in (root, span):
                node.set_data("echo.verdict", result.verdict)
                node.set_data("echo.origins", len(result.groups))
                node.set_data("echo.opposing", len(result.opposing))
                node.set_data("echo.unresolved", len(result.unresolved))
                node.set_data("echo.cited", sum(len(g) - 1 for g in result.groups))
        ledger.record(
            "validate_claim",
            "decision",
            ids,
            at,
            f"Supporting origins: {len(result.groups)}. Opposing: {len(result.opposing)}. Unresolved: {len(result.unresolved)}.",
        )
        return Run(
            **result.model_dump(),
            case_id=case.id,
            policy=policy,
            trial=trial,
            trace_id=root.trace_id,
            latency_ms=ledger.now(),
            steps=ledger.steps,
            mode="hosted" if hosted else "local",
            model=None if policy == "links" else MODEL,
            error=error,
            order=ids,
            proposals=proposals,
            input_tokens=usage["input_tokens"],
            output_tokens=usage["output_tokens"],
        )
