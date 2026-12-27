"""Bind a named intervention to its percentage and metric in the same short clause."""

import re
from typing import Literal

# Match only single measured changes. Keep each action adjacent to the result.
# Ordered version comparisons, speed ratios and absolute times have separate checks.
_WORD = r"[a-z][a-z0-9_+-]*"
_ACTOR = rf"(?P<actor>{_WORD}(?:\s+{_WORD}){{0,4}}?)"
_METRIC = rf"(?P<metric>{_WORD}(?:\s+{_WORD}){{0,8}}?)"
_AMOUNT = r"(?P<amount>(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*(?:%|percent\b)"
_RELATION = re.compile(
    rf"{_ACTOR}\s+(?P<verb>cut|reduced|lowered|decreased|increased|raised|boosted)\s+"
    rf"{_METRIC}\s+by\s+{_AMOUNT}",
    re.IGNORECASE | re.ASCII,
)
# Both parts must occur in this result clause. Do not recover a treatment from
# the setup or assume an amount in a new sentence belongs to it.
_TREND = r"(?P<verb>fell|dropped|declined|decreased|shrank|rose|increased|grew)"
_DELTA = rf"{_METRIC}\s+{_TREND}\s+by\s+{_AMOUNT}"
_WITH = re.compile(
    rf"(?:with|using)\s+{_ACTOR},\s+{_DELTA}",
    re.IGNORECASE | re.ASCII,
)
# "Queue time fell by 8% with pooling." Require the intervention in the
# result itself. Never join it across a full stop or another observation.
# A non-greedy multiword actor must run all the way to a clause boundary.
_SETTING = rf"(?:on|in|during|for) (?:the )?{_WORD}(?: {_WORD}){{0,4}} (?:workload|test|trial|benchmark|run)"
_AFTER = re.compile(
    rf"{_DELTA}\s+(?:with|using)\s+{_ACTOR}(?=(?:\s+{_SETTING})?\.?\s*$)",
    re.IGNORECASE | re.ASCII,
)
_COMPOUND = re.compile(r"\b(?:and|or|but|nor|versus|vs|plus|while|whereas)\b", re.IGNORECASE)


def _relation(text: str) -> re.Match[str] | None:
    return _RELATION.match(text) or _WITH.match(text) or _AFTER.match(text)


_PREFIX = re.compile(
    r"^(?:we (?:observed|found|measured|confirmed) (?:that )?|"
    r"(?:in|on|during|for) [^,;.!?]{1,70},\s*|"
    r"(?:the |our )?(?:test|run|benchmark|results?) (?:showed|found) (?:that )?)",
    re.IGNORECASE,
)
_UNSAFE = re.compile(
    r"\b(?:not|never|unless|no|if|without|future|planned|projected|forecast|predicted|expect(?:ed)?|"
    r"hypothetical|estimated|target|might|could|would|should|only|except|"
    r"allegedly|uncertain|failed|denied|simulated|instead|incorrect|untrue|false|roughly|almost|about|up to)\b|"
    r"\b(?:didn|wasn|isn|couldn)['’]t\b",
    re.IGNORECASE,
)
_EXTRA = re.compile(r"\d\s*(?:%|percent\b)", re.IGNORECASE)
_BOUNDARY = re.compile(r"(?<=[.!?;])\s+")
Reason = Literal["intervention", "metric", "ambiguous"]


def _name(value: str) -> str:
    return re.sub(r"^(?:the|a|an) ", "", " ".join(value.casefold().split()))


def _clause(value: str) -> str:
    clean = value.strip()
    for _ in range(2):
        clean = _PREFIX.sub("", clean, count=1)
    return clean


def mismatch(claim: str, report: str, *, original: str | None = None) -> Reason | None:
    target = _relation(_clause(claim))
    if not target:
        return None
    if _COMPOUND.search(target[0]):
        return "ambiguous"
    if len(_EXTRA.findall(claim)) != 1 or _UNSAFE.search(claim):
        return "ambiguous"
    # The workload filter can otherwise discard a following conflicting
    # percentage. Keep the one-result invariant on the original excerpt too.
    if original is not None and len(_EXTRA.findall(original)) != 1:
        return "ambiguous"
    # Never borrow the actor from setup, from a different result, or from the publisher.
    relevant = [s for s in _BOUNDARY.split(report) if _EXTRA.search(s)]
    if not relevant:
        return "ambiguous"
    if len(relevant) != 1 or len(_EXTRA.findall(report)) != 1 or _UNSAFE.search(report):
        return "ambiguous"
    clause = _clause(relevant[0])
    observed = _relation(clause)
    if not observed:
        return "ambiguous"
    if _COMPOUND.search(observed[0]):
        return "ambiguous"
    if _name(target["actor"]) != _name(observed["actor"]):
        return "intervention"
    if _name(target["metric"]) != _name(observed["metric"]):
        return "metric"
    # The existing checks handle magnitude and direction. Do not silently align
    # a percent with a percentage point or an amount with a range.
    for text, match in ((_clause(claim), target), (clause, observed)):
        tail = text[match.end() :].strip()
        if tail in {"", "."}:
            continue
        if match.re in (_WITH, _AFTER):
            # Do not let a trailing qualification change the experiment or direction.
            if _COMPOUND.search(tail) or not re.fullmatch(
                rf"{_SETTING}\.?",
                tail,
                re.IGNORECASE | re.ASCII,
            ):
                return "ambiguous"
        elif not re.match(
            r"^(?:in|on|at|for|during|using|with|against|compared|versus|across|over|per|from)\b",
            tail,
            re.IGNORECASE,
        ):
            return "ambiguous"
    return None
