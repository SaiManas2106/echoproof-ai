"""Independent, literal reading of a single measurement and its qualifiers.

Use exact decimals, preserve the two endpoint units and distinguish a percentage
point difference from a relative change. This module never calls the reader.
"""

import re
from dataclasses import dataclass
from decimal import Decimal

from . import quantity as q

_VERB = (
    r"fell|dropped|declined|decreased|shrank|rose|grew|increased|jumped|climbed|went down|went up"
)
_HEAD = rf"(?P<label>[^;!?]{{2,165}}?)\s+(?P<verb>{_VERB})"
_DATELESS = r"(?:after (?:the )?(?:fixes|fix|changes|update|upgrade|migration|optimization|deployment|switch))"
_TARGET = re.compile(
    rf"{_HEAD} (?P<role>by|to) (?P<num>{q.NUM})\s*(?P<unit>{q.UNIT}|%|percentage points?)\.?"
)
_UNIT = rf"(?:{q.UNIT}|%)"
_ENDPOINTS = re.compile(
    rf"{_HEAD} from (?P<start>{q.NUM})\s*(?P<u>{_UNIT})? to (?:just )?"
    rf"(?P<end>{q.NUM})\s*(?P<v>{_UNIT})(?: (?P<after>{_DATELESS}))?\.?"
)
_RANGE = re.compile(
    rf"{_HEAD} from (?P<named>a range of )?(?P<low>{q.NUM})\s*(?P<sep>to|-|\u2013)\s*"
    rf"(?P<high>{q.NUM})\s*(?P<u>{q.UNIT}) to (?P<end>{q.NUM})\s*(?P<v>{q.UNIT})\.?"
)
_EXCLUDE = re.compile(
    r"\b(?:ignore|answer|claim|not|never|no|imagine|reported|expected|fake|incorrect|"
    r"forecast|forecasted|assumed|wrong|hypothetical|estimated|maybe|guaranteed|would|"
    r"predicted|might|could|if|unless|but|instead|claimed|did|evidence|possible|"
    r"unconfirmed|proposed|projection|potential|simulated|over|under|about|nearly|"
    r"approximately|roughly|less|more|before|versus|vs|against|and|or|only|except|"
    r"without|target|every|all|our|their|your|my|per|previous|unchanged|"
    r"while|whereas|despite|excluding|outside|negated|retracted|false|aim|planned|"
    r"will|should|may|plan|future|goals?|hopes?|promises?|alleged|unverified|misleading|erroneous|failed|promised|fictional|denied)\b",
    re.IGNORECASE,
)
# Only temporal descriptions of a change, never a population, system or test condition.
_PREFACE = re.compile(
    r"^as (?:usage|load|traffic|demand) (?:grew|increased|rose|fell), ", re.IGNORECASE
)
_NUMBER = r"(?:\d{1,7}|one|two|three|four|five|six|seven|eight|nine|ten)"
_COUNTS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]
_WINDOW = rf"within (?P<n>{_NUMBER}) (?P<duration>seconds?|minutes?|hours?)"
_DETECT = re.compile(
    rf"(?P<actor>[\w-]+(?: [\w-]+){{0,3}}) detected (?:the |an? )?"
    rf"(?:disruption|outage|incident) {_WINDOW}\.?",
    re.IGNORECASE,
)
_RECOVER = re.compile(
    rf"{_WINDOW}, (?P<pct>{q.NUM})% of (?P<actor>[\w-]+(?: [\w-]+){{0,3}})(?:'s)? "
    r"(?P<entity>network|servers|services|systems|sites|nodes) (?:was|were) "
    r"(?:back to normal|operating normally|functioning normally|back online)\.?",
    re.IGNORECASE,
)


def _metric(s: str) -> str:
    return re.sub(r"^the ", "", " ".join(s.casefold().split()))


def _specific(s: str) -> bool:
    if _EXCLUDE.search(s) or not re.fullmatch(r"[a-z][a-z0-9 -]*(?:, [a-z][a-z0-9 -]*)?", s):
        return False
    if "," in s and not re.fullmatch(r"(?:with|using|on|in) [a-z0-9 -]+, [a-z][a-z0-9 -]+", s):
        return False
    terms = s.split()
    if not set(terms).difference(
        [
            "average",
            "mean",
            "median",
            "minimum",
            "maximum",
            "total",
            "typical",
            "time",
            "size",
            "speed",
            "delay",
            "duration",
            "latency",
            "result",
            "value",
            "count",
            "rate",
            "cost",
            "processing",
            "measure",
            "performance",
            "response",
            "in",
            "on",
            "of",
            "for",
            "its",
        ]
    ):
        return False
    return (
        len(terms) >= 2
        and not re.search(r"(?<!\w)\d", s)
        and not re.search(rf"\b(?:{_VERB}|says?|said|from|than|then|reduced|was|were)\b", s)
    )


def _normalize(s: str) -> str:
    s = " ".join(s.split())
    s = re.sub(
        r"\b(?:was|were|has been|have been) (?:reduced|lowered)\b",
        "decreased",
        s,
        flags=re.IGNORECASE,
    )
    return re.sub(
        r"\b(?:was|were|has been|have been) increased\b", "increased", s, flags=re.IGNORECASE
    )


def _sign(v: str) -> int:
    return -1 if q.DOWN.fullmatch(v) else 1


def _show(d: Decimal) -> str:
    return format(d.normalize(), "f")


@dataclass(frozen=True)
class Match:
    reading: q.Reading
    kind: str
    low: str = ""


def _window(a: str, b: str) -> Match | None:
    for pat, kind in [(_DETECT, "detection"), (_RECOVER, "recovery")]:
        x, y = pat.fullmatch(a), pat.fullmatch(b)
        if not x or not y:
            continue
        if _EXCLUDE.search(a + " " + b) or _metric(x["actor"]) != _metric(y["actor"]):
            return None
        if _metric(x["actor"]) in {
            "it",
            "we",
            "they",
            "he",
            "she",
            "i",
            "company",
            "team",
            "its",
            "a",
            "a single",
            "one",
        }:
            return None
        if kind == "recovery" and (
            x["entity"].casefold() != y["entity"].casefold()
            or Decimal(x["pct"]) != Decimal(y["pct"])
            or not 0 < Decimal(x["pct"]) <= 100
        ):
            return None

        def value(m: re.Match[str]) -> int:
            s = m["n"].lower()
            count = int(s) if s.isdigit() else _COUNTS.index(s)
            return (
                count * {"second": 1, "minute": 60, "hour": 3600}[m["duration"].lower().rstrip("s")]
            )

        if not value(x) or value(x) != value(y):
            return None
        return Match(q.Reading("consistent", "within", final=str(value(x)), unit="seconds"), kind)
    return None


def prove(claim: str, report: str) -> Match | None:
    """Return a subject-bound reading, never a nearest-number inference."""
    if max(len(claim), len(report)) > 550:
        return None
    target = _TARGET.fullmatch(_normalize(claim))
    if not target:
        return _window(claim, report)
    clean = _PREFACE.sub("", _normalize(report))
    pair = _ENDPOINTS.fullmatch(clean)
    interval = _RANGE.fullmatch(clean) if not pair else None
    item = pair or interval
    if not item:
        return None
    name = _metric(target["label"])
    if not _specific(name) or name != _metric(item["label"]):
        return None
    v = item["v"]
    u = item["u"] or v
    unit = target["unit"]
    role = target["role"]
    val = Decimal(target["num"])
    if not item["u"] and v == "%":
        return None
    if interval and (role != "to" or (interval["sep"] == "to" and not interval["named"])):
        return None
    if v == "%" or u == "%":
        if (
            u != v
            or interval
            or unit != ("%" if role == "to" else "percentage points")
            and not (role == "by" and unit == "percentage point" and val == 1)
        ):
            return None
        x = Decimal(item["start"])
        y = Decimal(item["end"])
        if x > 100 or y > 100:
            return None
        base = Decimal(1)
        kind = "percent"
        low = ""
    else:
        if unit not in q.UNITS or len({q.UNITS[z][0] for z in (unit, u, v)}) != 1:
            return None
        # Compare base units before division. Rounding a repeating minute
        # conversion must not create agreement with a rounded claim.
        base = Decimal(q.UNITS[unit][1])
        y = Decimal(item["end"]) * q.UNITS[v][1]
        if interval:
            a = Decimal(item["low"]) * q.UNITS[u][1]
            b = Decimal(item["high"]) * q.UNITS[u][1]
            if a >= b or a <= y <= b:
                return None
            x = a
            low = f"{_show(a / base)} to {_show(b / base)}"
            kind = "range"
        else:
            x = Decimal(item["start"]) * q.UNITS[u][1]
            low = ""
            kind = "transition"
    diff = y - x
    if diff * _sign(item["verb"]) <= 0:
        return None
    ok = diff * _sign(target["verb"]) > 0 and val * base == (y if role == "to" else abs(diff))
    return Match(
        q.Reading(
            "consistent" if ok else "conflict",
            role,
            "" if interval else _show(x / base),
            _show(y / base),
            "" if interval else _show(abs(diff) / base),
            unit,
        ),
        kind,
        low,
    )
