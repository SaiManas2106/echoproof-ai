"""Verify a local browser response against its recorded SDK spans."""

from echoproof import telemetry
from echoproof.schema import MODEL, Case, Run
from echoproof.withdrawal import study
from tools.check_traces import require, verify


def verify_response(row: dict, event: dict, case: Case) -> None:
    """Verify the SDK ledger and independently reconstruct the optional UI analysis."""
    ledger = {k: v for k, v in row.items() if k != "withdrawal"}
    verify(ledger, event)
    run = Run.model_validate({k: v for k, v in ledger.items() if k != "verdict"})
    require(run.mode == "local" and not run.error, "Expected successful local inference")
    require(run.case_id == case.id and run.policy == "echoproof", "Unexpected live result")
    release = event["spans"][0]["attributes"]["sentry.release"]
    expected = study(case, run, source_release=release)
    # Historical Chrome recordings retain their original release. Recompute
    # all assignments and removals, allowing only the recorded version label.
    if release in {"echoproof@9", "echoproof@10", "echoproof@11", "echoproof@12"}:
        expected["auditor_release"] = release
    require(row.get("withdrawal") == expected, "Source removal does not match the live case")
    require(
        all(row.get(key) == value for key, value in expected["intact"].items()),
        "Recomputed decision differs from the original run",
    )


def verify_review(review: dict, case: Case, run_ids: set[str]) -> dict:
    """Tie the browser's wording comparison to a separate local extraction trace."""
    trace_id = review["trace_id"]
    require(review["case_id"] == case.id and trace_id not in run_ids, "Wrong review identity")
    event = telemetry.get_event(trace_id)
    if not event:
        raise RuntimeError("No matching review SDK record")
    spans = event["spans"]
    root = spans[0]["attributes"]
    require(
        root.get("echo.policy") == "review"
        and root.get("echo.mode") == "local"
        and root.get("echo.passages") == len(case.passages)
        and all(s["trace_id"] == trace_id and s["status"] == "ok" for s in spans),
        "Expected successful local review",
    )
    require(
        [s["name"] for s in spans[-4:]]
        == [
            "execute_tool index_sentences",
            f"chat {MODEL}",
            "execute_tool verify_excerpts",
            "compare_evidence",
        ],
        "Missing review steps",
    )
    chat = spans[-3]["attributes"]
    require(
        chat.get("echo.phase") == "extract"
        and chat.get("gen_ai.provider.name") == "ollama"
        and chat.get("gen_ai.response.model") == MODEL
        and chat.get("echo.selections") == len(case.passages),
        "Review model or selection count mismatch",
    )
    for key in ("input_tokens", "output_tokens"):
        require(
            type(review[key]) is int and chat.get("gen_ai.usage." + key) == review[key] > 0,
            "Review token count mismatch",
        )
    return event
