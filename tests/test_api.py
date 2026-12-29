"""Use the ASGI app and replace only Ollama's HTTP transport. No network or credentials."""

import asyncio
import json
from itertools import pairwise

import httpx
import pytest

from echoproof import telemetry
from echoproof.api import app
from echoproof.schema import MODEL, ROOT, load_cases
from tools.live_check import verify_response

POST = {"case_id": "python", "policy": "echoproof"}


@pytest.mark.parametrize("recording", ["verification10", "verification14", "verification16"])
def test_archived_chrome_runs_verify_both_ledger_and_each_removal(recording: str):
    batch = json.loads((ROOT / "artifacts" / recording / "browser.json").read_bytes())
    cases = load_cases()
    packets = [
        cases["python-exact"],
        cases["python-broad"].model_copy(update={"id": "fresh-packet"}),
    ]
    assert len({r["trace_id"] for r in batch["runs"]}) == 2
    for row, event, case, verdict in zip(
        batch["runs"], batch["events"], packets, ["single", "corroborated"], strict=True
    ):
        verify_response(row, event, case)
        assert row["verdict"] == verdict and len(event["spans"]) == 11
        assert len(row["withdrawal"]["removals"]) == 4


def test_recorded_browser_sequence_has_one_local_run_and_a_matching_trace():
    folder = ROOT / "artifacts/verification16"
    capture = json.loads((folder / "capture.json").read_bytes())
    batch = json.loads((folder / "browser.json").read_bytes())
    run, event = batch["runs"][0], batch["events"][0]
    assert capture["trace"] == run["trace_id"] == event["trace_id"]
    assert run["mode"] == "local" and run["case_id"] == "python-exact"
    assert (run["input_tokens"], run["output_tokens"]) == (411, 39)
    start, inspect = capture["clicks"]
    assert (start["button"], inspect["button"]) == ("Run live", "Trace")
    assert start["ms"] + run["latency_ms"] <= capture["resultVisibleMs"] < 13000
    assert 13000 < inspect["ms"] < capture["endMs"] <= 20000
    stamps = [item["ms"] for item in capture["frames"]] + [capture["endMs"]]
    assert stamps[0] < start["ms"] and stamps[-2] > inspect["ms"]
    assert all(0 < right - left < 250 for left, right in pairwise(stamps))
    hosted = json.loads((ROOT / "artifacts/story/trace-comparison.json").read_bytes())
    for group in ("original", "retest"):
        assert all(record["trace"] != capture["trace"] for record in hosted[group].values())


def local_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1")


def response() -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "done": True,
            "model": MODEL,
            "message": {"content": '{"p1":"p1","p2":"p1","p3":"p1"}'},
            "prompt_eval_count": 17,
            "eval_count": 9,
        },
    )


async def test_real_request_contract_and_local_sdk(monkeypatch: pytest.MonkeyPatch) -> None:
    async def dispatch(self: object, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "127.0.0.1"
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": MODEL}]})
        assert request.url.path == "/api/chat"
        payload = json.loads(request.content)
        assert payload["model"] == MODEL and payload["stream"] is False
        assert payload["format"]["additionalProperties"] is False
        assert payload["format"]["required"] == ["p1", "p2", "p3"]
        return response()

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", dispatch)
    async with local_client() as client:
        assert (await client.get("/api/health")).json()["live"]
        reply = await client.post("/api/run", json=POST)
    assert reply.status_code == 200
    data = reply.json()
    assert data["verdict"] == "single" and data["mode"] == "local"
    assert data["input_tokens"] == 17 and data["output_tokens"] == 9
    event = telemetry.get_event(data["trace_id"])
    assert event is not None
    root, *spans = event["spans"]
    assert all(s["parent_span_id"] == root["span_id"] for s in spans)
    (chat,) = [s for s in spans if s["attributes"]["sentry.op"] == "gen_ai.chat"]
    assert chat["attributes"]["gen_ai.usage.input_tokens"] == data["input_tokens"]
    assert chat["attributes"]["gen_ai.usage.output_tokens"] == data["output_tokens"]
    assert any(s["attributes"].get("gen_ai.tool.name") == "follow_reference" for s in spans)
    assert "CPython" not in json.dumps(event)
    assert "withdrawal" not in data


async def test_source_removal_is_opt_in_and_does_not_repeat_inference(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = []

    async def dispatch(self: object, request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return response()

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", dispatch)
    async with local_client() as client:
        for policy in ("echoproof", "conventional"):
            reply = await client.post(
                "/api/run",
                json={**POST, "policy": policy},
                headers={"X-EchoProof-Withdrawal": "1"},
            )
            assert reply.status_code == 200
            data = reply.json()
            if policy == "conventional":
                assert "withdrawal" not in data
                continue
            study = data["withdrawal"]
            assert study["source_trace_id"] == data["trace_id"]
            assert study["intact"]["groups"] == data["groups"]
            assert len(study["removals"]) == 3
            assert study["removals"][0]["result"]["verdict"] == "unresolved"
            event = telemetry.get_event(data["trace_id"])
            assert event is not None
            packet = load_cases()[data["case_id"]]
            verify_response(data, event, packet)
            with pytest.raises(ValueError, match="Source removal"):
                verify_response({**data, "withdrawal": None}, event, packet)
            with pytest.raises(ValueError, match="extra_forbidden"):
                verify_response({**data, "unexpected": True}, event, packet)
            study["removals"][0]["result"]["verdict"] = "corroborated"
            with pytest.raises(ValueError, match="Source removal"):
                verify_response(data, event, packet)
            assert calls == ["/api/chat"]
    assert calls == ["/api/chat", "/api/chat"]


async def test_bad_packet_or_extra_fields_rejected_before_inference() -> None:
    async with local_client() as client:
        for key, value, status in [
            ("case_id", "does-not-exist", 404),
            ("case_id", "../cases", 422),
            ("policy", "unknown", 422),
            ("hosted", True, 422),
            ("prompt", "different task", 422),
        ]:
            result = await client.post("/api/run", json={**POST, key: value})
            assert result.status_code == status
        foreign = await client.post(
            "/api/run", json=POST, headers={"Origin": "https://other.invalid"}
        )
        assert foreign.status_code == 403


async def test_malformed_local_responses_fail_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    async def dispatch(self: object, request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[])

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", dispatch)
    async with local_client() as client:
        assert not (await client.get("/api/health")).json()["live"]
        result = await client.post("/api/run", json=POST)
        assert result.status_code == 503 and result.json()["detail"] == "invalid_plan"
        assert "Retry-After" not in result.headers


async def test_overlapping_run_rejected_then_cancellation_releases_slot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started = asyncio.Event()
    released = asyncio.Event()

    async def dispatch(self: object, request: httpx.Request) -> httpx.Response:
        if not started.is_set():
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                released.set()
        return response()

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", dispatch)
    async with local_client() as client:
        task = asyncio.create_task(client.post("/api/run", json=POST))
        try:
            await asyncio.wait_for(started.wait(), timeout=3)
            overlap = await client.post("/api/run", json=POST)
            assert overlap.status_code == 409
        finally:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        assert released.is_set()
        completed = await client.post("/api/run", json=POST)
        assert completed.status_code == 200 and completed.json()["groups"] == [["p1", "p2", "p3"]]


async def test_second_handler_cancellation_cannot_admit_another_reader(monkeypatch):
    started = asyncio.Event()
    cleaning = asyncio.Event()
    interrupted = asyncio.Event()
    release = asyncio.Event()
    stopped = asyncio.Event()
    calls = 0

    async def dispatch(self, request):
        nonlocal calls
        calls += 1
        if calls > 1:
            return response()
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cleaning.set()
            try:
                await release.wait()
            except asyncio.CancelledError:
                interrupted.set()
                await release.wait()
            finally:
                stopped.set()

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", dispatch)
    async with local_client() as client:
        active = asyncio.create_task(client.post("/api/run", json=POST))
        try:
            await asyncio.wait_for(started.wait(), timeout=3)
            active.cancel()
            await asyncio.wait_for(cleaning.wait(), timeout=3)
            active.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(active, timeout=2)
            await asyncio.wait_for(interrupted.wait(), timeout=2)
            overlap = await client.post("/api/run", json=POST)
            assert overlap.status_code == 503 and overlap.headers["Retry-After"] == "2"
            assert calls == 1
        finally:
            release.set()
            if not active.done():
                active.cancel()
            await asyncio.gather(active, return_exceptions=True)
        await asyncio.wait_for(stopped.wait(), timeout=3)
        retry = await client.post("/api/run", json=POST)
        assert retry.status_code == 200 and calls == 2
