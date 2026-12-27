import json
import sys
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from sentry_sdk.transport import HttpTransport

from echoproof import __main__ as cli
from echoproof import telemetry


def test_hidden_input_requires_opt_in_and_running_model(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(cli, "prompt_dsn", lambda: pytest.fail("unexpected DSN request"))
    monkeypatch.setattr(sys, "argv", ["echoproof", "--prompt-dsn"])
    with pytest.raises(SystemExit) as usage:
        cli.main()
    assert usage.value.code == 2
    monkeypatch.setattr(cli.model, "available", AsyncMock(return_value=False))
    monkeypatch.setattr(sys, "argv", ["echoproof", "--hosted", "--prompt-dsn"])
    with pytest.raises(SystemExit, match="Start Ollama"):
        cli.main()


def test_interactive_dsn_is_private_and_never_falls_back(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.setenv("ECHOPROOF_DSN", "https://other@ingest.invalid/2")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys, "argv", ["echoproof", "--hosted", "--prompt-dsn", "--policy", "links"])
    monkeypatch.chdir(tmp_path)
    outbound: list[bytes] = []
    monkeypatch.setattr(
        HttpTransport, "capture_envelope", lambda self, env: outbound.append(env.serialize())
    )
    try:
        monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: "")
        with pytest.raises(SystemExit, match="Invalid Sentry"):
            cli.main()
        assert not outbound
        url = "https://oneoff@ingest.invalid/1"
        monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: url)
        cli.main()
        (record,) = (tmp_path / "runs").glob("*.json")
        trace = json.loads(record.read_bytes())["run"]["trace_id"]
        output = capsys.readouterr()
        assert trace in output.out and trace.encode() in b"".join(outbound)
        assert "oneoff" not in output.out + output.err + record.read_text(encoding="utf-8")
    finally:
        telemetry.configure()


def test_hosted_controls_prompt_once_and_export_independent_traces(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    async def dispatch(self: object, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "127.0.0.1" and request.url.path == "/api/chat"
        return httpx.Response(
            200,
            json={
                "model": cli.MODEL,
                "done": True,
                "message": {"content": '{"p1":"p1","p2":"p1","p3":"p1","p4":"p4"}'},
                "prompt_eval_count": 12,
                "eval_count": 3,
            },
        )

    prompt = Mock(return_value="https://controlskey@ingest.invalid/1")
    monkeypatch.setattr(cli, "prompt_dsn", prompt)
    monkeypatch.setattr(cli.model, "available", AsyncMock(return_value=True))
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", dispatch)
    monkeypatch.setattr(sys, "argv", ["echoproof", "--hosted", "--prompt-dsn", "--controls"])
    monkeypatch.chdir(tmp_path)
    sent: list[str] = []
    monkeypatch.setattr(
        HttpTransport,
        "capture_envelope",
        lambda self, env: sent.append(env.headers["trace"]["trace_id"]),
    )
    try:
        cli.main()
        prompt.assert_called_once_with()
        output = capsys.readouterr()
        ids = [line.split()[-1] for line in output.out.splitlines() if line.startswith("Trace ID:")]
        assert len(ids) == len(set(ids)) == 2 and set(ids) == set(sent)
        assert "controlskey" not in output.out + output.err
        expected = [("python-exact", "conventional"), ("python-broad", "echoproof")]
        for trace_id, pair in zip(ids, expected, strict=True):
            raw = (tmp_path / "runs" / f"{trace_id}.json").read_bytes()
            assert b"controlskey" not in raw
            data = json.loads(raw)
            row, spans = data["run"], data["sdk"]["spans"]
            assert (row["case_id"], row["policy"]) == pair
            assert row["mode"] == "hosted" and row["error"] is None
            assert spans[0]["attributes"]["echo.policy"] == row["policy"]
            assert all(s["trace_id"] == trace_id and s["status"] == "ok" for s in spans)
    finally:
        telemetry.configure()


def test_controls_stop_on_failed_first_model_call(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    async def offline(self: object, request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", offline)
    monkeypatch.setattr(sys, "argv", ["echoproof", "--controls", "--out", str(tmp_path)])
    with pytest.raises(SystemExit) as failure:
        cli.main()
    assert failure.value.code == 1
    (record,) = tmp_path.glob("*.json")
    data = json.loads(record.read_bytes())
    assert data["run"]["case_id"] == "python-exact"
    assert data["run"]["mode"] == "local" and data["run"]["error"] == "model_unavailable"
    assert data["sdk"]["spans"][0]["status"] == "error"


def test_controls_reject_ambiguous_request_before_prompt(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(cli, "prompt_dsn", lambda: pytest.fail("unexpected DSN request"))
    for selector in (["--case", "python-exact"], ["--policy", "links"]):
        argv = ["echoproof", "--controls", "--hosted", "--prompt-dsn", *selector]
        monkeypatch.setattr(sys, "argv", argv)
        with pytest.raises(SystemExit) as usage:
            cli.main()
        assert usage.value.code == 2
