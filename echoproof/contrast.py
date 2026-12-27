"""Narrow English checks for two experimental design conflicts in a proposed source."""

import re
from itertools import pairwise

_NEGATION = re.compile(r"\b(?:not|never|neither|without|no)\b|n['’]t\b")
_CHANGE = re.compile(
    r"\b(?:(?:at|under|with|using) (?:a )?(?:lower|higher|reduced|increased)|"
    r"lowering|raising|increasing|decreasing|reducing) (?:the )?"
    r"([\w-]+(?: [\w-]+){0,2}?)"
    r"(?=$|[,.;:]| (?:the|in|on|for|from|to|by|cut|made|led|gave|resulted|"
    r"reduced|increased|lowered|raised|improved|decreased)\b)"
)
_FIXED = re.compile(
    r"\b(?:(?:held|holding|kept|keeping) (?:the )?([\w-]+(?: [\w-]+){0,2})|"
    r"([\w-]+(?: [\w-]+){0,2}) (?:was|were) (?:held|kept)) "
    r"(?:constant|fixed|steady|unchanged)\b"
)

_EARLY = r"before|prior to|ahead of|upstream of"
_LATE = r"after|following|subsequent to|downstream of"
_ARM = re.compile(rf"\b(?:(?P<early>{_EARLY})|{_LATE}) (?:the )?(?P<event>[\w-]+)")
_COMPARISON = re.compile(r"\b(?:than|versus|vs\.?|instead of|compared (?:to|with))\b")
_QUANTITY = re.compile(
    r"\b(?:varied|changed|adjusted|increased|decreased) (?:the )?"
    r"(?:amount|quantity|number|volume|size|level|proportion) of\b"
)


def _missing_contrast(report: str, excerpt: str) -> bool:
    # A mere omission is inconclusive. Require an alternative variable and just
    # one side of the same event, with no hint of a paraphrased second arm.
    if _COMPARISON.search(excerpt):
        return False
    if re.search(r"\b(?:earlier|later|timing|afterwards?|beforehand|whereas|both)\b", excerpt):
        return False
    arms = list(_ARM.finditer(excerpt))
    if len(arms) != 1:
        return False
    sentence = next(s for s in re.split(r"[.!?;]", excerpt) if _ARM.search(s))
    if not _QUANTITY.search(sentence):
        return False
    for left, right in pairwise(_ARM.finditer(report)):
        middle = report[left.end() : right.start()]
        if (
            left["event"] == right["event"] == arms[0]["event"]
            and bool(left["early"]) != bool(right["early"])
            and not re.search(r"[.!?;]", middle)
            and _COMPARISON.search(middle)
        ):
            return True
    return False


def contradiction(report: str, excerpt: str) -> str | None:
    """Return a reason to withhold a suggestion. Silence does not establish support."""
    report, excerpt = (" ".join(text.casefold().split()) for text in (report, excerpt))
    if _NEGATION.search(excerpt):
        return None
    for clause in re.split(r"(?<=[.!?;])\s+|,\s+", report):
        for change in _CHANGE.finditer(clause):
            if _NEGATION.search(clause[: change.end()]):
                continue
            # Keep qualifiers in the claim. A different modifier can mean a different variable.
            term = change[1]
            if re.search(rf"\b(?:varied|changed|adjusted) (?:the )?{re.escape(term)}\b", excerpt):
                continue
            for fixed in _FIXED.finditer(excerpt):
                factor = fixed[1] or fixed[2]
                if factor == term or factor.endswith(" " + term):
                    return "fixed_factor"
        if not _NEGATION.search(clause) and _missing_contrast(clause, excerpt):
            return "missing_contrast"
    return None
