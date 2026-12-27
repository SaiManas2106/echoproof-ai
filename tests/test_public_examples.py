"""Check the headline demonstrations with no model or external requests."""

import json
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx
import pytest

from echoproof.api import app
from echoproof.measurement import stage
from echoproof.schema import ROOT
from tools.indexing import packets
from tools.replay import replay


def test_replay_runs_real_resolver(capsys):
    replay()
    output = capsys.readouterr().out
    assert "our workloads. 0 qualifying experiments" in output
    assert "tested workloads. 2 qualifying experiments" in output


def test_indexing_control_requires_reader_and_consistent_units():
    correct, control = packets()
    assert correct.claim.replace("by 50", "by 200") == control.claim
    assert (correct.a, correct.b) == (control.a, control.b)
    facts = stage(correct)
    assert facts["b"]["equation"] == "250 ms - 200 ms = 50 ms"
    assert facts["b"]["requires_reader"]
    assert not facts["a"]["bound"]
    assert not stage(control)["b"].get("equation")


def test_no_saved_local_trace_ids_in_public_control():
    data = json.loads((ROOT / "examples/records.json").read_bytes())
    rows = data["python"]["wording_control_local"]
    assert [r["trace"] for r in rows] == ["local-1", "local-2"]


class PageLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = set()

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key not in {"href", "src", "poster"} or not value:
                continue
            url = urlsplit(value)
            if not url.scheme and not url.netloc and url.path:
                self.paths.add(url.path)


@pytest.mark.parametrize(
    "page",
    [
        "",
        "lab.html",
        "check/index.html",
        "measure.html",
        "brief.html",
        "index.html",
        "trace.html",
        "decision.html",
        "sources.html",
        "history.html",
    ],
)
async def test_frontend_and_linked_resources_served(page):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
    ) as client:
        response = await client.get("/" + page)
        assert response.status_code == 200 and "text/html" in response.headers["content-type"]
        links = PageLinks()
        links.feed(response.text)
        assert links.paths
        for path in sorted(links.paths):
            resource = await client.get(urljoin("/" + page, path))
            assert resource.status_code == 200 and resource.content, (page, path)


async def test_static_mount_does_not_expose_source_or_local_results():
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
    ) as client:
        for path in ("/.env", "/echoproof/api.py", "/cases/answers.json", "/runs/trace.json"):
            assert (await client.get(path)).status_code == 404
