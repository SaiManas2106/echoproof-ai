"""Loopback-only demo API. Evidence packets never select a remote endpoint or file path."""

import asyncio
from collections.abc import Callable, Coroutine
from typing import Any, Literal

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import measurement, source_hints, telemetry, tracecheck
from .comparison.service import comparison
from .model import available
from .runner import investigate
from .schema import ROOT, Case, CaseId, Policy, Record, load_cases
from .semantic import review
from .withdrawal import study

app = FastAPI(title="EchoProof", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])
cases = load_cases()
busy = asyncio.Lock()


class RequestBody(Record):
    case_id: CaseId
    policy: Policy


@app.get("/api/health")
async def health() -> dict:
    return {"live": await available(), "trace": "local"}


class ReviewBody(Record):
    packet: Case


class PrivateBody(ReviewBody):
    policy: Literal["echoproof"]


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Never echo pasted documents into an error report.
    return JSONResponse(
        status_code=422,
        content={
            "detail": "Invalid packet. Check required fields, IDs, HTTPS source references and text lengths."
        },
    )


def check_size(packet: Case) -> None:
    # Bound the context for small local models. No URL is fetched or passed to Ollama.
    size = sum(len((p.text + p.publisher).encode()) for p in packet.passages) + len(
        packet.claim.encode()
    )
    if size > 2300 or any(len(p.links) > 8 for p in packet.passages):
        raise HTTPException(422, "Shorten the evidence packet")


@app.post("/api/investigate")
async def local_packet(body: PrivateBody, request: Request) -> dict:
    check_size(body.packet)
    return await execute(body.packet, body.policy, request)


@app.post("/api/compare")
async def compare_measurements(body: ReviewBody, request: Request) -> dict:
    check_size(body.packet)
    try:
        return await _run_connected(request, lambda: comparison(body.packet))
    except (httpx.HTTPError, TimeoutError, ValueError) as exc:
        raise HTTPException(503, "Local comparison unavailable") from exc


@app.post("/api/measure")
async def measure(body: measurement.Pair, request: Request) -> dict:
    try:
        row = await _run_connected(request, lambda: measurement.run(body))
        return measurement.response(row)
    except (RuntimeError, ValueError, TimeoutError, httpx.HTTPError) as exc:
        raise HTTPException(503, "Local measurement review unavailable") from exc


@app.post("/api/review")
async def source_review(body: ReviewBody, request: Request) -> dict:
    check_size(body.packet)
    try:
        return await _run_connected(request, lambda: review(body.packet))
    except (httpx.HTTPError, TimeoutError, ValueError) as exc:
        raise HTTPException(503, "Local source review unavailable") from exc


@app.post("/api/run")
async def run(body: RequestBody, request: Request) -> dict:
    if body.case_id not in cases:
        raise HTTPException(404, "Unknown evidence packet")
    return await execute(cases[body.case_id], body.policy, request)


def check_request(request: Request) -> None:
    if request.headers.get("origin", str(request.base_url).rstrip("/")) != str(
        request.base_url
    ).rstrip("/"):
        raise HTTPException(403, "Use the local application")
    if busy.locked():
        raise HTTPException(409, "An investigation is in progress")


async def _wait_for_disconnect(request: Request) -> None:
    # FastAPI has already consumed the JSON body for these routes.
    while True:
        if (await request.receive())["type"] == "http.disconnect":
            return


async def _run_connected[T](request: Request, start: Callable[[], Coroutine[Any, Any, T]]) -> T:
    """Keep the shared slot until the work and any cancellation cleanup have finished."""
    check_request(request)
    async with busy:
        work = asyncio.create_task(start())
        disconnected = asyncio.create_task(_wait_for_disconnect(request))
        try:
            await asyncio.wait((work, disconnected), return_when=asyncio.FIRST_COMPLETED)
            if work.done():
                return work.result()
            disconnected.result()  # Propagate receive errors separately from a normal disconnect.
            # The socket is gone. End the handler without leaking CancelledError to Uvicorn.
            raise HTTPException(499, "Client disconnected")
        finally:
            for task in (work, disconnected):
                if not task.done():
                    task.cancel()
            await asyncio.gather(work, disconnected, return_exceptions=True)


async def execute(case: Case, policy: Policy, request: Request) -> dict:
    row = await _run_connected(request, lambda: investigate(case, policy))
    if row.error:
        raise HTTPException(503, row.error)
    payload = row.export()
    if row.policy == "echoproof" and request.headers.get("x-echoproof-timing") == "1":
        payload["timing"] = tracecheck.assess(payload, telemetry.get_event(row.trace_id))
    if row.policy == "echoproof" and request.headers.get("x-echoproof-withdrawal") == "1":
        payload["withdrawal"] = study(case, row, source_release=telemetry.RELEASE)
    if row.policy == "echoproof" and request.headers.get("x-echoproof-leads") == "1":
        # Derived after capture from the proposal and the supplied public links.
        # It is never a measured origin or part of the trace-backed verdict.
        payload["leads"] = source_hints.leads(case, payload)
    return payload


if (ROOT / "web" / "dist").is_dir():
    app.mount("/", StaticFiles(directory=ROOT / "web" / "dist", html=True))
