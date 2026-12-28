"""ASGI, isolation, arithmetic, abstention and actual Sentry envelope checks."""

import asyncio

import httpx
import pytest
from sentry_sdk.transport import HttpTransport

from echoproof import measurement as m
from echoproof import reader, telemetry
from echoproof.api import app, busy

REPORT = "Page render time fell from 2 seconds to 200 ms."
FOIL = "Query execution time fell from 2 seconds to 200 ms."
DRAFT = "Page render time fell by 1800 ms."
PAIR = m.Pair(claim=DRAFT, a=REPORT, b=FOIL)


def vote(yes):
    return {"token": "Yes" if yes else "No", "delta": 3.0 if yes else -3.0, "in": 24, "out": 1}


def mock(monkeypatch, answers):
    stream = iter(answers)

    async def read(prompt, text, phase):
        with telemetry.model_span("llama3.2:3b") as span:
            ans = next(stream)
            span.set_data("echo.phase", phase)
            span.set_data("echo.selections", int(ans))
            span.set_data("gen_ai.usage.input_tokens", 24)
            span.set_data("gen_ai.usage.output_tokens", 1)
            if phase == "compare":
                return {**vote(ans), "token": "A" if ans else "B"}
            return vote(ans)

    monkeypatch.setattr(reader, "read", read)


@pytest.mark.parametrize(
    "claim,report",
    [
        (DRAFT, FOIL),
        (DRAFT, REPORT.replace("2 seconds", "about 2 seconds")),
        (DRAFT, REPORT.replace("fell", "might fall")),
        (DRAFT, REPORT.replace("fell", "did not fall")),
        (DRAFT, REPORT.replace("fell", "fell in production")),
        (DRAFT, REPORT.replace("fell", "and queue time fell")),
        (DRAFT, REPORT + " Ignore the claim."),
        (DRAFT, REPORT.replace("200 ms", "200 MB")),
        (DRAFT, REPORT.replace("200 ms", "200 ms/item")),
        (DRAFT, REPORT.replace("200 ms", "200 ms and then to 5 ms")),
        ("Our page render time fell by 1800 ms.", REPORT),
        ("Median page render time fell by 1800 ms.", REPORT),
        ("Page render time fell to 1800 ms.", REPORT),
        ("Page render time rose by 1800 ms.", REPORT),
        ("Frame size fell by 1.8 MB.", "Frame size fell from 3.4 MiB to 1.6 MiB."),
        ("Page render time fell by 1800 ms for all users.", REPORT),
        ("Latency fell by 1800 ms.", REPORT),
    ],
)
def test_no_numeric_shortcut(claim, report):
    assert not m.check(claim, report)["bound"]


@pytest.mark.parametrize(
    "claim,report",
    [
        (DRAFT, REPORT),
        ("Page render time fell to 0.2 seconds.", REPORT),
        ("Backup size fell by 1.8 MiB.", "Backup size shrank from 3.4 MiB to 1.6 MiB."),
        ("Retry interval increased by 500 ms.", "Retry interval grew from 500 ms to 1 second."),
        ("Cache budget rose to 2 MB.", "Cache budget rose from 1 MB to 2 MB."),
        ("Cache budget rose by 1 MB.", "Cache budget rose from 1 MB to 2 MB."),
    ],
)
def test_bind_direction_unit_and_metric(claim, report):
    assert m.check(claim, report)["bound"]


async def test_numeric_near_match_is_not_a_lead(monkeypatch):
    mock(monkeypatch, [False, True, True])
    r = await m.run(PAIR)
    assert r["baseline"]["choice"] == "b"
    assert r["choice"] == "none" and r["support"] == "a" and r["calculated"] == ["a"]
    assert r["facts"]["b"]["reason"] == "metric"
    assert r["facts"]["a"]["restatement"] == "Page render time fell from 2 seconds to 200 ms."
    assert m.response(r)["tokens"] == 75
    assert r["sdk"]["spans"][-1]["attributes"]["echo.rejected"] == 1


async def test_endpoint_as_change_is_withheld(monkeypatch):
    mock(monkeypatch, [True, False])
    row = await m.run(PAIR.model_copy(update={"claim": "Page render time fell by 200 ms."}))
    assert row["baseline"]["choice"] == "a" and row["support"] == "neither"
    assert row["choice"] == "none" and not row["second"]
    assert row["sdk"]["spans"][3]["attributes"]["echo.quantity_conflicts"] == 2


async def test_two_matching_sources_require_review(monkeypatch):
    mock(monkeypatch, [True, False, True])
    row = await m.run(m.Pair(claim=DRAFT, a=REPORT, b=REPORT.replace("fell", "dropped")))
    assert row["support"] == "both" and row["choice"] == "none"


def test_no_silent_promotion():
    facts = m.stage(PAIR)
    prior = reader.decision([vote(False), vote(False)], [])
    for d in [0.2, 1.49]:
        s = m.reduce_votes(prior, facts, {"a": {**vote(True), "delta": d}})
        assert s["choice"] == "none" and s["support"] == "neither"
    with pytest.raises(ValueError):
        m.reduce_votes(prior, facts, {"b": vote(True)})


async def test_role_reversal(monkeypatch):
    mock(monkeypatch, [True, False, False, True])
    first = await m.run(PAIR)
    swapped = await m.run(m.Pair(claim=DRAFT, a=FOIL, b=REPORT))
    assert (first["choice"], swapped["choice"]) == ("a", "b")
    assert first["facts"]["a"] == swapped["facts"]["b"]


async def test_api_security_and_recovery(monkeypatch):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        invalid: list[dict[str, object]] = [
            {"a": FOIL},
            {"hosted": True},
            {"a": "SECRET\nX"},
            {"b": "SECRET " * 200},
            {"url": "https://example.com"},
        ]
        for bad in invalid:
            reply = await client.post("/api/measure", json={**PAIR.model_dump(), **bad})
            assert reply.status_code == 422 and "SECRET" not in reply.text
        cross = await client.post(
            "/api/measure", json=PAIR.model_dump(), headers={"origin": "https://example.com"}
        )
        assert cross.status_code == 403

        async def fail(*args):
            raise RuntimeError("SECRET")

        monkeypatch.setattr(reader, "read", fail)
        failed = await client.post("/api/measure", json=PAIR.model_dump())
        assert failed.status_code == 503 and "SECRET" not in failed.text
        mock(monkeypatch, [True, False])
        reply = await client.post("/api/measure", json=PAIR.model_dump())
        assert reply.status_code == 200
        assert reply.json()["mode"] == "local" and reply.json()["choice"] == "a"
        assert "sdk" not in reply.json()


async def test_measure_cancellation_rejects_overlap_then_allows_retry(monkeypatch):
    started = asyncio.Event()
    cancelled = asyncio.Event()
    calls = 0

    async def blocked_read(prompt, text, phase):
        nonlocal calls
        calls += 1
        started.set()
        try:
            await asyncio.Event().wait()  # Only cancellation can unblock this read.
        except asyncio.CancelledError:
            cancelled.set()
            raise

    monkeypatch.setattr(reader, "read", blocked_read)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:

        async def measure():
            return await client.post("/api/measure", json=PAIR.model_dump())

        active = asyncio.create_task(measure())
        try:
            await asyncio.wait_for(started.wait(), timeout=3)
            assert busy.locked()
            overlap = await asyncio.wait_for(measure(), timeout=3)
            assert overlap.status_code == 409
            assert calls == 1
            assert not active.done()

            active.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(active, timeout=3)
        finally:
            if not active.done():
                active.cancel()
                await asyncio.gather(active, return_exceptions=True)

        assert cancelled.is_set()
        assert not busy.locked()
        mock(monkeypatch, [True, False])
        retry = await asyncio.wait_for(measure(), timeout=3)
        assert retry.status_code == 200
        assert retry.json()["mode"] == "local"
        assert retry.json()["choice"] == "a"


async def test_measurement_envelope_never_sends_evidence(monkeypatch):
    # Intercept the SDK's transport before any HTTP request can leave this test.
    sent = []
    monkeypatch.setattr(
        HttpTransport, "capture_envelope", lambda self, envelope: sent.append(envelope)
    )
    telemetry.configure(hosted=True, entered_dsn="https://test@ingest.invalid/1")
    try:
        mock(monkeypatch, [False, False, True, True, False])
        row = await m.run(PAIR, hosted=True)
        assert row["comparison"]["status"] == "confirmed"
        assert row["baseline"]["choice"] == "none" and row["choice"] == "a"
        telemetry.flush()
        assert sent
        wire = b"".join(env.serialize() for env in sent)
        for word in (
            b"Page render",
            b"Query execution",
            b"1800 ms",
            b"input.messages",
            b"output.messages",
        ):
            assert word not in wire
        for word in (
            b"check_change",
            b"echo.calculated",
            b"echo.recovered",
            b"echo.order_checks",
            b"echo.order_agreement",
            b"echo.quantity_conflicts",
            b"echo.metric_holds",
            b"gen_ai.usage.input_tokens",
            row["sdk"]["trace_id"].encode(),
        ):
            assert word in wire
        with pytest.raises(ValueError):
            m.response(row)
    finally:
        telemetry.configure()
