"""Exercise the comparison reader with synthetic input and an in-memory Ollama transport."""

import asyncio
import json
from unittest.mock import Mock

import httpx
import pytest

from echoproof import telemetry
from echoproof.comparison import reader
from echoproof.extract import sentences
from echoproof.model import InvalidOutput
from echoproof.schema import MODEL, Case, Passage

CASE = Case(
    id="private-id",
    title="private-title",
    kind="synthetic",
    scope="exact",
    claim="The private-engine finished in 8 µs.",
    passages=[
        Passage(
            id="p7",
            publisher="private-lab",
            url="https://example.org/private-report",
            text='We ran the "private-trial". It took 8 µs.',
            links=[],
        ),
        Passage(
            id="p3",
            publisher="private-review",
            url="https://example.org/private-summary",
            text="The private-lab reported 8 µs.",
            links=["p7"],
        ),
    ],
)
INDEX = sentences(CASE)
RESULT = {"line": 2, "relation": "supports"}
CITATION = {"line": 1, "relation": "cites"}
CONTENT = json.dumps({"p3": CITATION, "p7": RESULT})
USAGE = {"input_tokens": 19, "output_tokens": 7}
RELATIONS = {"supports", "opposes", "different", "cites", "uncertain"}


def test_request_keeps_data_in_user_message_and_bounds_choices_per_report():
    request = reader.request(CASE, INDEX)
    assert request["model"] == MODEL
    assert request["stream"] is False
    assert request["options"]["temperature"] == 0
    system, user = request["messages"]
    assert system["role"] == "system" and "private-" not in system["content"]
    assert user["role"] == "user"
    assert json.loads(user["content"]) == {
        "claim": CASE.claim,
        "scope": CASE.scope,
        "reports": [
            {
                "id": p.id,
                "publisher": p.publisher,
                "cites": p.links,
                "lines": {str(n): line for n, line in enumerate(INDEX[p.id], 1)},
            }
            for p in CASE.passages
        ],
    }
    shape = request["format"]
    assert set(shape["required"]) == set(shape["properties"]) == {"p7", "p3"}
    assert shape["additionalProperties"] is False
    for pid, allowed in (("p7", {0, 1, 2}), ("p3", {0, 1})):
        field = shape["properties"][pid]
        props = field["properties"]
        assert field["additionalProperties"] is False
        assert set(field["required"]) == set(props) == {"line", "relation"}
        assert props["line"]["type"] == "integer"
        assert set(props["line"]["enum"]) == allowed
        assert set(props["relation"]["enum"]) == RELATIONS


@pytest.mark.parametrize("relation", sorted(RELATIONS))
def test_decode_accepts_each_relation_and_zero_for_missing_evidence(relation):
    raw = json.dumps(
        {"p3": {"relation": "uncertain", "line": 0}, "p7": {**RESULT, "relation": relation}}
    )
    votes = reader.decode(raw, INDEX)
    assert list(votes) == list(INDEX)
    assert votes["p7"] == reader.Reading(line=2, relation=relation)
    assert votes["p3"] == reader.Reading(line=0, relation="uncertain")


@pytest.mark.parametrize(
    "votes",
    [
        [],
        None,
        {"p7": RESULT},
        {"p7": RESULT, "p3": CITATION, "p5": RESULT},
        {"p7": RESULT, "p5": CITATION},
    ],
)
def test_decode_requires_exact_id_set(votes):
    with pytest.raises(ValueError):
        reader.decode(json.dumps(votes), INDEX)


@pytest.mark.parametrize(
    "vote",
    [
        None,
        "cites",
        {"line": 1},
        {"relation": "cites"},
        {**CITATION, "extra": "private-prose"},
        {**CITATION, "relation": "unknown"},
        {**CITATION, "relation": ["cites"]},
        *({**CITATION, "line": line} for line in (-1, 2, "1", True, False, 1.0, None)),
    ],
)
def test_decode_rejects_malformed_vote_or_line_outside_its_own_report(vote):
    with pytest.raises(ValueError):
        reader.decode(json.dumps({"p7": RESULT, "p3": vote}), INDEX)


def envelope(**overrides):
    return {
        "model": MODEL,
        "done": True,
        "done_reason": "stop",
        "message": {"role": "assistant", "content": CONTENT},
        "prompt_eval_count": 19,
        "eval_count": 7,
        **overrides,
    }


@pytest.fixture
def ollama(monkeypatch):
    telemetry.configure(hosted=False)
    monkeypatch.setenv("ECHOPROOF_PORT", "11599")
    handler = Mock()
    client = httpx.AsyncClient

    def offline(**kwargs):
        assert kwargs["trust_env"] is False
        return client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(reader.httpx, "AsyncClient", offline)
    return handler


def trace_attributes(root, error=None):
    event = telemetry.get_event(root.trace_id)
    assert event is not None
    trace = json.dumps(event)
    for marker in ("private-", "supports", "127.0.0.1", "/api/chat"):
        assert marker not in trace
    parent, chat = event["spans"]
    assert chat["parent_span_id"] == parent["span_id"]
    assert chat["name"] == f"chat {MODEL}"
    attrs = chat["attributes"]
    assert attrs["echo.phase"] == "extract"
    assert attrs.get("error.type") == error
    if error:
        assert chat["status"] == "error"
        assert "gen_ai.response.model" not in attrs
        assert "echo.selections" not in attrs
    else:
        assert chat["status"] == "ok"
        assert attrs["gen_ai.response.model"] == MODEL
        assert attrs["echo.selections"] == 2
    return attrs


async def test_read_posts_once_returns_typed_votes_and_traces_only_metadata(ollama):
    ollama.return_value = httpx.Response(200, json=envelope(context="private-debug"))
    with telemetry.investigation("echoproof") as root:
        votes, usage = await reader.read(CASE, INDEX)
    ollama.assert_called_once()
    request = ollama.call_args.args[0]
    assert request.method == "POST"
    assert str(request.url) == "http://127.0.0.1:11599/api/chat"
    assert json.loads(request.content) == reader.request(CASE, INDEX)
    assert votes == {
        "p7": reader.Reading(line=2, relation="supports"),
        "p3": reader.Reading(line=1, relation="cites"),
    }
    assert usage == USAGE
    attrs = trace_attributes(root)
    assert attrs["gen_ai.usage.input_tokens"] == 19
    assert attrs["gen_ai.usage.output_tokens"] == 7


@pytest.mark.parametrize(
    ("counts", "expected"),
    [
        ({}, {}),
        ({"prompt_eval_count": 0, "eval_count": True}, {"input_tokens": 0}),
        ({"prompt_eval_count": -1, "eval_count": 8}, {"output_tokens": 8}),
        ({"prompt_eval_count": "3", "eval_count": 2.0}, {}),
    ],
)
async def test_usage_accepts_only_nonnegative_integers_and_stop_reason_is_optional(
    ollama, counts, expected
):
    body = {"model": MODEL, "done": True, "message": {"content": CONTENT}, **counts}
    ollama.return_value = httpx.Response(200, json=body)
    with telemetry.investigation("echoproof") as root:
        _, usage = await reader.read(CASE, INDEX)
    assert usage == expected
    attrs = trace_attributes(root)
    for key in ("input_tokens", "output_tokens"):
        assert attrs.get(f"gen_ai.usage.{key}") == expected.get(key)


@pytest.mark.parametrize(
    "body",
    [
        b"\xff",
        b'{"private-incomplete":',
        b"[]",
        b"{}",
        b"[" * 3000 + b"]" * 3000,
        b'{"done":false,' + json.dumps(envelope()).encode()[1:],
        json.dumps(envelope()).replace('"content":', '"content":null,"content":').encode(),
        json.dumps(envelope(model="private-other")).encode(),
        json.dumps(envelope(done=False)).encode(),
        json.dumps(envelope(done=1)).encode(),
        json.dumps(envelope(done_reason="length")).encode(),
        json.dumps(envelope(done_reason="private-error")).encode(),
    ],
    ids=[
        "bad-encoding",
        "truncated",
        "array",
        "missing-fields",
        "deep-nesting",
        "duplicate-done",
        "duplicate-content",
        "other-model",
        "still-running",
        "numeric-done",
        "token-limit",
        "unknown-stop",
    ],
)
async def test_malformed_or_incomplete_envelope_cannot_supply_usage(ollama, body):
    ollama.return_value = httpx.Response(200, content=body)
    with telemetry.investigation("echoproof") as root, pytest.raises(InvalidOutput) as caught:
        await reader.read(CASE, INDEX)
    assert caught.value.usage == {}
    attrs = trace_attributes(root, "invalid_plan")
    assert not any(key.startswith("gen_ai.usage.") for key in attrs)


@pytest.mark.parametrize(
    "message",
    [
        None,
        [],
        {},
        {"content": {"p7": RESULT, "p3": CITATION}},
        {"content": "private-model-output"},
        {"content": "{}"},
        {"content": json.dumps({"p7": RESULT, "p3": RESULT})},
        {"content": '{"p7":null,' + CONTENT[1:]},
        {"content": CONTENT.replace('"line":', '"line":0,"line":', 1)},
        {"content": CONTENT.replace('"relation":', '"relation":null,"relation":', 1)},
    ],
)
async def test_invalid_message_retains_usage_without_exposing_content(ollama, message):
    ollama.return_value = httpx.Response(200, json=envelope(message=message))
    with telemetry.investigation("echoproof") as root, pytest.raises(InvalidOutput) as caught:
        await reader.read(CASE, INDEX)
    assert caught.value.usage == USAGE
    assert "private-" not in str(caught.value)
    attrs = trace_attributes(root, "invalid_plan")
    assert attrs["gen_ai.usage.input_tokens"] == 19
    assert attrs["gen_ai.usage.output_tokens"] == 7


@pytest.mark.parametrize(
    ("exception", "code"),
    [
        (httpx.ReadTimeout, "timeout"),
        (httpx.ConnectError, "model_unavailable"),
        (httpx.HTTPStatusError, "model_unavailable"),
        (asyncio.CancelledError, "cancelled"),
    ],
)
async def test_transport_failures_propagate_and_trace_only_error_code(ollama, exception, code):
    if exception is httpx.HTTPStatusError:
        ollama.return_value = httpx.Response(503, text="private-error-body")
    else:
        ollama.side_effect = exception("private-network-detail")
    with telemetry.investigation("echoproof") as root, pytest.raises(exception):
        await reader.read(CASE, INDEX)
    ollama.assert_called_once()
    attrs = trace_attributes(root, code)
    assert not any(key.startswith("gen_ai.usage.") for key in attrs)
