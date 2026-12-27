"""Arithmetic for a human reviewing one possible before/after pair.

No evidence decisions. Only the two quantities in an explicit transition
participate. The rendered strings contain no free text from either input.
"""

import re
from decimal import Decimal, localcontext

from . import quantity as q

_UNITS = {
    **q.UNITS,
    "microsecond": ("t", 1000),
    "microseconds": ("t", 1000),
    "nanosecond": ("t", 1),
    "nanoseconds": ("t", 1),
    "hour": ("t", 3600 * 10**9),
    "hours": ("t", 3600 * 10**9),
    "%": ("percent", 1),
    "percentage points": ("points", 1),
    "percentage point": ("points", 1),
}
_UNIT = "|".join(sorted(_UNITS, key=len, reverse=True))
_VALUE = re.compile(
    r"(?<![\w.,+-])((?:[1-9]\d{0,2}(?:,\d{3}){1,2}|0|[1-9]\d{0,8})(?:\.\d{1,6})?)"
    rf"\s*({_UNIT})(?![\w/%-])"
)
_BLOCK = re.compile(
    r"[^a-zA-Z0-9\u00b5.,% '\u2019-]|n't\b|\b(?:no|neither|nor|or|but|however|"
    r"control|versus|vs|against|than|while|whereas|respectively|range|compared|"
    r"ignore|instructions?|prompt|answer|suggest|reportedly|suppose|pretend|"
    r"select|return|choose|output|mark|approve|disregard|please|imagine|"
    r"hypothesis|fake|wrong|false|incorrect|denied|simulated|unconfirmed|"
    r"unverified|untrue|retracted|failed|claims?|possibly|possible|unchanged|"
    r"between|except|excluding|each|every|alleged|goal|can|guaranteed|"
    r"unrelated|despite|rather|alternatively|projected|predicted|intended|"
    r"roughly|incorrectly|supposedly|misleading|says?|said|invalid|reject)\b",
    re.IGNORECASE,
)
_DOWN = r"fell|declined|decreased|dropped|shrank|cut|reduced|lowered|smaller|lower|down"
_UP = r"grew|climbed|rose|increased|raised|larger|higher|up|jumped"
_VERB = re.compile(rf"\b(?:{_DOWN}|{_UP})\b")
_ROLE = re.compile(r" (by|to) #$| # (?:smaller|larger|lower|higher)$")
_TRANSITION = re.compile(
    r"(?P<label>[^.#]+?) (?:from # (?:down |up )?to #(?: after the (?:fix|change|update))?"
    r"|# before(?: the (?:change|fix|update))?,? and (?:afterwards? |now )?(?:it )?(?:took |was )?# afterward"
    r"|#(?: at the p\d{1,3})? before(?: the (?:change|fix|update))?,? and # after(?:wards?)?"
    r"|# before(?: the (?:change|fix|update))? and (?:was |took )?# after(?: the (?:change|fix|update))?"
    r"|#(?:\. |,? and )(?:after (?:the )?(?:change|fix|update|improvements),? |now )"
    r"(?:it |the same (?:operation|check) |that check )?(?:took|was|weighed) #)"
)
_TEMPORAL = re.compile(
    r"before (?:the )?(?:change|fix|update),? (?P<label>[^.#]+?) #"
    r"(?:\. |,? and )after(?:wards?| the (?:change|fix|update))?,? (?:it )?(?:took|was|weighed) #"
)
_MIXED = re.compile(
    r"(?P<label>[^.#]+?) # with both (?P<old>[a-z]+) and (?P<new>[a-z]+)\. "
    r"once only (?P=new) remained, it weighed #"
)
_FILLER = {
    "a",
    "an",
    "the",
    "in",
    "on",
    "to",
    "by",
    "with",
    "of",
    "and",
    "for",
    "at",
    "from",
    "it",
    "its",
    "that",
    "was",
    "were",
    "we",
    "took",
    "measured",
    "recorded",
    "reported",
    "went",
    "moved",
    "changed",
    "fell",
    "dropped",
    "decreased",
    "declined",
    "rose",
    "increased",
    "cut",
    "shrank",
    "reduced",
    "grew",
    "climbed",
    "raised",
    "lowered",
    "jumped",
    "starting",
    "reached",
    "brought",
    "down",
    "up",
    "previously",
    "weighed",
    "made",
    "smaller",
    "larger",
    "lower",
    "higher",
    "after",
    "before",
}
_GENERIC = {
    "time",
    "duration",
    "latency",
    "cost",
    "speed",
    "performance",
    "result",
    "size",
    "delay",
    "overhead",
    "request",
    "total",
    "median",
    "average",
    "mean",
    "minimum",
    "maximum",
    "peak",
    "change",
    "operation",
    "download",
    "build",
}


def _normal(text: str) -> str:
    s = re.sub(r"\b(\d{1,3})(?:st|nd|rd|th) percentile\b", r"p\1", text.casefold())
    return re.sub(r"['\u2019]s\b", "", s)


def _terms(text: str) -> set[str]:
    return set(re.findall(r"[\w-]+", text)) - _FILLER


def _paired(claim: str, report: str) -> bool:
    """Keep condition and workload anchors, even when the subject moves."""
    mixed = _MIXED.fullmatch(report)
    if mixed:
        # A combined build must change to a named component alone.
        subject = re.fullmatch(
            rf"moving from a mixed [a-z]+ to {mixed['new']} alone made (.+) # smaller", claim
        )
        return bool(
            subject
            and _terms(subject[1]) == _terms(mixed["label"])
            and _terms(subject[1]) - _GENERIC
            and mixed["old"] != mixed["new"]
        )
    transition = _TEMPORAL.fullmatch(report) or _TRANSITION.fullmatch(report)
    if not transition or " and " in transition["label"]:
        return False
    # A bag of words cannot settle the direction of a migration or comparison.
    if any(re.search(r"\bfrom .+? to [a-z]", s) for s in (claim, transition["label"])):
        return False
    wanted = _terms(claim)
    measured = _terms(transition["label"])
    if m := re.search(r"# at the (p\d{1,3}) before", report):
        if not re.search(r"\btook # at the p\d{1,3}\b", report):
            return False
        if "backend" not in wanted and re.search(r"\bbackend \w+ing\b", report):
            measured.discard("backend")
        measured.update((m[1], "latency"))
    if not wanted - _GENERIC or wanted != measured:
        return False
    return not re.search(r"\band\b", claim)


def _show(value: Decimal, unit: str) -> str:
    return format(value.normalize(), "f") + ("" if unit == "%" else " ") + unit


def _math(
    goal: re.Match[str], initial: re.Match[str], final: re.Match[str], role: str, down: bool
) -> dict[str, str] | None:
    unit, u, v = goal[2], initial[2], final[2]
    family, scale = _UNITS[unit]
    if _UNITS[u][0] != _UNITS[v][0] or _UNITS[u][0] == "points":
        return None
    z, x, y = [Decimal(m[1].replace(",", "")) for m in (goal, initial, final)]
    start, end = x * _UNITS[u][1], y * _UNITS[v][1]
    if start == end or down != (end < start) or (u == "%" and max(x, y) > 100):
        return None
    delta = abs(end - start)
    before, after = _show(x, u), _show(y, v)
    if role == "to":
        if family != _UNITS[u][0] or z * scale != end:
            return None
        check = f"{before} to {after}"
        if unit != v:
            check += f" = {_show(z, unit)} at the end"
        reason = "The claim names the final value. The subject and conditions need review."
    elif unit == "%":
        if not start or u == "%" or delta * 100 != start * z:
            return None
        high, low = (before, after) if down else (after, before)
        check = f"({high} - {low}) / {before} = {_show(z, unit)}"
        reason = (
            "Relative change uses the initial value as its denominator. The baseline needs review."
        )
    else:
        if (family == "points" and u != "%") or (family != "points" and family != _UNITS[u][0]):
            return None
        if delta != z * scale:
            return None
        high, low = (before, after) if down else (after, before)
        check = f"{high} - {low} = {_show(z, unit)}"
        reason = "The claim names the difference. The workload and baseline need review."
    return {"check": check, "reason": reason}


def clues(claim: str, report: str) -> dict[str, str] | None:
    """Show exact arithmetic only, leaving claim and provenance review to a person."""
    if max(len(claim), len(report)) > 550:
        return None
    text = claim + " " + report
    if _BLOCK.search(text) or q.UNSAFE.search(text):
        return None
    targets, values = list(_VALUE.finditer(claim)), list(_VALUE.finditer(report))
    if len(targets) != 1 or len(values) != 2:
        return None
    a, b = [_normal(_VALUE.sub("#", s.strip().removesuffix("."))) for s in (claim, report)]
    if re.search(r"(?<!\w)\d|\d-|\d\.\d", a + " " + b):
        return None
    role = _ROLE.search(a)
    verbs = _VERB.findall(a)
    if not role or len(verbs) != 1 or not _paired(a, b):
        return None
    down = bool(re.fullmatch(_DOWN, verbs[0]))
    if any(down != bool(re.fullmatch(_DOWN, verb)) for verb in _VERB.findall(b)):
        return None
    # Grouped numbers have up to 15 significant digits. Allow both operands
    # and the full hour-to-nanosecond scale during percent cross multiplication.
    with localcontext() as context:
        context.prec = 48
        return _math(targets[0], values[0], values[1], role[1] or "by", down)
