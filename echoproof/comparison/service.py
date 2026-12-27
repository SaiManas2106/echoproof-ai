"""Run one private comparison with a local SDK trace and no hosted option."""

import asyncio
from typing import Any

from .. import telemetry
from ..extract import sentences
from ..ledger import Ledger
from ..schema import Case
from .judge import resolve
from .reader import read


def steps(event: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"label": s["name"], "ms": round(1000 * (s["end_timestamp"] - s["start_timestamp"]), 3)}
        for s in event["spans"]
        if not s["is_segment"]
    ]


async def comparison(case: Case) -> dict[str, Any]:
    ledger = Ledger()
    ids = [p.id for p in case.passages]
    with telemetry.investigation("review", hosted=False) as root:
        root.set_data("echo.scope", case.scope)
        root.set_data("echo.passages", len(ids))
        root.set_data("echo.review_revision", 2)
        index = ledger.tool(
            "index_sentences", ids, lambda: sentences(case), lambda _: "Numbered literal sentences"
        )
        root.set_data("echo.sentences", sum(map(len, index.values())))
        async with asyncio.timeout(135):
            votes, usage = await read(case, index)
        result = ledger.tool(
            "verify_excerpts",
            ids,
            lambda: resolve(case, index, votes),
            lambda _: "Checked the source measurements",
        )
        with telemetry.decision_span("compare_evidence") as span:
            checks = result["checks"]
            for node in (root, span):
                node.set_data(
                    "echo.proposed_changes", sum(c["decision"] != c["rule"] for c in checks)
                )
                node.set_data(
                    "echo.held_back",
                    sum(
                        c["decision"] == "unresolved" and c["model"] in ("opposes", "supports")
                        for c in checks
                    ),
                )
                node.set_data("echo.supported", len(result["assisted"]["support"]))
                node.set_data("echo.opposing", len(result["assisted"]["opposing"]))
                node.set_data("echo.unresolved", sum(c["decision"] == "unresolved" for c in checks))
    event = telemetry.get_event(root.trace_id)
    if not event:
        raise ValueError("Missing local trace")
    return {
        "case_id": case.id,
        "trace_id": root.trace_id,
        "latency_ms": ledger.now(),
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "spans": steps(event),
        "readings": {k: v.model_dump() for k, v in votes.items()},
        **result,
    }
