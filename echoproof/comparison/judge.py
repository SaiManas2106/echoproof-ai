"""Comparable experimental evidence, always a review overlay."""

import re
from dataclasses import dataclass
from typing import Any

from ..columns import _AMOUNT, columns, measurement, paired_match
from ..evidence import ACTION, ATTRIBUTION, OWN_ACTION, _foreign_method, has_method
from ..extract import Index
from ..schema import Case, Passage
from ..semantic import Decision, duplicate
from .alignment import (
    _NEG,
    _SPEC,
    _STATS,
    Arithmetic,
    Fit,
    align,
    arithmetic,
    compare_sign,
    outcomes,
    quantities,
    sign,
    words,
)
from .reader import Reading

_NONE = "unresolved"
_OWN = re.compile(r"\b(?:we|i|our (?:team|lab|test|trial|benchmark))\b", re.IGNORECASE)
_TEST = re.compile(
    r"\b(?:recorded|observed|logged|scored|sent|primed|collected|repeated|encoded|timed|tests?|trials?|ran|exercised|sampled|sample|workload|monitored|measured|built|profiled|benchmarks?|compared|experiment|executed|installed|launched|replayed|sampled|runs|averaged|checked|set up|configured|measuring|testing|link(?:ed|ing)|unpacked|loaded|generated|evaluated)\b",
    re.IGNORECASE,
)
_CREDIT = re.compile(
    r"\b(?:according to|(?:the )?(?:blog|article|post|team|release) (?:says|states)|reported by|figure from|numbers from|republished|reprinted|quotes?|quoting|echoed|repeated the (?:figure|claim)|based on|cites?|summari[sz](?:ed|es)|no (?:new |independent )?(?:measurements?|runs?|tests?)|did not (?:run|test|measure)|neither tested|the authors reported|relays?|attributes?|recaps?|cited|press release)\b",
    re.IGNORECASE,
)
_FACT = re.compile(
    r"\b(?:used|reached|scored|logged|recorded|produced|was|were|took|achieved|delivered|ran|reported|needed|averaged|measured|sustained|served|showed|put|totalled|finished|lasted|marked|held|clocked|hit|attained|fell|rose|reduced|dropped)\b",
    re.IGNORECASE,
)
_REPEAT = re.compile(
    r"\b(?:independently|replicated|own (?:test|run|measurements?|lab|sample|hardware|machine|server|devices?|[\w-]+ handsets)|reran|repeated (?:the|their) (?:test|benchmark|experiment))\b",
    re.IGNORECASE,
)
_INFO = re.compile(
    r"\b(?:compatib\w*|mentioned|documentation|available|tested only|yet to|plan to|next release|will|supports?|can run|proposed|simulated estimate|future|also works)\b",
    re.IGNORECASE,
)
_GUARDS = {
    "twosided",
    "wiretotal",
    "median",
    "geomean",
    "mean",
    "peak",
    "p90",
    "p95",
    "p99",
    "minimum",
    "warmcache",
    "coldcache",
    "firstpass",
    "secondpass",
    "cold",
    "warm",
    "fcp",
    "firstpaint",
    "heap",
    "resident",
    "read",
    "write",
    "upload",
    "download",
    "insertion",
    "search",
    "debug",
    "release",
    "cleanbuild",
    "incremental",
    "enabled",
    "disabled",
    "arm64",
    "x86_64",
    "macos",
    "windows",
    "linux",
    "android",
    "ios",
    "cpu",
    "gpu",
    "latency",
    "throughput",
    "memory",
    "startup",
    "build",
    "render",
}
_PAIRS = [
    {"read", "write"},
    {"upload", "download"},
    {"firstpass", "secondpass"},
    {"warm", "cold"},
    {"warmcache", "coldcache"},
    {"debug", "release"},
    {"insertion", "search"},
    {"fcp", "firstpaint"},
    {"heap", "resident"},
    {"enabled", "disabled"},
    {"arm64", "x86_64"},
    {"windows", "linux", "android", "macos", "ios"},
    {"latency", "throughput", "memory"},
    _STATS - {"peak"},
]


@dataclass(frozen=True)
class Finding:
    role: str
    reason: str
    line: int
    fit: Fit
    calculation: str | None


def ownership(case: Case, p: Passage) -> str | None:
    owned = bool(OWN_ACTION.search(p.text) or (_OWN.search(p.text) and _TEST.search(p.text)))
    if _foreign_method(p, {q.publisher for q in case.passages}):
        return "The passage attributes the test to another publisher."
    if (p.links or _CREDIT.search(p.text) or ATTRIBUTION.search(p.text)) and not (
        owned and _REPEAT.search(p.text)
    ):
        return "A citation needs a separate experiment before it can count."
    if not (_TEST.search(p.text) or ACTION.search(p.text) or has_method(p.text)):
        return "No experiment or measurement method was identified."
    return None


def best_line(claim: str, lines: list[str]) -> int:
    wanted = words(claim)
    target = outcomes(claim)

    def score(i: int) -> float:
        text = lines[i - 1]
        tokens = words(text)
        values = quantities(text)
        hits = wanted & tokens
        return (
            8 * len(target & values)
            + 6 * bool(sign(text))
            + 5 * bool(values)
            + 4 * bool(columns([text], 1))
            + 3 * len(hits & (_STATS | {"warmcache", "coldcache", "firstpass", "secondpass"}))
            + len(hits & _GUARDS)
            + len(hits) / max(1, len(wanted))
            - 6 * int(bool(_SPEC.search(text) or _INFO.search(text)))
        )

    return max(range(1, len(lines) + 1), key=score)


def context(lines: list[str], i: int, claim: str) -> str:
    """Only carry settings from setup sentences, never from a sibling result."""
    if len(lines) == 1:
        return lines[0]
    related = [lines[i - 1]]
    for j in range(i - 2, max(-1, i - 4), -1):
        previous = lines[j]
        if _INFO.search(previous) or _SPEC.search(previous):
            break
        if sign(previous) or (quantities(previous) and not _TEST.search(previous)):
            break
        related.insert(0, previous)
    return " ".join(related)


def named_values(claim: str, result: str) -> bool | None:
    rows = columns([result], 1)
    if not rows:
        return None
    numbers = list(_AMOUNT.finditer(claim))
    subjects = []
    for row in rows:
        hit = re.search(
            r"(?<![\w-])" + re.escape(row["label"]) + r"(?![\w-])", claim, re.IGNORECASE
        )
        if hit:
            subjects.append((hit, row))
    if numbers and len(subjects) == len(numbers):
        bindings = {}
        for hit, row in subjects:
            attached = [
                m
                for m in numbers
                if m.end() <= hit.start()
                and re.fullmatch(
                    r"\s+(?:of [\w -]{1,35} )?(?:for|with|on|using|under)\s+(?:the )?",
                    claim[m.end() : hit.start()],
                    re.IGNORECASE,
                )
            ]
            if not attached:
                attached = [
                    m
                    for m in numbers
                    if m.start() >= hit.end()
                    and not any(hit.end() < h.start() < m.start() for h, _ in subjects)
                ]
            if len(attached) != 1 or attached[0].start() in bindings:
                return None
            bindings[attached[0].start()] = measurement(row["value"]) == measurement(attached[0][0])
        return all(bindings.values())
    return paired_match(claim, rows)


def local_block(claim: str, lines: list[str], i: int, calc: Arithmetic | None) -> str:
    result = lines[i - 1]
    if _SPEC.search(result) or _NEG.search(result) and "unchanged" not in result.lower():
        return "An uncertain or negated result needs a manual check."
    wanted = words(claim)
    full = " ".join(lines)
    if "wiretotal" in wanted and re.search(
        r"\b(?:payload only|only (?:the )?payload|before (?:adding|the transport)|excluding|does not include|omitted|without (?:overhead|padding|framing|headers))\b",
        full,
        re.IGNORECASE,
    ):
        return "Payload-only counts do not establish total transferred bytes."
    if re.search(r"\b(?:including|includes?)\s+", claim, re.IGNORECASE):
        requested = words(re.split(r"\binclud(?:ing|es?)\s+", claim, flags=re.IGNORECASE)[1])
        for before in re.finditer(
            r"\b(?:before|excluding|leav\w* out|without|omitted)\s+([^.;]+)", full, re.IGNORECASE
        ):
            if requested & words(before[1]):
                return "A requested component was excluded from the measurement."
    seen = words(result)
    window = words(context(lines, i, claim))
    if "enabled" in wanted and re.search(
        r"\bwith and without\b", context(lines, i, claim), re.IGNORECASE
    ):
        window.add("enabled")
    for group in _PAIRS:
        request = wanted & group
        if (
            request
            and request != group
            and ((seen & group) - request)
            and (not request <= seen or not calc)
        ):
            return "The selected result mixes or changes the requested metric or setting."
    for term in sorted((wanted & _GUARDS) - window):
        # A leading method sentence can establish a shared operation across
        # several named comparisons, unless a different operation is present.
        operations = {
            "search",
            "insertion",
            "read",
            "write",
            "upload",
            "download",
            "build",
            "render",
        }
        if (
            calc
            and term in operations
            and _TEST.search(lines[0])
            and not quantities(lines[0])
            and term in words(lines[0])
            and words(full) & operations == {term}
        ):
            continue
        if term in {"enabled", "disabled"} and "off" in result and "on" in result:
            continue
        return "The selected result does not establish " + term + "."
    expected = outcomes(claim)
    actual = quantities(result)
    if expected and not expected <= actual:
        return "The requested amount must belong to this result sentence."
    if case_specific := expected & actual:
        same_unit = {k for k, _ in case_specific}
        other = any(k in same_unit for k, _ in actual - expected)
        matched = named_values(claim, result)
        if calc and calc.role in ("opposes", "supports"):
            return ""
        if (matched is False and not (calc and calc.role == "opposes")) or (
            other and matched is not True
        ):
            return "Multiple values cannot be assigned to the requested subject."
    return ""


def judge(case: Case, p: Passage, lines: list[str], vote: Reading | None = None) -> Finding:
    i = vote.line if vote and vote.line else best_line(case.claim, lines)
    result = lines[i - 1]
    fit = align(case, p.text)
    calc = arithmetic(case, [result])

    def make(reason: str, role: str = _NONE) -> Finding:
        return Finding(role, reason, i, fit, calc.note if calc else None)

    refusal = ownership(case, p) or fit.reason or local_block(case.claim, lines, i, calc)
    if refusal:
        return make(refusal)
    if len(fit.anchors) < 2 and fit.overlap < 1:
        return make("Too few matching details to identify the same experiment.")
    if case.scope == "exact" and not outcomes(case.claim):
        return make("No recognized unit for this exact comparison.")
    if not (sign(result) or quantities(result) or re.search(r"\d\s*(?:[x%]|\u00d7)", result)):
        return make("The selected sentence has no measured outcome.")
    # Safeguard against reassigning an observation to an unmentioned product.
    for missing in fit.gaps:
        if (
            re.search(rf"(?<!\w){re.escape(missing.capitalize())}\b", case.claim[1:])
            and len(missing) > 3
        ):
            return make("The report does not name a requested subject.")
    if calc and calc.role != _NONE and fit.overlap >= 0.6:
        if case.scope == "exact" and sign(case.claim) and compare_sign(case.claim, result) < 0:
            return make("The amount and direction need separate verification.")
        return make("The named measurements determine the ordering.", calc.role)
    if calc and calc.role == _NONE and case.scope == "direction":
        return make("Named values alone do not settle this direction.")
    aim = sign(case.claim)
    comparison = compare_sign(case.claim, result)
    evidence = bool(
        quantities(result)
        or _FACT.search(result)
        or _TEST.search(result)
        or (sign(result) and len(lines) > 1)
    )
    if case.scope == "direction" and not aim:
        return make("The requested direction could not be established.")
    if (
        case.scope == "exact"
        and (not aim or any(k == "x" for k, _ in quantities(case.claim)))
        and outcomes(case.claim) <= quantities(result)
    ):
        comparison = 1
    if vote:
        if vote.relation not in ("supports", "opposes") or not vote.line:
            return make("The model did not select a comparable outcome.")
        if vote.relation == "opposes" and comparison != -1:
            return make("No measured reversal confirms the model's objection.")
        if vote.relation == "supports" and comparison < 0:
            return make("The model and the reported direction disagree.")
        if fit.overlap < 0.5 or not evidence:
            return make("Insufficient independent anchors for a model-only reading.")
        if not comparison and not (
            case.scope == "exact" and len(quantities(result)) >= 2 and fit.overlap >= 0.7
        ):
            return make("The proposed direction has no clear measurement.")
        return make(
            "The model linked a paraphrase to a measured outcome. Confirm the wording.",
            vote.relation,
        )
    if comparison and fit.overlap >= 0.72 and evidence:
        return make(
            "The measured result and required conditions align."
            if comparison == 1
            else "The selected result reports the opposite change.",
            "supports" if comparison == 1 else "opposes",
        )
    return make("The wording or comparison needs a closer reading.")


def resolve(case: Case, index: Index, votes: dict[str, Reading]) -> dict[str, Any]:
    rules: Decision = {"support": [], "opposing": []}
    assisted: Decision = {"support": [], "opposing": []}
    checks = []
    for p in case.passages:
        lines = index[p.id]
        raw = votes[p.id]
        initial = judge(case, p, lines)
        final = initial
        if initial.role == _NONE:
            candidate = judge(case, p, lines, raw)
            if candidate.role != _NONE:
                final = candidate
        for d, f in [(rules, initial), (assisted, final)]:
            if f.role != _NONE:
                d["support" if f.role == "supports" else "opposing"].append(p.id)
        checks.append(
            {
                "id": p.id,
                "model": raw.relation,
                "rule": initial.role,
                "decision": final.role,
                "excerpt": lines[final.line - 1],
                "reason": final.reason,
                "missing": final.fit.gaps,
                "matched": final.fit.anchors,
                "calculation": final.calculation,
            }
        )
    for d, field in [(rules, "rule"), (assisted, "decision")]:
        counted = [p for p in case.passages if any(p.id in v for v in d.values())]
        ambiguous = {
            p.id for p in counted if any(p.id != q.id and duplicate(p, q) for q in counted)
        }
        for k in d:
            d[k] = sorted(set(d[k]) - ambiguous)
        for check in checks:
            if check["id"] in ambiguous:
                check[field] = _NONE
                if field == "decision":
                    check["reason"] = (
                        "Overlapping reports cannot establish independent experiments."
                    )
    return {"rules": rules, "assisted": assisted, "checks": checks}
