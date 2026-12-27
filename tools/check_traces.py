"""Check the SDK's sanitized records against the independent application ledger."""

import argparse
import json
from collections import Counter
from math import isfinite
from pathlib import Path
from typing import Any

from echoproof import telemetry
from echoproof.evidence import page_identity
from echoproof.schema import MODEL, Run

_REPAIRS = {"echoproof@9", "echoproof@13", "echoproof@14", "echoproof@15", telemetry.RELEASE}
_ATTRIBUTION = {"echoproof@5", "echoproof@6", "echoproof@7", "echoproof@8", *_REPAIRS}
_FULL_AUDIT = {"echoproof@3", "echoproof@4", *_ATTRIBUTION}


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def _verify_timing(run: Run, root: dict, children: list[dict]) -> None:
    """Find one clock offset that puts SDK work inside its enclosing ledger steps."""
    require(isfinite(run.latency_ms) and run.latency_ms >= 0, "Invalid run latency")
    require(len(children) == len(run.steps) > 0, "Ledger length mismatch")
    start = root["start_timestamp"]
    root_ms = (root["end_timestamp"] - start) * 1000
    # The ledger starts before configuring Sentry (potentially cold). The SDK root
    # starts before the first step and closes after answer assembly. The ledger
    # records its latency just before constructing Run. Across 255 saved records
    # the largest root overhang was 4.183 ms in v1, 0.285 ms in v2. Flag longer
    # assembly pauses for inspection rather than silently stretching the budget.
    require(root_ms <= run.latency_ms + 5.0, "SDK root exceeds recorded latency")
    for step in run.steps:
        require(
            all(isfinite(x) and x >= 0 for x in (step.start_ms, step.duration_ms)),
            "Invalid ledger interval",
        )
        end = step.start_ms + step.duration_ms
        # start_ms and duration_ms round separately to four places.
        require(end <= run.latency_ms + 0.0002, "Ledger step outside run latency")
    earliest = max(0.0, run.latency_ms - root_ms)
    latest = min(s.start_ms for s in run.steps)
    for step, span in zip(sorted(run.steps, key=lambda s: s.start_ms), children, strict=True):
        end = step.start_ms + step.duration_ms
        name = f"execute_tool {step.name}" if step.kind == "tool" else step.name
        require(span["name"] == name, "SDK and ledger time order disagree")
        # A step starts before its SDK span and ends after the span. Intersect
        # every such bound rather than assigning a separate offset to each call.
        earliest = max(earliest, step.start_ms - (span["start_timestamp"] - start) * 1000)
        latest = min(latest, end - (span["end_timestamp"] - start) * 1000)
    # v1 sampled UTC separately per span (largest measured gap 1.279 ms).
    # Shared-clock captures only need rounding tolerance for epoch floats.
    tolerance = 1.5 if root["attributes"]["sentry.release"] == "echoproof@1" else 0.001
    require(earliest <= latest + tolerance, "SDK timing disagrees with ledger or latency")


def _verify_audit_window(children: list[dict], audit: dict, validator: dict) -> None:
    # Older captures only timed the summary. Starting with v3 the entire
    # resolver is timed, including its work by tools parented to the agent.
    require(audit["end_timestamp"] <= validator["start_timestamp"], "Audit ended late")
    for child in children:
        op = child["attributes"]["sentry.op"]
        if child["name"] == "execute_tool search_passages" or op == "gen_ai.chat":
            require(child["end_timestamp"] <= audit["start_timestamp"], "Audit started early")
        elif op == "gen_ai.execute_tool":
            require(not overrun(audit, child), "Tool outside audit window")


def _verify_decisions(run: Run, attrs: dict, children: list[dict], *, strict: bool) -> None:
    decisions = [s for s in children if s["attributes"]["sentry.op"] == "echo.decision"]
    resolving = run.policy in ("echoproof", "links") and not run.error
    names = ["resolve_origins", "validate_claim"] if resolving else ["validate_claim"]
    require([d["name"] for d in decisions] == names, "Missing or unexpected decision")
    require([s.name for s in run.steps if s.kind == "decision"] == names, "Ledger decision drift")
    cited = sum(len(g) - 1 for g in run.groups)
    outcome = {
        "echo.origins": len(run.groups),
        "echo.verdict": run.verdict,
        "echo.cited": cited,
        "echo.opposing": len(run.opposing),
        "echo.unresolved": len(run.unresolved),
    }
    for node in (attrs, decisions[-1]["attributes"]):
        require(outcome.items() <= node.items(), "Final decision drift")
    if resolving:
        resolution = decisions[0]["attributes"]
        # Reconstruct the final assignment of every passage independently of the SDK.
        labels = {p: g[0] for g in run.groups for p in g}
        labels.update(dict.fromkeys(run.unresolved, "unclear"))
        labels.update(dict.fromkeys(run.opposing, "opposes"))
        labels.update(dict.fromkeys(run.irrelevant, "irrelevant"))
        changed = sum(labels[k] != v for k, v in run.proposals.items())
        follows = sum(s.name == "follow_reference" for s in run.steps if s.kind == "tool")
        require(
            resolution.get("echo.origins") == len(run.groups)
            and resolution.get("echo.references") == follows
            and resolution.get("echo.rejected") == changed,
            "Resolution counters disagree with the ledger",
        )
        if attrs.get("sentry.release") in _FULL_AUDIT:
            require(resolution.get("echo.phase") == "audit", "Wrong resolver phase")
            if strict:
                _verify_audit_window(children, decisions[0], decisions[1])
            if run.policy == "echoproof":
                recovered = any(run.proposals[g[0]] not in run.order for g in run.groups)
                require(
                    resolution.get("echo.scope_excluded") == len(run.irrelevant)
                    and resolution.get("echo.ambiguous") == len(run.unresolved)
                    and resolution.get("echo.recovered") == int(recovered)
                    and "echo.version_mismatch" in resolution
                    and resolution["echo.version_mismatch"] <= len(run.irrelevant)
                    and "echo.merged" in resolution
                    and resolution["echo.merged"] <= len(run.order),
                    "Audit outcome mismatch",
                )
                if attrs["sentry.release"] in _ATTRIBUTION:
                    reads = sum(s.name == "read_passage" for s in run.steps if s.kind == "tool")
                    require(
                        resolution.get("echo.text_checks") == reads
                        and 0 <= resolution.get("echo.text_matches", -1) <= min(reads, cited)
                        and 0 <= resolution.get("echo.foreign_reports", -1) <= len(run.order),
                        "Attribution counters disagree with the ledger",
                    )
                if attrs["sentry.release"] in (
                    "echoproof@13",
                    "echoproof@14",
                    "echoproof@15",
                    telemetry.RELEASE,
                ):
                    for status in ("confirmed", "mismatch", "unverified"):
                        require(
                            resolution.get(f"echo.setting_{status}")
                            == sum(
                                note.startswith(f"Setting {status}. ")
                                for note in run.notes.values()
                            ),
                            "Setting evidence differs from the ledger",
                        )
                if attrs["sentry.release"] in _REPAIRS:
                    require(
                        resolution.get("echo.repaired_methods")
                        == sum(run.proposals[g[0]] not in run.order for g in run.groups)
                        and 0
                        <= resolution.get("echo.repaired_references", -1)
                        <= resolution["echo.text_matches"],
                        "Unverified attribution repair counters",
                    )


def _verify_model(run: Run, models: list[dict]) -> None:
    calls = [s for s in run.steps if s.kind == "model"]
    require(len(models) == len(calls) == int(run.policy != "links"), "Model count")
    if not models:
        require(run.model is run.input_tokens is run.output_tokens is None, "Phantom model usage")
        require(not run.proposals and not run.error, "Unexpected model result")
        return
    chat, call = models[0], calls[0]
    attrs = chat["attributes"]
    require(
        attrs.get("gen_ai.provider.name") == "ollama"
        and attrs.get("gen_ai.request.model") == run.model == MODEL
        and attrs.get("echo.phase") == "plan"
        and chat["name"] == call.name == f"chat {MODEL}",
        "Model identity drift",
    )
    for key in ("input_tokens", "output_tokens"):
        require(
            attrs.get("gen_ai.usage." + key) == getattr(call, key) == getattr(run, key),
            "Inconsistent model usage",
        )
    if run.error:
        require(not run.proposals and run.unresolved == run.order, "Unsafe failed model decision")
    else:
        proposals = run.proposals
        require(set(proposals) == set(run.order), "Incomplete proposals")
        allowed = {*run.order, "opposes", "irrelevant", "unclear"}
        require(set(proposals.values()) <= allowed, "Invalid proposed origin")
        require(
            attrs.get("gen_ai.response.model") == run.model
            and attrs.get("echo.measured") == sum(k == v for k, v in proposals.items())
            and attrs.get("echo.unresolved") == list(proposals.values()).count("unclear")
            and attrs.get("echo.opposing") == list(proposals.values()).count("opposes"),
            "Proposal mismatch",
        )


def verify(row: dict[str, Any], event: dict[str, Any], *, strict: bool = True) -> None:
    """Compare the actual SDK data with the application ledger, without claiming receipt."""
    run = Run.model_validate({k: v for k, v in row.items() if k != "verdict"})
    run.validate_coverage(set(run.order))
    require(run.verdict == row["verdict"], "Ledger verdict drift")
    require(len(set(run.order)) == len(run.order), "Duplicate passage")
    require(all(set(s.ids) <= set(run.order) for s in run.steps), "Unexpected passage in ledger")
    spans = event["spans"]
    require(bool(spans) and event["trace_id"] == run.trace_id, "Wrong trace")
    root, *children = spans
    attrs = root["attributes"]
    # A legacy flag must never disable the new shared-clock invariants.
    strict = strict or attrs.get("sentry.release") != "echoproof@1"
    require(
        attrs.get("sentry.release") in {"echoproof@1", "echoproof@2", *_FULL_AUDIT},
        "Unknown release",
    )
    if attrs.get("sentry.release") in _ATTRIBUTION:
        require(attrs.get("echo.mode") == run.mode, "Trace mode drift")
    require(
        root["is_segment"]
        and "parent_span_id" not in root
        and root["name"] == "invoke_agent EchoProof"
        and attrs.get("sentry.op") == "gen_ai.invoke_agent",
        "Invalid agent root",
    )
    require(
        attrs.get("echo.policy") == run.policy
        and attrs.get("echo.scope") in ("exact", "direction")
        and attrs.get("echo.passages") == len(run.order),
        "Policy or packet drift",
    )
    require(len({s["span_id"] for s in spans}) == len(spans), "Duplicate span")
    require(
        all(s.get("parent_span_id") == root["span_id"] and not s["is_segment"] for s in children),
        "Orphan",
    )
    for s in spans:
        require(s["trace_id"] == run.trace_id, "Mixed trace")
        require(
            all(
                type(s[k]) in (float, int) and isfinite(s[k])
                for k in ("start_timestamp", "end_timestamp")
            )
            and 0 <= s["start_timestamp"] <= s["end_timestamp"],
            "Invalid SDK interval",
        )
        if strict:
            require(not overrun(root, s), "Span outside parent")
        data = s["attributes"]
        require(
            not s.keys() - telemetry._FIELDS
            and s["name"] in telemetry._NAMES
            and all(telemetry._permitted(k, v) for k, v in data.items()),
            "Disallowed span field or attribute",
        )
        require(data.get("sentry.segment.id") == root["span_id"], "Wrong segment")
        require(data.get("sentry.release") == attrs["sentry.release"], "Wrong release")
        op = data.get("sentry.op")
        if op != "echo.decision":
            require(
                op == "gen_ai." + data.get("gen_ai.operation.name", "")
                and data.get("gen_ai.agent.name") == "EchoProof"
                and (s is root or op in ("gen_ai.chat", "gen_ai.execute_tool")),
                "Incorrect operation metadata",
            )
        failed = bool(run.error) and (s is root or op == "gen_ai.chat")
        require(s["status"] == ("error" if failed else "ok"), "Unexpected SDK status")
        if failed and data.get("sentry.release") in _FULL_AUDIT:
            require("error.type" in data, "Missing error type")
            if s is root:
                require(data["error.type"] == run.error, "Wrong error type")
        if not failed:
            require("error.type" not in data, "Spurious error type")

    tools: Counter[tuple[str, int]] = Counter()
    models = []
    for span in children:
        a = span["attributes"]
        if a["sentry.op"] == "gen_ai.execute_tool":
            require(
                span["name"] == f"execute_tool {a.get('gen_ai.tool.name')}"
                and "echo.passages" in a,
                "Tool identity drift",
            )
            tools[a["gen_ai.tool.name"], a["echo.passages"]] += 1
        elif a["sentry.op"] == "gen_ai.chat":
            models.append(span)
    expected = Counter((s.name, len(s.ids)) for s in run.steps if s.kind == "tool")
    require(tools == expected, "Tool count or argument count")
    _verify_model(run, models)
    _verify_decisions(run, attrs, children, strict=strict)
    _verify_timing(run, root, children)


def overrun(root: dict, child: dict) -> float:
    return max(
        0.0,
        root["start_timestamp"] - child["start_timestamp"],
        child["end_timestamp"] - root["end_timestamp"],
    )


def check(out: Path, strict: bool = True) -> dict:
    rows = json.loads((out / "runs.json").read_bytes())
    events = json.loads((out / "traces.json").read_bytes())
    index = {t["trace_id"]: t for t in events}
    require(
        len(index) == len(events) == len(rows) == len({r["trace_id"] for r in rows}),
        "Duplicate or missing event",
    )
    require(set(index) == {r["trace_id"] for r in rows}, "Trace ID mismatch")
    replay = json.loads((out / "replay.json").read_bytes())
    packets = {p["id"]: p for p in replay["cases"]}
    require(
        len(packets) == len(replay["cases"]) and set(packets) == {r["case_id"] for r in rows},
        "Missing or duplicate replay case",
    )
    for row in rows:
        event = index[row["trace_id"]]
        verify(row, event, strict=strict)
        packet = packets[row["case_id"]]
        attrs = event["spans"][0]["attributes"]
        require(attrs["echo.scope"] == packet["scope"], "Replay scope mismatch")
        documents = {p["url"] for p in packet["passages"]}
        if attrs["sentry.release"] in _REPAIRS:
            documents = {page_identity(url) for url in documents}
        require(attrs.get("echo.documents") == len(documents), "Document count drift")
        require(set(row["order"]) == {p["id"] for p in packet["passages"]}, "Packet ID drift")
    drifts = [overrun(e["spans"][0], s) for e in events for s in e["spans"][1:]]
    require(replay["runs"] == [r for r in rows if r["trial"] == 1], "Replay must match first round")
    counts = Counter(s["attributes"]["sentry.op"] for e in events for s in e["spans"])
    return {
        "span_counts": dict(counts),
        "out_of_bounds": sum(x > 0 for x in drifts),
        "max_overrun_ms": round(max(drifts, default=0) * 1000, 6),
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("folder", nargs="?", type=Path, default=Path("runs/benchmark"))
    cli.add_argument(
        "--historical",
        action="store_true",
        help="Report clock overruns in pre-fix data while keeping all other checks strict",
    )
    args = cli.parse_args()
    print(json.dumps(check(args.folder, not args.historical), indent=2))
