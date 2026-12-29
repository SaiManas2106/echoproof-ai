"""Private Sentry SDK 3.x spans. Local runs have no DSN or HTTP transport.

The local record contains the same allowlisted spans seen by before_send_span.
Its presence says nothing about delivery to or ingestion by Sentry.
"""

import asyncio
import os
import re
from collections import OrderedDict
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from contextvars import ContextVar
from copy import deepcopy
from pathlib import Path
from threading import RLock
from time import perf_counter_ns, time_ns
from typing import Any, cast
from urllib.parse import urlsplit

import httpx
import sentry_sdk as sdk
from sentry_sdk.envelope import Envelope
from sentry_sdk.traces import Span
from sentry_sdk.transport import HttpTransport
from sentry_sdk.types import SpanJSON

_AGENT = "EchoProof"
_MODEL = "llama3.2:3b"
RELEASE = "echoproof@24"
_ROOT = f"invoke_agent {_AGENT}"
_TOOLS = {
    "search_passages",
    "read_passage",
    "follow_reference",
    "inspect_methods",
    "find_replication",
    "index_sentences",
    "verify_excerpts",
    "check_change",
    "extract_relation",
    "check_incident",
    "compare_benchmarks",
}
_DECISIONS = {"resolve_origins", "validate_claim", "plan", "compare_evidence"}
_CLEANUP = "cleanup_timeout"
_NAMES = {_ROOT, _CLEANUP, f"chat {_MODEL}", *{f"execute_tool {t}" for t in _TOOLS}, *_DECISIONS}
_COUNTS = {
    "echo.cleanup_wait_ms",
    "echo.aligned_candidates",
    "echo.rank_checks",
    "echo.avoided_checks",
    "echo.narrative_matches",
    "echo.reader_bound",
    "gen_ai.usage.input_tokens",
    "gen_ai.usage.output_tokens",
    *{
        f"echo.{k}"
        for k in (
            "cited",
            "measured",
            "version_mismatch",
            "text_checks",
            "text_matches",
            "repaired_references",
            "repaired_methods",
            "foreign_reports",
            "scope_excluded",
            "setting_confirmed",
            "setting_unverified",
            "setting_mismatch",
            "blocked_system",
            "blocked_compiler",
            "blocked_architecture",
            "blocked_runtime",
            "blocked_suite",
            "blocked_workload",
            "blocked_owner",
            "blocked_intervention",
            "blocked_metric",
            "blocked_relation",
            "blocked_hardware",
            "blocked_state",
            "blocked_build",
            "blocked_tier",
            "blocked_capacity",
            "blocked_threading",
            "ambiguous",
            "merged",
            "comparable",
            "unresolved",
            "opposing",
            "documents",
            "passages",
            "origins",
            "references",
            "supported",
            "retries",
            "cycle",
            "rejected",
            "missing",
            "invalid",
            "sentences",
            "selections",
            "proposed_changes",
            "held_back",
            "review_revision",
            "quantity_anchors",
            "verified_matches",
            "reader_matches",
            "reader_abstained",
            "reader_conflict",
            "disagreement",
            "calculation_preserved",
            "unsupported_format",
            "review_leads",
            "lead_votes",
            "quantity_conflicts",
            "metric_holds",
            "calculated",
            "manual_matches",
            "order_checks",
            "order_agreement",
        )
    },
}
_ENUMS = {
    "echo.evidence_gate": {
        "existing",
        "exact",
        "joined",
        "review",
        "ambiguous",
        "blocked",
        "unmatched",
    },
    "echo.alignment": {"match", "uncertain", "different", "ambiguous", "skipped", "literal"},
    "echo.semantic_pick": {"a", "b", "none", "skipped"},
    "echo.reader_pick": {"a", "b", "none"},
    "echo.final_pick": {"a", "b", "none"},
    "echo.example": {
        "provision_delta",
        "provision_endpoint",
        "database_delta",
        "city_scope",
        "index_delta",
        "index_endpoint",
    },
    "echo.decision_reason": {
        "verified_only",
        "reader_link",
        "order_match",
        "joint_match",
        "multiple",
        "reader_uncertain",
        "scope_unverified",
        "quantity_mismatch",
        "insufficient",
    },
    "error.type": {"timeout", "model_unavailable", "invalid_plan", "cancelled", "internal"},
    "echo.policy": {"conventional", "prompted", "links", "echoproof", "review"},
    "echo.mode": {"local", "hosted"},
    "echo.verdict": {"corroborated", "single", "unresolved", "disputed"},
    "echo.action": {"inspect", "follow", "abstain", "search", "stop"},
    "echo.phase": {"rank", "align", "link", "lead", "read", "plan", "audit", "extract", "compare"},
    "echo.scope": {"exact", "direction"},
    "echo.source_check": {"benchmark", "incident", "standard"},
    "echo.review_route": {"joint", "hold", "two_orders", "calculation"},
    "gen_ai.operation.name": {"invoke_agent", "execute_tool", "chat"},
    "gen_ai.agent.name": {_AGENT},
    "gen_ai.provider.name": {"ollama"},
    "gen_ai.request.model": {_MODEL},
    "gen_ai.response.model": {_MODEL},
    "gen_ai.tool.name": _TOOLS,
    "sentry.op": {
        "gen_ai.invoke_agent",
        "gen_ai.execute_tool",
        "gen_ai.chat",
        "echo.decision",
        "echo.cleanup",
    },
    "sentry.origin": {"manual"},
    "sentry.trace_lifecycle": {"stream"},
    "sentry.sdk.name": {"sentry.python"},
    "sentry.sdk.version": {sdk.VERSION},
    "sentry.environment": {"demo"},
    "sentry.release": {
        "echoproof@1",
        "echoproof@2",
        "echoproof@3",
        "echoproof@4",
        "echoproof@5",
        "echoproof@6",
        "echoproof@7",
        "echoproof@8",
        "echoproof@9",
        "echoproof@10",
        "echoproof@11",
        "echoproof@12",
        "echoproof@13",
        "echoproof@14",
        "echoproof@15",
        "echoproof@16",
        "echoproof@17",
        "echoproof@18",
        "echoproof@19",
        "echoproof@20",
        "echoproof@21",
        "echoproof@22",
        "echoproof@23",
        RELEASE,
    },
    "sentry.segment.name": {_ROOT, _CLEANUP},
    "sentry.segment.name.source": {"custom"},
    "sentry.platform": {"python"},
}
_FIELDS = {
    "trace_id",
    "span_id",
    "parent_span_id",
    "name",
    "status",
    "is_segment",
    "start_timestamp",
    "end_timestamp",
    "attributes",
}
_lock = RLock()
_recent: OrderedDict[str, list[dict[str, Any]]] = OrderedDict()
_client: sdk.Client | None = None
_active = 0
_root: ContextVar[tuple[Span, int] | None] = ContextVar("echo_root", default=None)


def _permitted(key: str, value: object) -> bool:
    if key == "echo.recovered":
        return type(value) is int and value in (0, 1)
    if key in _COUNTS:
        return type(value) is int and value >= 0
    if type(value) is not str:
        return False
    if key == "sentry.segment.id":
        return bool(re.fullmatch("[0-9a-f]{16}", value))
    return value in _ENUMS.get(key, set())


def _scrub(span: SpanJSON, hint: object) -> SpanJSON:
    result = cast(SpanJSON, {k: v for k, v in span.items() if k in _FIELDS})
    result["attributes"] = {k: v for k, v in span.get("attributes", {}).items() if _permitted(k, v)}
    if result["name"] not in _NAMES:
        result["name"] = "filtered"
        return result
    # SDK mutates its own span dictionaries after this hook. Keep just a snapshot.
    with _lock:
        _recent.setdefault(result["trace_id"], []).append(deepcopy(dict(result)))
        if len(_recent) > 128:
            _recent.popitem(last=False)
    return result


class _SpanHTTP(HttpTransport):
    """Fail closed if the SDK restores an unfiltered span after a hook error."""

    # The CLI stops on the first known drop. Never log headers, bodies or DSNs.
    dropped: str | None = None

    def on_dropped_event(self, _reason: str) -> None:
        self.dropped = (
            _reason
            if re.fullmatch(r"invalid_batch|network|status_[0-9]{3}|full_queue", _reason)
            else "sdk_drop"
        )

    def _valid_batch(self, envelope: Envelope) -> bool:
        context = envelope.headers.get("trace") or {}
        trace_id = context.get("trace_id")
        if (
            not trace_id
            or not self.parsed_dsn
            or context.get("public_key") != self.parsed_dsn.public_key
            or context.get("sampled") != "true"
            or not envelope.items
        ):
            return False
        for item in envelope.items:
            payload = item.payload.json
            if (
                item.type != "span"
                or not payload
                or payload.get("version") != 2
                or not payload.get("items")
            ):
                return False
            for row in payload["items"]:
                if (
                    row.get("trace_id") != trace_id
                    or row.get("name") not in _NAMES
                    or row.keys() - _FIELDS
                    or row.get("status") not in ("ok", "error")
                    or not isinstance(row.get("attributes"), dict)
                ):
                    return False
                if any(
                    not isinstance(attr, dict)
                    or attr.keys() != {"type", "value"}
                    or not _permitted(k, attr["value"])
                    or attr["type"] != ("integer" if type(attr["value"]) is int else "string")
                    for k, attr in row["attributes"].items()
                ):
                    return False
        return True

    def capture_envelope(self, envelope: Envelope) -> None:
        if not self._valid_batch(envelope):
            self.on_dropped_event("invalid_batch")
            return
        super().capture_envelope(envelope)


def _dsn(entered: str | None = None) -> str:
    value = entered.strip() if entered is not None else os.getenv("ECHOPROOF_DSN", "").strip()
    if entered is None and not value:
        path = Path.home() / ".echoproof" / "sentry-dsn.txt"
        try:
            value = path.read_text(encoding="utf-8-sig").strip()
        except (OSError, UnicodeError):
            raise RuntimeError(
                "Set ECHOPROOF_DSN or ~/.echoproof/sentry-dsn.txt privately."
            ) from None
    try:
        parts = urlsplit(value)
        if (
            parts.scheme != "https"
            or not parts.username
            or parts.password
            or not parts.hostname
            or parts.query
            or parts.fragment
            or not parts.path.strip("/").isdigit()
            or any(c.isspace() for c in value)
        ):
            raise ValueError
    except ValueError:
        raise RuntimeError("Invalid Sentry project DSN. Check local configuration.") from None
    return value


def configure(hosted: bool = False, *, entered_dsn: str | None = None) -> None:
    """Configure before starting workers. Ignore ambient SENTRY_DSN even in hosted mode."""
    global _client
    with _lock:
        dsn = _dsn(entered_dsn) if hosted else ""
        if _client is not None and _client.options["dsn"] == dsn:
            return
        if _active:
            raise RuntimeError("Cannot change Sentry client during an active investigation")
        try:
            client = sdk.Client(
                dsn=dsn,
                transport=_SpanHTTP if hosted else None,
                traces_sample_rate=1.0,
                trace_propagation_targets=[],
                default_integrations=False,
                auto_enabling_integrations=False,
                auto_session_tracking=False,
                enable_backpressure_handling=False,
                send_client_reports=False,
                debug=False,
                spotlight=False,
                release=RELEASE,
                environment="demo",
                server_name="",
                data_collection={
                    "user_info": False,
                    "stack_frame_variables": False,
                    "http_bodies": [],
                    "frame_context_lines": 0,
                    "gen_ai": {"inputs": False, "outputs": False},
                },
                before_send_span=_scrub,
                before_send=lambda event, hint: None,
                before_send_log=lambda event, hint: None,
                before_send_metric=lambda event, hint: None,
            )
        except ValueError:
            raise RuntimeError("Could not initialize Sentry. Check local configuration.") from None
        if _client is not None:
            _client.close()
        _client = client


@contextmanager
def _selected_client(hosted: bool) -> Iterator[sdk.Client]:
    """Reserve this exact client across awaits without holding a thread lock."""
    global _active
    with _lock:
        if _client is None:
            configure()  # A first call can only initialize local capture.
        client = _client
        if (
            client is None
            or bool(client.options["dsn"]) is not hosted
            or (hosted and not isinstance(client.transport, _SpanHTTP))
            or (not hosted and client.transport is not None)
        ):
            raise RuntimeError("Requested trace mode differs from the configured Sentry client")
        _active += 1
    try:
        yield client
    finally:
        with _lock:
            _active -= 1


def get_event(trace_id: str) -> dict[str, Any] | None:
    """Return a private copy of a recent SDK trace in start order, root first."""
    with _lock:
        if trace_id not in _recent:
            return None
        spans = deepcopy(_recent[trace_id])
    spans.sort(key=lambda s: (not s["is_segment"], s["start_timestamp"]))
    return {"trace_id": trace_id, "spans": spans}


def flush() -> str | None:
    """Return a known transport failure, if any. Success still needs a Sentry lookup."""
    if _client is not None:
        with sdk.new_scope() as scope:
            scope.set_client(_client)
            _client.flush(timeout=10)
            if isinstance(_client.transport, _SpanHTTP):
                return _client.transport.dropped
    return None


class Record:
    """Expose typed audit counters without accepting free text."""

    def __init__(self, span: Span):
        self._span = span
        self.trace_id = span.trace_id
        self.span_id = span.span_id

    def set_data(self, key: str, value: object) -> None:
        if isinstance(value, (str, int)) and _permitted(key, value):
            self._span.set_attribute(key, value)

    def set_status(self, status: str) -> None:
        if status not in ("ok", "error"):
            raise ValueError("Invalid span status")
        self._span.status = status


def _now(anchor_ns: int) -> float:
    return (anchor_ns + perf_counter_ns()) / 1_000_000_000


def _error_code(exc: BaseException) -> str:
    # Never send exception messages, user-defined type names, or response bodies.
    from .model import InvalidOutput

    if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
        return "timeout"
    if isinstance(exc, asyncio.CancelledError):
        return "cancelled"
    if isinstance(exc, InvalidOutput):
        return "invalid_plan"
    if isinstance(exc, httpx.HTTPError):
        return "model_unavailable"
    return "internal"


@contextmanager
def _timed(
    name: str, attributes: dict[str, str], parent: Span | None, anchor_ns: int
) -> Iterator[Span]:
    # Use one UTC sample plus monotonic offsets for the entire tree. Independent
    # wall-clock reads can otherwise invert sub-millisecond nested timestamps.
    span = sdk.start_span(
        name=name, attributes=attributes, parent_span=parent, start_timestamp=_now(anchor_ns)
    )
    try:
        yield span
    except BaseException as exc:
        span.status = "error"
        span.set_attribute("error.type", _error_code(exc))
        raise
    finally:
        if span.status == "error" and "error.type" not in span.get_attributes():
            span.set_attribute("error.type", "internal")
        span.end(end_timestamp=_now(anchor_ns))


def record_cleanup_timeout(waited_ms: int) -> str:
    """Emit a local diagnostic immediately, even if the investigation never finishes."""
    with _selected_client(False) as client, sdk.isolation_scope():
        scope = sdk.get_current_scope()
        scope.set_client(client)
        scope.set_new_propagation_context()
        with _timed(
            _CLEANUP,
            {
                "sentry.op": "echo.cleanup",
                "echo.mode": "local",
                "error.type": "timeout",
            },
            None,
            time_ns() - perf_counter_ns(),
        ) as span:
            span.set_attribute("echo.cleanup_wait_ms", waited_ms)
            span.status = "error"
            return span.trace_id


@contextmanager
def investigation(policy: str, *, hosted: bool = False) -> Iterator[Record]:
    if not _permitted("echo.policy", policy):
        raise ValueError("Invalid policy")
    with _selected_client(hosted) as client, sdk.isolation_scope():
        scope = sdk.get_current_scope()
        scope.set_client(client)
        scope.set_new_propagation_context()
        anchor_ns = time_ns() - perf_counter_ns()
        with _timed(
            name=_ROOT,
            parent=None,
            anchor_ns=anchor_ns,
            attributes={
                "sentry.op": "gen_ai.invoke_agent",
                "gen_ai.operation.name": "invoke_agent",
                "gen_ai.agent.name": _AGENT,
                "echo.policy": policy,
                "echo.mode": "hosted" if hosted else "local",
            },
        ) as span:
            # The SDK worker has no access to our request-scoped client. Freeze
            # sampling metadata here, before even the first tool can be flushed.
            scope.get_baggage()
            token = _root.set((span, anchor_ns))
            try:
                yield Record(span)
            finally:
                _root.reset(token)


@contextmanager
def _child(name: str, attributes: dict[str, str]) -> Iterator[Record]:
    parent = _root.get()
    # Detached asyncio tasks inherit context variables. A completed investigation
    # must not acquire more children when such a task wakes up.
    if parent is None or parent[0].end_timestamp is not None:
        raise RuntimeError("No active investigation")
    if name not in _NAMES:
        raise ValueError("Unknown span")
    # Explicit parent keeps model and tool calls siblings, even across asyncio tasks.
    with (
        sdk.new_scope(),
        _timed(name, attributes, parent[0], parent[1]) as span,
    ):
        yield Record(span)


def model_span(model: str) -> AbstractContextManager[Record]:
    return _child(
        f"chat {model}",
        {
            "sentry.op": "gen_ai.chat",
            "gen_ai.operation.name": "chat",
            "gen_ai.provider.name": "ollama",
            "gen_ai.request.model": model,
            "gen_ai.agent.name": _AGENT,
        },
    )


def tool_span(name: str) -> AbstractContextManager[Record]:
    return _child(
        f"execute_tool {name}",
        {
            "sentry.op": "gen_ai.execute_tool",
            "gen_ai.operation.name": "execute_tool",
            "gen_ai.tool.name": name,
            "gen_ai.agent.name": _AGENT,
        },
    )


def decision_span(name: str) -> AbstractContextManager[Record]:
    if name not in _DECISIONS:
        raise ValueError("Unknown decision")
    return _child(name, {"sentry.op": "echo.decision"})
