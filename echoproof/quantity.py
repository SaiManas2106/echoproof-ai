"""Check a single written from/to measurement. A match never certifies a source."""

import re
from dataclasses import dataclass
from decimal import Decimal

NUM = r"(?:0|[1-9]\d{0,8})(?:\.\d{1,6})?"
# Use explicit unit families. Case matters for bytes and bits.
UNITS = {
    "ns": ("t", 1),
    "us": ("t", 1000),
    "µs": ("t", 1000),
    "ms": ("t", 10**6),
    "s": ("t", 10**9),
    "second": ("t", 10**9),
    "seconds": ("t", 10**9),
    "millisecond": ("t", 10**6),
    "milliseconds": ("t", 10**6),
    "minutes": ("t", 60 * 10**9),
    "minute": ("t", 60 * 10**9),
    "B": ("bytes", 1),
    "bytes": ("bytes", 1),
    "kB": ("bytes", 1000),
    "KB": ("bytes", 1000),
    "MB": ("bytes", 10**6),
    "GB": ("bytes", 10**9),
    "KiB": ("bytes", 1024),
    "MiB": ("bytes", 1024**2),
    "GiB": ("bytes", 1024**3),
}
UNIT = "(?:" + "|".join(sorted(UNITS, key=len, reverse=True)) + ")"
VALUE = rf"(?<![\w.,+-])({NUM})\s*({UNIT})(?![\w/%])"
PAIR = re.compile(rf"(?i:\bfrom)\s+{VALUE}\s+(?i:to)\s+{VALUE}")
GOAL = re.compile(rf"(?i:\b(to|by))\s+{VALUE}")
DOWN = re.compile(
    r"\b(?:lowered|fell|declined|shrank|shrunk|decreased|decrease|dropped|drop|cut|reduces|reduced|reduction|down|slashed|went down)\b",
    re.IGNORECASE,
)
UP = re.compile(
    r"\b(?:grew|increased|increase|rose|raised|went up|up|climbed|jumped)\b", re.IGNORECASE
)
UNSAFE = re.compile(
    r"~|[<>≈≤≥]|\b(?:almost|approx|approximately|roughly|nearly|around|about|estimates?|estimating|estimated|predictions?|planned|plans?|intends?|proposed|projections?|projected|predicted|target|expected|at least|under|over|up to|less than|more than|below|above|without|except|unless|hypothetical|if|may|should|will|not|never|might|would|could|per|maximum of)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Reading:
    result: str
    role: str = ""
    initial: str = ""
    final: str = ""
    change: str = ""
    unit: str = ""


def check_context(left: str, right: str, start: Decimal, end: Decimal) -> bool:
    """Allow one rounded summary only when both the ratio and the stated direction agree."""
    percent = re.search(r"(?<![\w.+-])(" + NUM + r")%\s*,?\s*$", left)
    ratio = re.fullmatch(
        r"\s*,?\s*(?:a\s+)?(" + NUM + r")-fold (reduction|increase)\.?\s*", right, re.IGNORECASE
    )
    if percent and ratio:
        return False
    if percent:
        left = left[: percent.start()]
        if not start or not re.search(
            r"\b(improved|increased|reduced|fell|decreased|dropped|rose|grew|reduction|increase)(?: by)?\s*$",
            left,
            re.IGNORECASE,
        ):
            return False
        value = Decimal(percent[1])
        exact = abs(end - start) * 100 / start
        # NUM only accepts finite decimals, so these exponents are always integers.
        if abs(exact - value) > Decimal("0.5") * Decimal(1).scaleb(int(value.as_tuple().exponent)):
            return False
    if ratio:
        if min(start, end) <= 0 or (ratio[2].lower() == "reduction") != (end < start):
            return False
        value = Decimal(ratio[1])
        if value <= 1 or abs(max(start, end) / min(start, end) - value) > Decimal("0.5") * Decimal(
            1
        ).scaleb(int(value.as_tuple().exponent)):
            return False
        right = ""
    return not any(re.search(r"(?<!\w)\d", s) for s in (left, right))


def read(claim: str, report: str) -> Reading:
    """Only compare one explicitly stated transition with one directional claim."""
    if len(claim) > 600 or len(report) > 600 or UNSAFE.search(claim + " " + report):
        return Reading("skip")
    m = PAIR.search(report)
    c = GOAL.search(claim)
    if not m or not c or len(re.findall(VALUE, report)) != 2 or len(re.findall(VALUE, claim)) != 1:
        return Reading("skip")
    if any(re.search(r"(?<!\w)\d", s) for s in (claim[: c.start()], claim[c.end() :])):
        return Reading("skip")
    v1, u1, v2, u2 = m.groups()
    role, q, unit = c.groups()
    role = role.lower()
    if len({UNITS[u][0] for u in [u1, u2, unit]}) != 1:
        return Reading("skip")
    sign = int(bool(UP.search(claim[: c.start()]))) - int(bool(DOWN.search(claim[: c.start()])))
    if not sign:
        return Reading("skip")
    x = Decimal(v1) * UNITS[u1][1]
    y = Decimal(v2) * UNITS[u2][1]
    z = Decimal(q) * UNITS[unit][1]
    delta = y - x
    if not check_context(report[: m.start()], report[m.end() :], x, y):
        return Reading("skip")
    direction = report[: m.start()]
    if (DOWN.search(direction) and delta >= 0) or (UP.search(direction) and delta <= 0):
        return Reading("skip")
    target = y if role == "to" else abs(delta)
    consistent = delta * sign > 0 and z == target

    def as_text(n: Decimal) -> str:
        return format((n / UNITS[unit][1]).normalize(), "f")

    return Reading(
        "consistent" if consistent else "conflict",
        role,
        as_text(x),
        as_text(y),
        as_text(abs(delta)),
        unit,
    )


def filter_vote(claim: str, report: str, accepted: bool) -> bool:
    """A one-way hold only. This never introduces a positive model vote."""
    return accepted and read(claim, report).result != "conflict"
