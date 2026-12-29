"""Exercise disconnects through real TCP sockets on both sides of EchoProof."""

import asyncio
import json
import re
from contextlib import asynccontextmanager

import httpx
import pytest
import uvicorn

from echoproof import api, reader, telemetry

PACKET = api.cases["python"].model_dump(mode="json")
PAIR = {
    "claim": "Page render time fell by 1800 ms.",
    "a": "Page render time fell from 2 seconds to 200 ms.",
    "b": "Query execution time fell from 2 seconds to 200 ms.",
}
RETRY = {"case_id": "python", "policy": "links"}
INVESTIGATIONS = [
    ("/api/measure", PAIR),
    ("/api/run", {"case_id": "python", "policy": "echoproof"}),
    ("/api/investigate", {"packet": PACKET, "policy": "echoproof"}),
    ("/api/compare", {"packet": PACKET}),
    ("/api/review", {"packet": PACKET}),
]


@pytest.fixture
async def live_api():
    ready = asyncio.Event()
    finished = asyncio.Event()

    async def notify():
        ready.set()

    async def observed(scope, receive, send):
        try:
            await api.app(scope, receive, send)
        finally:
            if (b"x-test-request", b"first") in scope["headers"]:
                finished.set()

    config = uvicorn.Config(
        observed,
        host="127.0.0.1",
        port=0,
        http="h11",
        ws="none",
        lifespan="off",
        log_config=None,
        access_log=False,
        callback_notify=notify,
        timeout_graceful_shutdown=1,
    )
    server = uvicorn.Server(config)
    serving = asyncio.create_task(server.serve())
    try:
        await asyncio.wait_for(ready.wait(), timeout=5)
        yield server.servers[0].sockets[0].getsockname()[1], finished
    finally:
        server.should_exit = True
        await asyncio.wait_for(serving, timeout=5)


@asynccontextmanager
async def first_request(port, path, payload):
    _, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        body = json.dumps(payload).encode()
        headers = (
            f"POST {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
            f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n"
            "X-Test-Request: first\r\n\r\n"
        )
        writer.write(headers.encode() + body)
        await writer.drain()
        yield
    finally:
        # Close only the client socket. The server task must handle this by itself.
        writer.close()
        await writer.wait_closed()


@pytest.mark.parametrize(("path", "payload"), INVESTIGATIONS)
async def test_disconnect_closes_model_connection_and_frees_slot(
    live_api, monkeypatch, caplog, path, payload
):
    port, finished = live_api
    # Hold the outbound HTTP request open. Only EchoProof can close its end.
    connections: asyncio.Queue[tuple[asyncio.StreamReader, asyncio.StreamWriter]] = asyncio.Queue()

    def accept(reader, writer):
        connections.put_nowait((reader, writer))

    async with (
        await asyncio.start_server(accept, "127.0.0.1", 0) as model,
        httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", trust_env=False) as client,
    ):
        monkeypatch.setenv("ECHOPROOF_PORT", str(model.sockets[0].getsockname()[1]))
        peer = None
        try:
            async with first_request(port, path, payload):
                async with asyncio.timeout(5):
                    upstream, peer = await connections.get()
                    headers = await upstream.readuntil(b"\r\n\r\n")
                    assert headers.startswith(b"POST /api/chat ")
                    length = next(
                        line
                        for line in headers.lower().splitlines()
                        if line.startswith(b"content-length:")
                    )
                    await upstream.readexactly(int(length.partition(b":")[2]))
                assert api.busy.locked()
                overlap = await client.post(path, json=payload)
                assert overlap.status_code == 409
                assert overlap.headers["Retry-After"] == "2"

            await asyncio.wait_for(finished.wait(), timeout=5)
            assert not api.busy.locked()
            assert await asyncio.wait_for(upstream.read(1), timeout=5) == b""
            assert connections.empty()
            retry = await client.post("/api/run", json=RETRY)
            assert retry.status_code == 200
            assert "Retry-After" not in retry.headers
            assert retry.json()["verdict"] == "single"
            assert "Exception in ASGI application" not in caplog.text
        finally:
            if peer is not None:
                peer.close()
                await peer.wait_closed()


async def test_disconnect_keeps_slot_until_reader_cleanup_finishes(live_api, monkeypatch):
    port, finished = live_api
    started = asyncio.Event()
    cleaning = asyncio.Event()
    release = asyncio.Event()

    async def blocked_read(prompt, text, phase):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cleaning.set()
            await release.wait()

    monkeypatch.setattr(reader, "read", blocked_read)
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", trust_env=False) as client:
        try:
            async with first_request(port, "/api/measure", PAIR):
                await asyncio.wait_for(started.wait(), timeout=5)
            await asyncio.wait_for(cleaning.wait(), timeout=5)
            assert not finished.is_set()
            overlap = await client.post("/api/run", json=RETRY)
            assert overlap.status_code == 409
            assert overlap.headers["Retry-After"] == "2"
        finally:
            release.set()
        await asyncio.wait_for(finished.wait(), timeout=5)
        assert (await client.post("/api/run", json=RETRY)).status_code == 200


@pytest.mark.parametrize("diagnostic_fails", [False, True])
async def test_cleanup_deadline_recovers_from_an_unset_event(
    live_api, monkeypatch, caplog, diagnostic_fails
):
    port, finished = live_api
    started = asyncio.Event()
    stopped = asyncio.Event()

    async def blocked_read(prompt, text, phase):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            try:
                # No test hook will ever release this wait.
                await asyncio.Event().wait()
            finally:
                stopped.set()

    def broken_diagnostic(waited_ms):
        raise RuntimeError("PRIVATE_DIAGNOSTIC")

    monkeypatch.setattr(api, "CLEANUP_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(reader, "read", blocked_read)
    if diagnostic_fails:
        monkeypatch.setattr(telemetry, "record_cleanup_timeout", broken_diagnostic)
    async with first_request(
        port, "/api/measure", {**PAIR, "claim": "PRIVATE_CLAIM fell by 1 ms."}
    ):
        await asyncio.wait_for(started.wait(), timeout=5)
    await asyncio.wait_for(finished.wait(), timeout=2)
    await asyncio.wait_for(stopped.wait(), timeout=2)
    assert not api.busy.locked()
    assert "PRIVATE" not in caplog.text
    assert caplog.text.count("Investigation cleanup timed out") == 1
    if diagnostic_fails:
        assert "local trace unavailable" in caplog.text
    else:
        match = re.search(r"local trace ([a-f0-9]{32})", caplog.text)
        assert match
        event = telemetry.get_event(match[1])
        assert event and "PRIVATE" not in json.dumps(event)
        (span,) = event["spans"]
        assert span["name"] == "cleanup_timeout" and span["status"] == "error"
        assert span["attributes"]["error.type"] == "timeout"
        assert span["attributes"]["echo.mode"] == "local"
        assert span["attributes"]["echo.cleanup_wait_ms"] >= 40
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", trust_env=False) as client:
        retry = await client.post("/api/run", json=RETRY)
        assert retry.status_code == 200 and "Retry-After" not in retry.headers


@pytest.mark.parametrize("cleanup_raises", [False, True])
async def test_stalled_cleanup_ends_handler_but_blocks_new_work_until_exit(
    live_api, monkeypatch, caplog, cleanup_raises
):
    port, finished = live_api
    started = asyncio.Event()
    escalated = asyncio.Event()
    release = asyncio.Event()
    stopped = asyncio.Event()
    calls = 0

    async def stubborn_read(prompt, text, phase):
        nonlocal calls
        calls += 1
        if calls > 1:
            raise RuntimeError("Unexpected second reader")
        task = asyncio.current_task()
        assert task is not None
        task.add_done_callback(lambda _: stopped.set())
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            # Simulate a reader that ignores cancellation even at the cleanup deadline.
            try:
                await release.wait()
            except asyncio.CancelledError:
                escalated.set()
                await release.wait()
            if cleanup_raises:
                raise RuntimeError("TEST_CLEANUP_DETAIL")

    monkeypatch.setattr(api, "CLEANUP_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(reader, "read", stubborn_read)
    # Even a regression in the guard must never call a developer's real model.
    monkeypatch.setenv("ECHOPROOF_PORT", "0")
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", trust_env=False) as client:
        try:
            async with first_request(port, "/api/measure", PAIR):
                await asyncio.wait_for(started.wait(), timeout=5)
            await asyncio.wait_for(finished.wait(), timeout=2)
            await asyncio.wait_for(escalated.wait(), timeout=2)
            assert not stopped.is_set()
            foreign = await client.post(
                "/api/measure", json=PAIR, headers={"Origin": "https://other.invalid"}
            )
            invalid = await client.post("/api/measure", json={})
            assert foreign.status_code == 403 and "Retry-After" not in foreign.headers
            assert invalid.status_code == 422 and "Retry-After" not in invalid.headers
            for path, payload in INVESTIGATIONS:
                response = await client.post(path, json=payload)
                assert response.status_code == 503, path
                assert response.headers["Retry-After"] == "2", path
            assert calls == 1
            assert not stopped.is_set()
        finally:
            release.set()
            if started.is_set():
                await asyncio.wait_for(stopped.wait(), timeout=5)

        retry = await client.post("/api/run", json=RETRY)
        assert retry.status_code == 200
        assert "Retry-After" not in retry.headers
        assert "TEST_CLEANUP_DETAIL" not in caplog.text
        assert "Exception in ASGI application" not in caplog.text
