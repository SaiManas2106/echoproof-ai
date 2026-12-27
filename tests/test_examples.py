"""Verify the exact decisions and boundaries exercised by the saved review."""

import json
import re

import httpx
import pytest

from echoproof import measurement as m
from echoproof.api import app
from echoproof.schema import ROOT


def examples():
    text = (ROOT / "web/dist/measure.html").read_text("utf8")
    match = re.search(r'<script type="application/json" id="records">(.*?)</script>', text)
    assert match is not None, "Missing saved examples"
    return json.loads(match.group(1))


def test_examples_match_rules_and_display():
    rows = examples()
    assert len({r["result"]["trace"] for r in rows}) == len(rows) == 6
    for row in rows:
        result = row["result"]
        assert result["facts"] == m.stage(m.Pair(**row["input"]))
        assert result["mode"] == "local"
        assert row["lines"][0]["ms"] == result["ms"]
        assert row["lines"][-1]["label"] == "validate_claim"
        assert sum(x["label"].startswith("chat ") for x in row["lines"]) == result["calls"]
    held, kept, corrected, miss, item, batch = [r["result"] for r in rows]
    assert held["baseline"]["choice"] == "b" and held["choice"] == "none"
    assert kept["choice"] == "b"
    assert corrected["calculated"] == ["b"] and corrected["choice"] == "none"
    assert item["facts"]["a"]["item"] == "story" and item["choice"] == "a"
    assert batch["facts"]["b"]["workload"] == "15000000 records" and batch["choice"] == "b"
    assert miss["manual"] == ["a"] and miss["evidence"] == "a" and miss["choice"] == "none"
    assert miss["facts"]["a"]["bound"] and miss["support"] == "neither"


@pytest.mark.asyncio
async def test_local_view_and_entry_point():
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        assert 'href="measure.html"' in (await client.get("/decision.html")).text
        assert 'id="records"' in (await client.get("/measure.html")).text
        packet = examples()[0]["input"]
        response = await client.post(
            "/api/measure", json=packet, headers={"origin": "https://example.org"}
        )
        assert response.status_code == 403
        for invalid in [{"hosted": True}, {"a": packet["b"]}]:
            response = await client.post("/api/measure", json={**packet, **invalid})
            assert response.status_code == 422
