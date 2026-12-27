import json
from collections import Counter
from itertools import permutations
from pathlib import Path

import httpx
import pytest

from echoproof.benchmark import batch, schedule
from echoproof.evaluation import evaluate, read_batch
from echoproof.schema import MODEL, POLICIES, load_cases


def test_order_balances_actual_model_positions() -> None:
    cases = load_cases()
    blocks = schedule(cases, 3)
    assert blocks == schedule(dict(reversed(list(cases.items()))), 3)
    models = [p for p in POLICIES if p != "links"]
    for trial in (1, 2, 3):
        round_blocks = [b for b in blocks if b["trial"] == trial]
        assert {b["case_id"] for b in round_blocks} == cases.keys()
        counts = Counter(tuple(p for p in b["policies"] if p != "links") for b in round_blocks)
        frequencies = [counts[order] for order in permutations(models)]
        assert max(frequencies) - min(frequencies) <= 1
    for cid, case in cases.items():
        orders = [b for b in blocks if b["case_id"] == cid]
        model_order = [[p for p in b["policies"] if p != "links"] for b in orders]
        assert all(sorted(column) == sorted(models) for column in zip(*model_order, strict=True))
        ids = [p.id for p in case.passages]
        for i, block in enumerate(orders):
            offset = i % len(ids)
            assert block["order"] == ids[offset:] + ids[:offset]


def test_a_whole_omitted_round_or_packet_cannot_disappear(tmp_path: Path) -> None:
    plan = schedule(load_cases(), 3)
    rows = [
        {
            "case_id": b["case_id"],
            "trial": b["trial"],
            "order": b["order"],
            "policy": p,
            "model": "fake" if p != "links" else None,
        }
        for b in plan
        for p in b["policies"]
    ]
    path = tmp_path / "runs.json"
    (tmp_path / "environment.json").write_text(
        json.dumps({"model": "fake", "trials": 3, "assignment_seed": 1})
    )
    path.write_text(json.dumps(rows))
    with pytest.raises(ValueError, match="schedule"):
        read_batch(path)
    (tmp_path / "schedule.json").write_text(json.dumps(plan))
    assert read_batch(path) == rows
    for incomplete in (
        [r for r in rows if r["trial"] != 3],
        [r for r in rows if r["case_id"] != rows[0]["case_id"]],
        [rows[1], rows[0], *rows[2:]],
    ):
        path.write_text(json.dumps(incomplete))
        with pytest.raises(ValueError, match="trial|schedule"):
            read_batch(path)
    path.write_text(json.dumps(rows))
    (tmp_path / "partial.jsonl").touch()
    with pytest.raises(ValueError, match="incomplete"):
        read_batch(path)


async def test_offline_batch_preserves_warmup_and_executes_declared_schedule(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fixture(_self: object, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "fixture"})
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": MODEL, "digest": "fixture"}]})
        assert request.url.path == "/api/chat"
        assert (tmp_path / "schedule.json").is_file()
        return httpx.Response(
            200,
            json={
                "model": MODEL,
                "done": True,
                "message": {"content": '{"p1":"p1","p2":"p1","p3":"p1"}'},
            },
        )

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", fixture)
    await batch(tmp_path, 3, ["python"])
    runs = read_batch(tmp_path / "runs.json")
    warm = json.loads((tmp_path / "warmup.json").read_bytes())
    assert warm["trace_id"] not in {r["trace_id"] for r in runs}
    assert len(runs) == 12 and not any(r["error"] for r in runs)
    _, stats = evaluate(runs, json.loads(Path("cases/answers.json").read_bytes()))
    assert stats["policies"]["echoproof"]["model_calls"] == 3
    assert stats["policies"]["echoproof"]["known"] == 0
    with pytest.raises(FileExistsError):
        await batch(tmp_path, 3, ["python"])
