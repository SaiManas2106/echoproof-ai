"""Narrow comparisons of two named implementations in a reported benchmark.

An elapsed time belongs to its adjacent implementation. A link identifies a
measurement only when a report actually attributes the same comparison to it.
"""

import re
from dataclasses import dataclass
from decimal import Decimal

from .applicability import uncertain
from .quantity import NUM, UNITS
from .schema import Case, Passage

Disposition = tuple[str, str]
_NAME = r"[a-z][a-z0-9_]*(?:[-.][a-z0-9_]+)*"
_FORMAT = r"jpe?g|png|tiff?|webp|gif|avif|bmp"
_TASK = rf"(?:(?:large|small) )?(?:(?:{_FORMAT}|image) )?(?:resizing|processing|encoding|decoding)"
_CONTEXT = rf"(?:(?:reported|published|the) )?(?:(?:{_TASK}) )?(?:tests?|benchmarks?)|{_TASK}"
_FACTOR = rf"{NUM}(?:\s*(?:to|[-–])\s*{NUM})?\s*(?:times|[x×])"
_COMPARISON = re.compile(
    rf"(?:(?:in|for) (?P<before>{_CONTEXT}), )?(?P<a>{_NAME}) "
    r"(?:(?P<verb>is|was|ran|processed images|resized images|encoded images|decoded images) )?"
    rf"(?:(?P<factor>{_FACTOR}) )?(?P<sign>faster|slower) than (?P<b>{_NAME})"
    rf"(?: (?:in|for|on) (?:an? )?(?P<after>{_CONTEXT}))?"
)
_MEASUREMENT = re.compile(
    rf"(?:published |reported )?(?:benchmarks|tests) (?:measured|timed) "
    rf"(?P<a>{_NAME}) (?P<task>{_TASK}) performance"
)
_DURATION = re.compile(
    rf"(?<![\w.,+\-])({NUM})\s*(ns|us|µs|ms|s|milliseconds?|seconds?|minutes?)(?![\w/%])"
)
_AUTHOR = re.compile(
    r"\b(?:we|i|our team|our lab) (?:independently |also )?"
    r"(?:ran|benchmarked|measured|timed|tested|profiled|compared|recorded)\b"
)
_ATTRIBUTED = re.compile(
    r"\b(?:cites?|citing|quoted?|quotes|repeats?|reprints?|according to|based on|"
    r"reported by|reports? that|from the tests by|reproduces|summari[sz]es)\b"
)
_UNSAFE = re.compile(
    r"[?<>~±]|\b(?:no|never|not|failed|mixed|varied|estimated|predicted|might|could|would|"
    r"will|should|can|expected|projected|target|instead|except|unless|if|but|however|"
    r"up to|at least|under|about|approximately|roughly|less than|more than|or|"
    r"different|respectively|unrelated|theoretical|ignore|claimed|didn't|wasn't|without)\b"
)
_OPERATIONS = {
    "resize": r"resiz(?:e|ed|ing)|resampl(?:e|ed|ing)",
    "encode": r"encod(?:e|ed|ing)",
    "decode": r"decod(?:e|ed|ing)",
}


@dataclass(frozen=True)
class Comparison:
    first: str
    second: str
    sign: int
    factor: tuple[Decimal, ...]
    elapsed: tuple[Decimal, ...] = ()


def _factor(text: str | None) -> tuple[Decimal, ...]:
    return tuple(map(Decimal, re.findall(NUM, text or "")))


def _target(case: Case) -> Comparison | None:
    claim = case.claim.lower().removesuffix(".")
    measurement = _MEASUREMENT.fullmatch(claim)
    if measurement and case.scope == "direction":
        return Comparison(measurement["a"], "", 0, ())
    m = _COMPARISON.fullmatch(claim)
    if not m or m["a"] == m["b"] or (m["before"] and m["after"]):
        return None
    if _UNSAFE.search(claim) or re.search(r"\b(?:our|my|your|every|all|always|any)\b", claim):
        return None
    factor = _factor(m["factor"])
    if bool(factor) != (case.scope == "exact"):
        return None
    if factor and (min(factor) <= 1 or factor[0] > factor[-1]):
        return None
    return Comparison(m["a"], m["b"], 1 if m["sign"] == "faster" else -1, factor)


def _workload(claim: str, text: str) -> Disposition | None:
    def formats(s: str) -> set[str]:
        return {f.replace("jpg", "jpeg") for f in re.findall(rf"\b({_FORMAT})\b", s)}

    needed, actual = formats(claim), formats(text)
    if needed and actual and needed.isdisjoint(actual):
        return "irrelevant", "The test used a different image format."
    if needed - actual or len(actual) > 1:
        return "unclear", "Cannot bind the times to a single requested image format."
    for pair in ("small large", "cold warm", "single-threaded multi-threaded"):
        if all(re.search(rf"\b{term}\b", text) for term in pair.split()):
            return "unclear", "The report mixes benchmark conditions."
    if re.search(r"\bimages?\b", claim) and not actual and not re.search(r"\bimages?\b", text):
        return "unclear", "The measured workload is not identified as image processing."
    for size in ("small", "large"):
        if re.search(rf"\b{size}\b", claim) and not re.search(rf"\b{size}\b", text):
            return "unclear", "The requested image size is missing."
    for pattern in _OPERATIONS.values():
        if re.search(rf"\b(?:{pattern})\b", claim) and not re.search(rf"\b(?:{pattern})\b", text):
            return "irrelevant", "The requested image operation is absent."
    return None


def _elapsed(text: str, values: list[re.Match]) -> Comparison | None:
    if len(values) != 2:
        return None
    first, second = values
    names = []
    times = []
    for m in values:
        before, after = text[: m.start()], text[m.end() :]
        left = re.search(
            rf"(?<![\w.-])({_NAME})(?: tensor)?(?: pipeline| extension)? "
            r"(?:took|averaged|needed|finished in|completed in) $",
            before,
        )
        right = re.match(rf" (?:using|with|for) (?:the )?({_NAME})(?![\w-])", after)
        if right and left and left[1] not in {"run", "test", "it", "benchmark"}:
            return None
        name = right or left
        if not name or not Decimal(m[1]):
            return None
        names.append(name[1])
        times.append(Decimal(m[1]) * UNITS[m[2]][1])
    # Disallow a new workload, statistic, platform or input between measurements.
    bridge = text[first.end() : second.start()]
    if not re.fullmatch(
        rf"(?: (?:using|with|for) (?:the )?{_NAME}(?: extension| pipeline)?)?"
        rf"(?: per loop)?(?:,? (?:and|versus|vs\.?|while)|,)"
        rf"(?: (?:the )?{_NAME}(?: tensor)?(?: pipeline| extension)?"
        r" (?:took|averaged|needed|finished in|completed in))? ",
        bridge,
    ):
        return None
    if not re.fullmatch(
        rf"(?: (?:using|with|for) (?:the )?{_NAME}(?: extension| pipeline)?)?(?: per loop)?\.?",
        text[second.end() :],
    ):
        return None
    # "averaged ... per loop and ... averaged ..." has parallel statistics.
    # Never infer a common denominator for an isolated, unqualified total.
    if "per loop" in text and text.count("per loop") != 2 and text.count("averaged") != 2:
        return None
    if text.count("averaged") == 1:
        return None
    return Comparison(
        names[0], names[1], int(times[0] < times[1]) - int(times[0] > times[1]), (), tuple(times)
    )


def _observed(text: str) -> Comparison | None:
    values = list(_DURATION.finditer(text))
    if values:
        if re.search(r"\b(?:faster|slower|speedup)\b", text):
            return None
        return _elapsed(text, values)
    if len(re.findall(r"\b(?:faster|slower|speedup)\b", text)) != 1:
        return None
    pair = re.search(
        rf"(?<![\w.-])({_NAME}) (?:was |is |ran )?(?:({_FACTOR}) )?"
        rf"(faster|slower) than ({_NAME})\.?$",
        text,
    )
    if pair:
        return Comparison(pair[1], pair[4], 1 if pair[3] == "faster" else -1, _factor(pair[2]))
    speedup = re.search(
        rf"(?<![\w.,+-])({_FACTOR}) speedup(?: in (?:{_TASK}))? "
        rf"(?:with |using |of )?({_NAME}) over ({_NAME})\.?$",
        text,
    )
    if speedup:
        return Comparison(speedup[2], speedup[3], 1, _factor(speedup[1]))
    return None


def _evaluate(goal: Comparison, claim: str, doc: Passage) -> tuple[Disposition, Comparison | None]:
    text = " ".join(doc.text.lower().split())
    if (
        uncertain(text)
        or _UNSAFE.search(text)
        or re.search(
            r"\b(?:wrote|quoted|published|read|summarized) (?:that |the )?(?:we|i)\b|[“”\"]", text
        )
    ):
        return ("unclear", "The observation is qualified or uncertain."), None
    mismatch = _workload(claim, text)
    if mismatch:
        return mismatch, None
    seen = _observed(text)
    if not seen or seen.first == seen.second:
        return ("unclear", "Cannot bind one comparison to two named implementations."), None
    if seen.factor and (min(seen.factor) <= 1 or seen.factor[0] > seen.factor[-1]):
        return ("unclear", "The reported multiplier is ambiguous."), None
    if ({goal.first, goal.second} - {""}) - {seen.first, seen.second}:
        return ("irrelevant", "The timed implementations differ from the requested pair."), None
    if not seen.sign and goal.sign:
        return ("unclear", "The reported times are equal."), None
    if goal.factor and goal.factor != seen.factor:
        return ("irrelevant", "The comparison does not report the requested multiplier."), None
    own = _AUTHOR.search(text)
    if _ATTRIBUTED.search(text):
        return (
            "unclear",
            "The attribution requires a matching first-hand result.",
        ), seen if not own else None
    if (
        not own
        or len(_AUTHOR.findall(text)) != 1
        or not re.search(
            r"\b(?:runs?|trials?|iterations?|loops?|workload|images?|servers?|cores?|machines?|"
            r"benchmarks?|tests?|datasets?|samples?|files?|requests?|queries|builds?)\b",
            text,
        )
    ):
        return ("unclear", "No explicit first-hand benchmark method."), None
    if re.search(
        r"\b(?:they|others|another team|a colleague|the authors) "
        r"(?:ran|timed|tested|reported|measured|found)\b",
        text,
    ):
        return ("unclear", "The reported timings have an ambiguous owner."), None
    sign = seen.sign if seen.first == goal.first else -seen.sign
    if goal.sign and sign != goal.sign:
        return ("opposes", "The measured order of the two implementations is reversed."), None
    reason = "This source reports its own comparison for the requested workload."
    if seen.elapsed:
        reason = (
            f"Reported timings for {seen.first} and {seen.second} in the same workload. "
            "The link does not attribute these measurements to another source."
            if doc.links
            else f"First-hand timing of {seen.first} and {seen.second} in the same workload."
        )
    return (doc.id, reason), seen


def recognizes(case: Case) -> bool:
    return _target(case) is not None


def classify(case: Case) -> dict[str, Disposition] | None:
    """Return all dispositions for a bounded comparison, or defer the entire case."""
    from .evidence import page_identity, run_code

    goal = _target(case)
    if not goal:
        return None
    result: dict[str, Disposition] = {}
    origins: dict[tuple[str, str], str] = {}
    seen: dict[str, Comparison] = {}
    references: set[str] = set()
    for doc in sorted(case.passages, key=lambda p: p.id):
        pid = doc.id
        page = page_identity(doc.url)
        if not page:
            result[pid] = "unclear", "The source page cannot be identified."
            continue
        result[pid], observation = _evaluate(goal, case.claim.lower(), doc)
        if not observation:
            continue
        seen[pid] = observation
        if result[pid][0] != pid:
            references.add(pid)
            continue
        keys = [("page", page), ("text", " ".join(doc.text.casefold().split()))]
        if code := run_code(doc):
            keys.append(("run", doc.publisher.casefold() + ":" + code))
        existing = {origins[key] for key in keys if key in origins}
        if len(existing) > 1:
            result[pid] = "unclear", "Multiple possible originals for the same measurement."
            continue
        root = next(iter(existing), pid)
        if root != pid:
            result[pid] = root, f"Shares the page, passage or recorded run with {root}."
        for key in keys:
            origins[key] = root
    # References can resolve only to a matching original, never to an unrelated package link.
    for doc in case.passages:
        if doc.id not in references or len(doc.links) != 1:
            continue
        target = doc.links[0]
        if seen.get(target) != seen[doc.id] or result[target][0] != target:
            continue
        publisher = next(p.publisher for p in case.passages if p.id == target)
        if re.search(rf"(?<!\w){re.escape(publisher)}(?!\w)", doc.text, re.IGNORECASE):
            result[doc.id] = target, f"Attributes the same comparison to {target}."
    return result
