"""Verify SDK traces offline, including the final hosted envelope boundary."""

import asyncio
import json
import sys
from pathlib import Path
from threading import Event

import httpx
import pytest
import sentry_sdk
from sentry_sdk._span_batcher import SpanBatcher
from sentry_sdk.envelope import Envelope
from sentry_sdk.transport import HttpTransport

from echoproof import telemetry as t
from echoproof.model import InvalidOutput, propose
from echoproof.schema import MODEL, load_cases


def test_background_batches_share_sampling_context(monkeypatch: pytest.MonkeyPatch) -> None:
    """Force an early tool batch while the agent is still running, then a root batch."""
    first, last = Event(), Event()
    sent: list[Envelope] = []

    def intercept(self: HttpTransport, envelope: Envelope) -> None:
        sent.append(envelope)
        first.set()
        body = envelope.items[0].payload.json
        if body and any(s["is_segment"] for s in body["items"]):
            last.set()

    # Shorten the actual SDK worker timer. Never flush from the calling scope here.
    monkeypatch.setattr(SpanBatcher, "FLUSH_WAIT_TIME", 0.05)
    monkeypatch.setattr(HttpTransport, "capture_envelope", intercept)
    t.configure(hosted=True, entered_dsn="https://test@ingest.invalid/1")
    try:
        with t.investigation("echoproof", hosted=True) as root:
            with t.tool_span("search_passages"):
                pass
            assert first.wait(3), "Expected a tool batch while the root was open"
            with t.model_span("llama3.2:3b"):
                pass
        assert last.wait(3), "The SDK worker never forwarded the root"
        assert len(sent) >= 2
        for envelope in sent:
            context = envelope.headers["trace"]
            assert context.get("trace_id") == root.trace_id
            assert context.get("public_key") == "test"
            assert context.get("sampled") == "true"
            assert context == sent[0].headers["trace"]
            for item in envelope.items:
                assert item.payload.json is not None
                assert all(s["trace_id"] == root.trace_id for s in item.payload.json["items"])
    finally:
        t.configure()


def test_transport_rejects_empty_or_mismatched_context(monkeypatch: pytest.MonkeyPatch) -> None:
    forwarded: list[Envelope] = []
    monkeypatch.setattr(HttpTransport, "capture_envelope", lambda self, env: forwarded.append(env))
    t.configure(hosted=True, entered_dsn="https://test@ingest.invalid/1")
    try:
        with t.investigation("links", hosted=True):
            client = sentry_sdk.get_client()
        assert t.flush() is None
        (batch,) = forwarded
        transport = client.transport
        assert isinstance(transport, t._SpanHTTP)
        original = batch.headers["trace"]
        for invalid in ({}, dict(original, trace_id="0" * 32), dict(original, public_key="other")):
            batch.headers["trace"] = invalid
            transport.capture_envelope(batch)
            assert t.flush() == "invalid_batch"
        batch.headers["trace"] = original
        payload = batch.items[0].payload.json
        assert payload
        attributes = payload["items"][0]["attributes"]
        attributes["echo.policy"]["extra"] = "PRIVATE"
        assert not transport._valid_batch(batch)
        attributes["echo.policy"] = {"type": "PRIVATE", "value": "links"}
        assert not transport._valid_batch(batch)
        assert len(forwarded) == 1
    finally:
        t.configure()


async def test_parallel_requests_keep_distinct_roots_and_sibling_tools() -> None:
    async def lookup(n: int) -> None:
        with t.tool_span("read_passage") as span:
            await asyncio.sleep(0)
            span.set_data("echo.passages", n)

    async def run(policy: str, n: int) -> str:
        with t.investigation(policy) as root:
            with t.model_span("llama3.2:3b") as chat:
                await asyncio.sleep(0)
                chat.set_data("gen_ai.response.model", "llama3.2:3b")
                chat.set_data("gen_ai.usage.input_tokens", n)
                chat.set_data("gen_ai.usage.output_tokens", 4)
            await asyncio.gather(lookup(n), lookup(n))
            with t.decision_span("validate_claim") as decision:
                decision.set_data("echo.origins", 1)
            root.set_data("echo.verdict", "single")
        return root.trace_id

    policies = ["conventional", "prompted", "links", "echoproof"]
    traces = await asyncio.gather(*(run(p, i) for i, p in enumerate(policies, 1)))
    assert len(set(traces)) == len(policies)
    for i, (policy, trace) in enumerate(zip(policies, traces, strict=True), 1):
        event = t.get_event(trace)
        assert event is not None
        root, *children = event["spans"]
        assert root["is_segment"] and "parent_span_id" not in root
        assert root["attributes"]["sentry.op"] == "gen_ai.invoke_agent"
        assert root["attributes"]["echo.policy"] == policy
        assert root["attributes"]["echo.verdict"] == "single"
        assert len(children) == 4
        for span in children:
            assert span["trace_id"] == root["trace_id"] == trace
            assert span["parent_span_id"] == root["span_id"]
            assert span["status"] == "ok" and span["end_timestamp"] >= span["start_timestamp"]
        model, first, second, decision = (s["attributes"] for s in children)
        assert model["gen_ai.usage.input_tokens"] == i
        assert model["gen_ai.usage.output_tokens"] == 4
        assert model["gen_ai.provider.name"] == "ollama"
        assert model["gen_ai.response.model"] == "llama3.2:3b"
        assert model["sentry.op"] == "gen_ai.chat"
        assert first["sentry.op"] == second["sentry.op"] == "gen_ai.execute_tool"
        assert first["echo.passages"] == second["echo.passages"] == i
        assert decision["echo.origins"] == 1


def test_error_without_usage_preserves_unknown_and_omits_text() -> None:
    with (
        pytest.raises(TimeoutError),
        t.investigation("echoproof") as root,
        t.model_span("llama3.2:3b") as model,
    ):
        model.set_data("gen_ai.usage.input_tokens", None)
        model.set_data("gen_ai.usage.output_tokens", -1)
        raise TimeoutError("PRIVATE")
    event = t.get_event(root.trace_id)
    assert event is not None
    assert all(s["status"] == "error" for s in event["spans"])
    assert all(s["attributes"]["error.type"] == "timeout" for s in event["spans"])
    assert "tokens" not in json.dumps(event)
    assert "PRIVATE" not in json.dumps(event)
    event["spans"].clear()
    assert event != t.get_event(root.trace_id)


async def test_truncated_ollama_output_keeps_only_reported_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def truncated(self: object, request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": MODEL,
                "done": True,
                "done_reason": "length",
                "prompt_eval_count": 123,
                "message": {"content": "PRIVATE"},
            },
        )

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", truncated)
    with pytest.raises(InvalidOutput), t.investigation("echoproof") as root:
        await propose(load_cases()["python"], "echoproof")
    event = t.get_event(root.trace_id)
    assert event and "PRIVATE" not in json.dumps(event)
    assert all(s["attributes"]["error.type"] == "invalid_plan" for s in event["spans"])
    chat = event["spans"][1]
    assert chat["status"] == "error"
    assert chat["attributes"]["gen_ai.usage.input_tokens"] == 123
    assert "gen_ai.usage.output_tokens" not in chat["attributes"]


async def test_detached_task_cannot_add_tools_to_a_closed_trace() -> None:
    start = asyncio.Event()

    async def delayed() -> None:
        await start.wait()
        with t.tool_span("read_passage"):
            pytest.fail("A stale investigation accepted more evidence")

    with t.investigation("links") as closed:
        task = asyncio.create_task(delayed())
    saved = t.get_event(closed.trace_id)
    with t.investigation("links") as active:
        start.set()
        with pytest.raises(RuntimeError, match="No active investigation"):
            await task
    assert saved and t.get_event(closed.trace_id) == saved
    current = t.get_event(active.trace_id)
    assert current and len(current["spans"]) == 1


def test_audit_counters_and_failure_codes_are_bounded() -> None:
    with t.investigation("echoproof") as root:
        with t.decision_span("resolve_origins") as decision:
            for name in (
                "scope_excluded",
                "comparable",
                "ambiguous",
                "merged",
                "recovered",
                "text_checks",
                "text_matches",
                "foreign_reports",
            ):
                decision.set_data(f"echo.{name}", 1)
            decision.set_data("echo.recovered", 2)
            decision.set_data("echo.scope_excluded", "PRIVATE")
            decision.set_data("echo.ambiguous", -1)
            decision.set_data("echo.merged", True)
        with pytest.raises(RuntimeError), t.tool_span("read_passage") as tool:
            tool.set_data("error.type", "PRIVATE")
            raise RuntimeError("PRIVATE")
        root.set_status("error")
    event = t.get_event(root.trace_id)
    assert event and "PRIVATE" not in json.dumps(event)
    agent, resolved, failed = event["spans"]
    assert agent["attributes"]["sentry.release"] == "echoproof@24"
    assert failed["attributes"]["error.type"] == agent["attributes"]["error.type"] == "internal"
    counters = {k: v for k, v in resolved["attributes"].items() if k.startswith("echo.")}
    assert len(counters) == 8 and all(type(v) is int and v == 1 for v in counters.values())


def test_local_ignores_environment_and_requires_deliberate_hosted_dsn(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("SENTRY_DSN", "invalid")
    monkeypatch.delenv("ECHOPROOF_DSN", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    t.configure()
    with t.investigation("links"):
        assert sentry_sdk.get_client().transport is None
    with pytest.raises(RuntimeError, match="ECHOPROOF_DSN"):
        t.configure(hosted=True)
    monkeypatch.setenv("ECHOPROOF_DSN", "PRIVATE")
    with pytest.raises(RuntimeError) as error:
        t.configure(hosted=True)
    assert "PRIVATE" not in str(error.value)


def test_final_sdk_envelopes_have_allowlisted_attributes_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    outbound: list[Envelope] = []
    monkeypatch.setattr(HttpTransport, "capture_envelope", lambda self, env: outbound.append(env))
    monkeypatch.setenv("ECHOPROOF_DSN", "https://test@ingest.invalid/1")
    monkeypatch.setattr(sys, "argv", ["PRIVATE"])
    t.configure(hosted=True)
    try:
        with t.investigation("echoproof", hosted=True) as root:
            root.set_data("echo.verdict", "PRIVATE")
            sentry_sdk.get_current_scope().set_attribute("echo.passages", "PRIVATE")
            with t.tool_span("follow_reference") as tool:
                tool.set_data("echo.references", 1)
                tool.set_data("gen_ai.input.messages", "PRIVATE")
                tool.set_status("error")
            sentry_sdk.capture_message("PRIVATE")
        t.flush()
        assert outbound
        payload = b"".join(e.serialize() for e in outbound)
        assert root.trace_id.encode() in payload
        assert b"PRIVATE" not in payload
        assert b"thread." not in payload and b"server.address" not in payload
        assert b"process." not in payload and b"gen_ai.input" not in payload
        assert b"echo.references" in payload and b"error" in payload
        # A scrubber fault must fail closed even if the SDK restores raw attributes.
        monkeypatch.setattr(t, "_scrub", lambda event, hint: event)
        t.configure()
        t.configure(hosted=True)
        outbound.clear()
        with t.investigation("links", hosted=True):
            pass
        t.flush()
        assert not outbound
    finally:
        monkeypatch.undo()
        t.configure()
