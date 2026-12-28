"""Exercise disconnects through real TCP sockets on both sides of EchoProof."""

import asyncio
import json
from contextlib import asynccontextmanager

import httpx
import pytest
import uvicorn

from echoproof import api, reader

PACKET = api.cases["python"].model_dump(mode="json")
PAIR = {
    "claim": "Page render time fell by 1800 ms.",
    "a": "Page render time fell from 2 seconds to 200 ms.",
    "b": "Query execution time fell from 2 seconds to 200 ms.",
}
RETRY = {"case_id": "python", "policy": "links"}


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


@pytest.mark.parametrize(
    ("path", "payload"),
    [
        ("/api/measure", PAIR),
        ("/api/run", {"case_id": "python", "policy": "echoproof"}),
        ("/api/investigate", {"packet": PACKET, "policy": "echoproof"}),
        ("/api/compare", {"packet": PACKET}),
        ("/api/review", {"packet": PACKET}),
    ],
)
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
                assert (await client.post("/api/run", json=RETRY)).status_code == 409

            await asyncio.wait_for(finished.wait(), timeout=5)
            assert not api.busy.locked()
            assert await asyncio.wait_for(upstream.read(1), timeout=5) == b""
            assert connections.empty()
            retry = await client.post("/api/run", json=RETRY)
            assert retry.status_code == 200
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
            assert (await client.post("/api/run", json=RETRY)).status_code == 409
        finally:
            release.set()
        await asyncio.wait_for(finished.wait(), timeout=5)
        assert (await client.post("/api/run", json=RETRY)).status_code == 200
