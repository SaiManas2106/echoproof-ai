"""Bind a fixed batch or per-item unit before applying single-measurement arithmetic."""

import re
from dataclasses import dataclass
from decimal import Decimal

from . import quantity as q

# Scope is never inferred from an endpoint. Only admit an explicit item basis on both
# sides. A second number is legal only inside an identical, countable workload.
_BATCH = re.compile(
    r"(?<![\w+.,-])(?P<number>[1-9]\d{0,2}(?:,\d{3}){1,3}|[1-9]\d{0,11}|0)"
    r"(?P<fraction>\.\d{1,6})?(?:\s+(?P<scale>thousand|million|billion))?"
    r"\s+(?P<noun>[a-z][a-z-]{1,34}s)\b",
    re.IGNORECASE,
)
_SCALES = {"thousand": 1000, "million": 10**6, "billion": 10**9, "": 1}
_PER = re.compile(
    rf"(?P<value>{q.NUM}\s*(?:{q.UNIT}))(?:\s+(?i:per)\s+|\s*/\s*)(?P<item>[a-zA-Z][a-zA-Z-]{{1,32}})\b"
)
_PASSIVE = re.compile(
    r"\b(?:is|are|was|were|has been|have been) (reduced|increased|lowered)\b", re.IGNORECASE
)
_ACTION = re.compile(
    r"^(?P<subject>.+?)\s+(?P<verb>fell|dropped|declined|decreased|shrank|rose|grew|increased|jumped|climbed|went down|went up)\s*$",
    re.IGNORECASE,
)
_UNSAFE_SCOPE = re.compile(
    r"\b(?:and|or|only|either|instead|incorrectly|roughly|about|up to|before|versus|vs|against|than|while|whereas|less|more|under|over|at least|nearly|almost|between|approx|approximately|not|never|unless|hypothetical|if|may|should|will|might|would|could|per|our|my|their|your|every|all)\b|[+~<=>%/\\?!;:()]",
    re.IGNORECASE,
)
_NONITEM = re.compile(
    r"(?:ms|ns|us|s|sec|second|millisecond|minute|min|hour|day|week|month|year|byte|bit|kb|mb|gb|kib|mib|gib|percent|time|trial|test|run|fold|x|per|each|million|billion|thousand)s?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Context:
    claim: str
    report: str
    subject: str
    verb: str
    item: str
    count: str


def _passive(text: str) -> str:
    return _PASSIVE.sub(
        lambda m: "increased" if m[1].casefold() == "increased" else "decreased", text
    )


def action(left: str) -> str | None:
    """Extract the stated metric in a plain subject-verb clause."""
    match = _ACTION.fullmatch(_passive(left.strip()))
    return match["subject"] if match else None


def _metric(subject: str) -> tuple[str, str] | None:
    if _UNSAFE_SCOPE.search(subject):
        return None
    lowered = re.sub(r"^(?:the|a|an)\s+", "", subject.strip().casefold())
    counts = list(_BATCH.finditer(lowered))
    if len(counts) > 1:
        return None
    count = ""
    if counts:
        match = counts[0]
        if _NONITEM.fullmatch(match["noun"]) or (match["fraction"] and not match["scale"]):
            return None
        number = Decimal(match["number"].replace(",", "") + (match["fraction"] or ""))
        scaled = number * _SCALES[match["scale"] or ""]
        if not (0 < scaled <= 10**12 and scaled == scaled.to_integral_value()):
            return None
        count = f"{int(scaled)} {match['noun']}"
        lowered = lowered[: match.start()] + "#" + lowered[match.end() :]
    if re.search(r"\d|[.,]|[-–—]\s*#|#\s*[-–—]", lowered) or "#" in subject:
        return None
    return " ".join(lowered.split()), count


def parse(claim: str, report: str) -> Context | None:
    """Return None outside the scoped grammar. Raise for incomplete or mismatched scope."""
    has_per = bool(re.search(r"\bper\b|/", claim + " " + report, re.IGNORECASE))
    if not has_per and not _BATCH.search(claim) and not _BATCH.search(report):
        return None
    if max(len(claim), len(report)) > 600:
        raise ValueError("Text too long")
    # Avoid treating units like milliseconds or seconds as batch-item nouns.
    if not has_per and not any(
        not _NONITEM.fullmatch(x["noun"]) for t in (claim, report) for x in _BATCH.finditer(t)
    ):
        return None
    labels: list[str] = []
    bare: list[str] = []
    for text in (claim, report):
        measures = list(_PER.finditer(text))
        if has_per and (not measures or not re.fullmatch(r"\.?", text[measures[-1].end() :])):
            raise ValueError("Missing or qualified denominator")
        if len(measures) > (1 if not bare else 2):
            raise ValueError("Extra rates")
        labels.extend(x["item"].casefold() for x in measures)
        clean = _PER.sub(r"\g<value>", text)
        if re.search(r"\bper\b|/", clean, re.IGNORECASE):
            raise ValueError("Unbound denominator")
        bare.append(_passive(clean))
    item = labels[0] if labels else ""
    if len(set(labels)) > 1 or (item and (_NONITEM.fullmatch(item) or item.endswith("-"))):
        raise ValueError("Incompatible denominator")
    goal = q.GOAL.search(bare[0])
    pair = q.PAIR.search(bare[1])
    if (
        not goal
        or not pair
        or not all(
            re.fullmatch(r"\.?", t[m.end() :]) for t, m in zip(bare, (goal, pair), strict=True)
        )
    ):
        raise ValueError("Unexpected measurement")
    a = _ACTION.fullmatch(bare[0][: goal.start()].strip())
    b = _ACTION.fullmatch(bare[1][: pair.start()].strip())
    if not a or not b:
        raise ValueError("Unclear action")
    metric = _metric(a["subject"])
    if not metric or metric != _metric(b["subject"]) or not (item or metric[1]):
        raise ValueError("Workload mismatch")
    simple = metric[0].replace("#", "fixed batch")
    return Context(
        f"{simple} {a['verb']} {bare[0][goal.start() :]}",
        f"{simple} {b['verb']} {bare[1][pair.start() :]}",
        a["subject"],
        a["verb"],
        item,
        metric[1],
    )
