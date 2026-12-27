"""A local counterfactual review, independent of the original agent verdict."""

import asyncio
import re
from typing import Any

from . import telemetry
from .applicability import _found, _tokens, bind, requirements, uncertain
from .columns import columns, paired_match
from .evidence import (
    ACTION,
    ATTRIBUTION,
    OWN_ACTION,
    Archive,
    _foreign_method,
    attributed_source,
    has_method,
    page_identity,
    run_code,
)
from .extract import Choice, Index, Selection, extract, sentences
from .ledger import Ledger
from .schema import Case, Passage
from .scope import _STATISTICS, _direction, figures, scope_check, version_mismatch

Decision = dict[str, list[str]]
_TEST = re.compile(
    r"\b(?:experiments?|trials?|runs?|benchmark(?:s|ing)?|measurements?|observed|test(?:ing)?|evaluat(?:ion|ing)|samples?|workloads?|iterations?|comparison|compared|record(?:s|ing)?|averaged|using)\b",
    re.IGNORECASE,
)
_NON_RESULT = re.compile(
    r"\b(?:could|expects?|expected|may|target(?:s|ed)?|aim(?:s|ed)?|planned|forecast|projection|projected|predicted|simulate[d]? a possible|no (?:new |independent )?(?:measurement|test|trial)|did not|not measured|untested|would|not tested|not run|unknown)\b",
    re.IGNORECASE,
)
_CREDIT = re.compile(
    r"\b(?:reuses?|reused|summari[sz](?:ed|es)|reprinted|repeated the (?:figure|claim)|quoted|recaps?|announcement|relays?|press release|newsletter|reported by|according to|from another|data from)\b",
    re.IGNORECASE,
)
_STOP = {
    "the",
    "that",
    "with",
    "for",
    "from",
    "this",
    "than",
    "was",
    "were",
    "and",
    "has",
    "measured",
    "results",
    "compared",
    "test",
    "faster",
    "slower",
    "increased",
    "reduced",
    "more",
    "less",
    "about",
    "its",
    "using",
    "based",
    "under",
    "between",
    "during",
    "after",
}


def terms(text: str) -> set[str]:
    return set(re.findall(r"[a-z][a-z0-9_-]{2,}", text.lower())) - _STOP


# A named workload can be separated from its version or number by words
# describing the method. Keep the actual names, statistics and units mandatory.
_GENERIC = frozenset(
    [
        "a",
        "an",
        "the",
        "in",
        "for",
        "to",
        "of",
        "on",
        "from",
        "by",
        "or",
        "and",
        "at",
        "with",
        "during",
        "than",
        "was",
        "were",
        "is",
        "are",
        "has",
        "had",
        "that",
        "this",
        "its",
        "when",
        "which",
        "as",
        "over",
        "against",
        "version",
        "versions",
        "data",
        "result",
        "results",
        "use",
        "used",
        "file",
        "files",
        "supercomputer",
        "processor",
        "did",
        "it",
        "each",
        "test",
        "tests",
        "tested",
        "testing",
        "benchmark",
        "benchmarks",
        "measured",
        "measurements",
        "achieved",
        "delivered",
        "compared",
        "comparison",
        "faster",
        "slower",
        "higher",
        "lower",
        "speedup",
        "performance",
        "more",
        "less",
        "about",
        "approximately",
        "around",
        "roughly",
        "reached",
        "took",
        "times",
        "after",
        "before",
    ]
)
_PUNCT = re.compile(r"[^\W_]+(?:[.][0-9]+)*", re.UNICODE)
_OPPOSITE = re.compile(
    r"\b(?:not|never|rather than|instead of|except|unlike|without|didn't|excluded|unsupported|unavailable|planned|only supports?|compatible with|discussed|untested|per watt|at most|up to|at least)\b",
    re.IGNORECASE,
)
_SPLIT_RESULT = re.compile(r"\b(?:but|although|while|whereas|otherwise|yet)\b|;", re.IGNORECASE)
_QUANTITY = re.compile(
    r"(?<![\w.])(\d+(?:\.\d+)?)\s*(exaflops|petaflops|teraflops|gflops|tflops|fps|joules?|kwh|watts?|points?|tokens?/s|ops/s)\b",
    re.IGNORECASE,
)


def anchors(text: str) -> set[str]:
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text.casefold())
    text = re.sub(r"\b(?:best|shortest|fastest)\b", "fastest", text)
    text = re.sub(r"\b(?:no-op|unchanged)\b", "unchanged", text)
    text = re.sub(r"\bbuilds\b", "build", text)
    text = re.sub(r"\b([a-z]) source files?\b", r"\1 files", text)
    text = re.sub(r"\b(?:rendering|render)\b", "render", text)
    text = re.sub(r"\b(?:sec|seconds?)\b", "seconds", text)
    return set(_PUNCT.findall(text)) - _GENERIC


def measurement_match(case: Case, method: str, window: str, result: str) -> bool:
    """Fallback for interleaved benchmark names. Never infer a new scale or sign."""
    claim = case.claim
    if (
        _OPPOSITE.search(window)
        or _OPPOSITE.search(claim)
        or _SPLIT_RESULT.search(result)
        or not (
            ACTION.search(method)
            or re.search(r"\b(?:test|benchmark|experiments|runs)\b", method, re.IGNORECASE)
        )
    ):
        return False
    # Example: "X benchmark" versus "X 3.2 test". All informative terms and
    # every number must still appear in the evidence supplied by the selector.
    required = anchors(claim)
    if len(required) < 3 or not required <= anchors(window):
        return False
    # Allow ordered hardware comparisons only when both targets are in
    # the selected result. Other deployment constraints still require bind().
    if any(
        c.kind != "workload"
        and not (
            case.scope == "direction"
            and c.kind == "hardware"
            and _found(c, result, _tokens(result))
        )
        for c in requirements(claim)
    ):
        return False
    if re.search(
        r"\b(?:every|any|all|always|typically|peak|p\d+|mean|average|median)\b",
        claim,
        re.IGNORECASE,
    ):
        return False
    if case.scope == "direction":
        # Require an explicit, ordered comparison between two identifiable
        # subjects. Higher performance is a gain; a higher duration is not.
        m = re.fullmatch(
            r"(.+?) (?:delivered |had |showed )?higher (.+?) performance than (.+?)(?: in | on | under |[.?]?$).*",
            claim,
            re.IGNORECASE,
        )
        if not m or not anchors(m[2]) <= anchors(window):
            return False
        marker = re.search(
            r"\b(?:beat|outperformed|came out ahead|scored higher than|outscored|surpassed)\b",
            result,
            re.IGNORECASE,
        )
        if not marker or re.search(
            r"\b(?:per|slower|lower|worse|memory|power|energy)\b", result, re.IGNORECASE
        ):
            return False
        left, right = anchors(m[1]), anchors(m[3])
        return bool(
            left - right
            and right - left
            and left <= anchors(result[: marker.start()])
            and right <= anchors(result[marker.end() :])
        )
    if _direction(claim.lower()) or re.search(
        r"\b(?:gain|faster|slower|speedup|improv\w*|per|versus|vs|than|more|less)\b",
        claim,
        re.IGNORECASE,
    ):
        return False
    extended = _QUANTITY.findall(claim.casefold())
    if len(extended) == 1 and not figures(claim):
        return extended == _QUANTITY.findall(result.casefold()) and bool(
            anchors(result) & (required - anchors(" ".join(extended[0])))
        )
    # For split table rows, do not mix the two values. Both numbers need
    # their own named column and the same units as in the request.
    pairs = re.compile(
        r"\b(\d+(?:\.\d+)?)\s*(seconds?|ms|minutes?|hours?|mb|gb)\s+(?:for|with|on)\s+([a-z0-9_-]+)\b",
        re.IGNORECASE,
    )
    wanted = pairs.findall(claim.casefold())
    seen = pairs.findall(result.casefold())
    return (
        len(wanted) == len(seen) == 2
        and len({name for _, _, name in wanted}) == 2
        and set(wanted) == set(seen)
        and figures(claim) == figures(result)
    )


def lexical(case: Case, index: Index) -> dict[str, Selection]:
    """An independent sentence ranker. Identical downstream rules for both selectors."""
    choices = {}
    needed = requirements(case.claim)
    for p in case.passages:
        lines = index[p.id]

        def best(scores: list[int]) -> int:
            return scores.index(max(scores)) + 1 if max(scores) > 0 else 0

        method = best([4 * int(bool(ACTION.search(s))) + int(bool(_TEST.search(s))) for s in lines])
        setting = best([sum(bool(_found(c, s, _tokens(s))) for c in needed) for s in lines])
        result = best(
            [
                8 * len(figures(s) & figures(case.claim))
                + 2 * int(bool(figures(s)))
                + 3 * int(bool(_direction(s.lower())))
                + len(terms(case.claim) & terms(s))
                for s in lines
            ]
        )
        relation: Choice = "uncertain"
        if (p.links or ATTRIBUTION.search(p.text)) and not OWN_ACTION.search(p.text):
            relation = "cites"
        elif method and result:
            check = scope_check(case, p)
            window = " ".join(lines[i - 1] for i in sorted({method, setting, result} - {0}))
            if measurement_match(case, lines[method - 1], window, lines[result - 1]):
                relation = "supports"
            elif check and check[0] == "opposes":
                relation = "opposes"
            elif check and check[0] == "irrelevant":
                relation = "different"
            elif (
                not _direction(case.claim.lower())
                or _direction(lines[result - 1].lower())
                or figures(lines[result - 1])
            ):
                relation = "supports"
        choices[p.id] = Selection(method=method, setting=setting, result=result, relation=relation)
    return choices


def direct(groups: list[list[str]], opposing: list[str]) -> Decision:
    return {"support": sorted(g[0] for g in groups), "opposing": sorted(opposing)}


def role(pid: str, d: Decision) -> str | None:
    return next((k for k in d if pid in d[k]), None)


def qualification(case: Case, text: str) -> str | None:
    for pattern in _STATISTICS:
        wanted = re.search(rf"\b(?:{pattern})\b", case.claim, re.IGNORECASE)
        if wanted and not re.search(rf"\b(?:{pattern})\b", text, re.IGNORECASE):
            return f"The measurement does not establish {wanted[0]}."
    if version_mismatch(case.claim, text):
        return "The versions differ from the requested comparison."
    for constraint in requirements(case.claim):
        if not _found(constraint, text, _tokens(text)):
            return f"The selected evidence does not establish {constraint.phrase}."
    return None


def duplicate(p: Passage, q: Passage) -> bool:
    return (
        page_identity(p.url) == page_identity(q.url)
        or p.publisher.casefold() == q.publisher.casefold()
        or (bool(run_code(p)) and run_code(p) == run_code(q))
        or " ".join(p.text.lower().split()) == " ".join(q.text.lower().split())
    )


def barrier(case: Case, p: Passage, s: Selection, lines: list[str], active: Decision) -> str | None:
    if s.relation not in ("supports", "opposes"):
        return "No new direct measurement was identified."
    if not s.result or not s.method:
        return "Both a method and a result sentence are required."
    result = lines[s.result - 1]
    method = lines[s.method - 1]
    if any(duplicate(p, q) for q in case.passages if role(q.id, active)):
        return "A counted source shares the page, publisher, run or wording."
    if (
        (
            p.links
            or ATTRIBUTION.search(p.text)
            or _CREDIT.search(p.text)
            or attributed_source(p, case)
        )
        and not OWN_ACTION.search(method)
    ) or _foreign_method(p, {q.publisher for q in case.passages}):
        return "A citation or another publisher may own the measurement."
    if uncertain(p.text) or _NON_RESULT.search(p.text):
        return "A qualification makes the result uncertain."
    if not (ACTION.search(method) or _TEST.search(method) or has_method(method)):
        return "The method excerpt does not describe an experiment."
    if any(i and abs(i - s.result) > 2 for i in [s.method, s.setting]):
        return "The selected passages are too far apart to bind the setting."
    window = " ".join(lines[i - 1] for i in sorted({s.result, s.setting, s.method} - {0}))
    match = paired_match(case.claim, columns([result], 1)) if case.scope == "exact" else None
    if match is False:
        return "The amount belongs to a different named column."
    if s.relation == "supports" and measurement_match(case, method, window, result):
        return None
    if issue := qualification(case, window):
        return issue
    needed = requirements(case.claim)
    bound = bind(p, needed) if needed else None
    if bound and bound.status != "confirmed":
        return "The test conditions cannot be tied to a single result."
    if bound and result not in bound.text and bound.text not in result:
        return "The selected sentence is not the result bound to these conditions."
    if terms(case.claim) and not terms(case.claim) & terms(window):
        return "The excerpts do not identify the subject of the claim."
    excerpt = p.model_copy(update={"text": window})
    check = scope_check(case, excerpt)
    if case.scope == "exact":
        requested = figures(case.claim)
        actual = figures(result)
        if bound and not requested <= figures(bound.text):
            return "The requested value belongs to a different measurement."
        if match is not True and any(
            kind in {k for k, _ in requested} for kind, _ in actual - requested
        ):
            return "Several quantities share a unit. Check which result applies."
        if not requested or not requested <= actual:
            return "The exact quantity and unit must appear in the result sentence."
    if not figures(result) and not _direction(result.lower()):
        return "No measured quantity or direction was found in the selected result."
    if s.relation == "opposes":
        if not check or check[0] != "opposes":
            return "A comparable measurement in the opposite direction is missing."
    elif check:
        return check[1]
    return None


def compare(
    case: Case, index: Index, baseline: Decision, votes: dict[str, Selection]
) -> dict[str, Any]:
    active = {k: v.copy() for k, v in baseline.items()}
    # Resolve challenges before considering additions. Never let passage order
    # decide which of two overlapping candidates counts as independent.
    checks = []
    challenges = {}
    for p in case.passages:
        before = role(p.id, baseline)
        if (
            before == "support"
            and case.scope == "exact"
            and paired_match(case.claim, columns(index[p.id], votes[p.id].result)) is False
        ):
            challenges[p.id] = (
                "Check the named values. The amount is not paired with the requested subject."
            )
            active[before].remove(p.id)
            continue
        if (
            before
            and votes[p.id].relation in ("different", "cites", "uncertain")
            and (issue := qualification(case, p.text))
        ):
            challenges[p.id] = issue
            active[before].remove(p.id)
    blocks = {
        p.id: barrier(case, p, votes[p.id], index[p.id], active)
        for p in case.passages
        if not role(p.id, baseline)
    }
    eligible = [p for p in case.passages if p.id in blocks and not blocks[p.id]]
    for p in eligible:
        if any(q.id != p.id and duplicate(p, q) for q in eligible):
            blocks[p.id] = "Overlapping candidates need a human check for independence."
    for p in case.passages:
        s = votes[p.id]
        lines = index[p.id]
        before = role(p.id, baseline)
        if before:
            if p.id in challenges:
                action = "challenge"
                reason = challenges[p.id]
            else:
                action = "kept"
                expected = "supports" if before == "support" else "opposes"
                reason = (
                    "The rules and model agree on the source role."
                    if s.relation == expected and s.result
                    else "The prior decision stands. The selected evidence is insufficient to change it."
                )
        elif issue := blocks[p.id]:
            action = "withhold" if s.relation in ("supports", "opposes") else "exclude"
            reason = issue
        else:
            action = "suggest"
            reason = "A method and result passed the excerpt checks. Verify the source before counting it."
            active["support" if s.relation == "supports" else "opposing"].append(p.id)
        checks.append(
            {
                "id": p.id,
                "relation": s.relation,
                "action": action,
                "reason": reason,
                "columns": columns(lines, s.result),
                **{
                    k: lines[i - 1] if i else None
                    for k, i in (("method", s.method), ("setting", s.setting), ("result", s.result))
                },
            }
        )
    return {"assisted": {k: sorted(v) for k, v in active.items()}, "checks": checks}


async def review(case: Case) -> dict[str, Any]:
    ledger = Ledger()
    with telemetry.investigation("review", hosted=False) as root:
        ids = [p.id for p in case.passages]
        root.set_data("echo.scope", case.scope)
        root.set_data("echo.passages", len(ids))
        root.set_data("echo.review_revision", 1)
        start = ledger.now()
        archive = Archive(case, ledger)
        nominations = {p.id: attributed_source(p, case) or p.id for p in archive.search()}
        audit = archive.resolve("echoproof", nominations)
        baseline = direct(audit.groups, audit.opposing)
        elapsed = round(ledger.now() - start, 4)
        index = ledger.tool(
            "index_sentences", ids, lambda: sentences(case), lambda _: "Numbered literal sentences"
        )
        root.set_data("echo.sentences", sum(map(len, index.values())))
        async with asyncio.timeout(155):
            votes, usage = await extract(case, index)
        result = ledger.tool(
            "verify_excerpts",
            ids,
            lambda: compare(case, index, baseline, votes),
            lambda _: "Checked evidence against the claim",
        )
        with telemetry.decision_span("compare_evidence") as span:
            checks = result["checks"]
            for node in (root, span):
                node.set_data(
                    "echo.proposed_changes",
                    sum(c["action"] in ("challenge", "suggest") for c in checks),
                )
                node.set_data("echo.held_back", sum(c["action"] == "withhold" for c in checks))
    return {
        "case_id": case.id,
        "trace_id": root.trace_id,
        "latency_ms": ledger.now(),
        "baseline_ms": elapsed,
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "baseline": baseline,
        "selections": {k: s.model_dump() for k, s in votes.items()},
        **result,
    }
