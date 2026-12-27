"""Literal name/value pairs for inspecting a result table written as prose.

Only disclose a comparison when two distinct subjects share a unit family.
The UI shows the exact wording, including values outside the model's selection.
"""

import re
from collections import Counter
from decimal import Decimal
from typing import TypedDict


class Column(TypedDict):
    label: str
    value: str
    sentence: str
    selected: bool


_UNITS = r"requests/s|operations/s|tokens/s|images/s|queries/s|ops/s|req/s|fps|qps|[KMGT]i?B(?:/s)?|[num\u00b5]?s|milliseconds?|microseconds?|seconds?|minutes?|hours?|joules?|watts?|points?|%"
_AMOUNT = re.compile(
    rf"(?<![\w.+-])(?P<number>\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*(?P<unit>{_UNITS})(?![\w/])"
)
_NAME = r"(?:[A-Z][a-zA-Z0-9]*(?:[-_.][a-zA-Z0-9]+)*|[a-z]+[A-Z][\w.-]*\w)(?:[ -](?:[A-Z][A-Za-z0-9-]*|v?\d+(?:\.\d+)*)){0,2}"
_AFTER = re.compile(rf"\s+(?:for|with|on|using|under|by)\s+(?:the\s+)?(?P<name>{_NAME})(?![\w-])")
_BEFORE = re.compile(
    rf"(?<![\w-])(?P<name>{_NAME})(?:'s)?(?:\s+(?:build|compiler|version|runtime|server|engine|client|model|binary|configuration|threads?|requests?|latency|median|throughput|averag[e]|mean|p\d+|time|size|files?|score|rate|results?|peak(?:ed)?|maximum|minimum|a|an|usage|memory|at|was|is|of|in|to|took|used|needed|recorded|averaged|reported|measured|reached|scored|produced|delivered|ran|finished|completed|clocked|hit|processed|handled|consumed|achieved|returned|generated|showed|logged|required|saw|yielded|sustained|dropped|had|posted|came|out|stood)){{0,6}}\s*(?:[:=]\s*)?$"
)
_STOP = frozenset(
    [
        "I",
        "The",
        "In",
        "With",
        "We",
        "On",
        "At",
        "Its",
        "Our",
        "Their",
        "For",
        "It",
        "Tests",
        "Run",
        "From",
        "Both",
        "After",
        "Before",
        "By",
        "This",
        "While",
        "One",
        "That",
        "An",
        "Time",
        "Latency",
        "Median",
        "Average",
        "Mean",
        "Peak",
        "Maximum",
        "Minimum",
        "Size",
        "Rate",
        "Throughput",
        "Memory",
        "Results",
    ]
)
_UNSAFE = re.compile(
    r"\b(?:not|never|instead|no|target(?:ed|ing)?|would|could|projected|predicted|only if|up to|at most|at least)\b",
    re.IGNORECASE,
)


def measurement(value: str) -> tuple[str, Decimal]:
    m = _AMOUNT.fullmatch(value)
    if not m:
        raise ValueError("Unsupported amount")
    unit = m["unit"]
    n = Decimal(m["number"].replace(",", ""))
    if re.fullmatch(r"[KMGT]i?B(?:/s)?", unit):
        return (
            "bytes/s" if "/" in unit else "bytes",
            n * (1024 if "i" in unit else 1000) ** ("KMGT".index(unit[0]) + 1),
        )
    times = {
        "ns": -9,
        "us": -6,
        "\u00b5s": -6,
        "microsecond": -6,
        "ms": -3,
        "millisecond": -3,
        "s": 0,
        "second": 0,
    }
    name = unit if unit in times else unit.removesuffix("s")
    if name in times:
        return "time", n.scaleb(times[name])
    if name in {"hour", "minute"}:
        return "time", n * (3600 if name == "hour" else 60)
    return unit, n


_ORDERED = re.compile(
    rf"^(?P<left>{_NAME}) and (?P<right>{_NAME}) "
    r"(?:averaged|delivered|recorded|reached|scored|produced|measured|took|used|needed|sustained|returned|reported|achieved) "
    r"(?P<first>[^,;]+?) and (?P<second>[^,;]+?),? respectively(?:[,.]|$| (?:across|during|over|on|in)\b)"
)


def _pairs(sentence: str, selected: bool) -> list[Column]:
    if _UNSAFE.search(sentence):
        return []
    matches = list(_AMOUNT.finditer(sentence))
    if re.search(r"\brespectively\b", sentence, re.IGNORECASE):
        match = _ORDERED.match(sentence)
        if not match or len(matches) != 2 or match["left"] == match["right"]:
            return []
        rows = []
        for key, amount in (("left", "first"), ("right", "second")):
            if not _AMOUNT.fullmatch(match[amount]) or match[key].split()[0] in _STOP:
                return []
            rows.append(
                Column(label=match[key], value=match[amount], sentence=sentence, selected=selected)
            )
        return rows
    found = []
    start = 0
    for m in matches:
        tail = _AFTER.match(sentence[m.end() :])
        chunk = re.split(
            r"[,;]|\b(?:and|but|whereas|while|versus|vs\.?)\s+", sentence[start : m.start()]
        )[-1]
        head = _BEFORE.search(chunk)
        if head and head["name"].split()[0] in _STOP:
            head = None
        start = m.end()
        if head and tail and head["name"] != tail["name"]:
            continue
        label = head or tail
        if label and label["name"].split()[0] not in _STOP:
            found.append(
                Column(label=label["name"], value=m.group(), sentence=sentence, selected=selected)
            )
    return found


def columns(lines: list[str], result: int) -> list[Column]:
    pairs = [p for n, line in enumerate(lines, 1) for p in _pairs(line, n == result)]
    counts = Counter((measurement(p["value"])[0], p["label"].casefold()) for p in pairs)
    eligible = [p for p in pairs if counts[measurement(p["value"])[0], p["label"].casefold()] == 1]
    units = Counter(measurement(p["value"])[0] for p in eligible)
    return [p for p in eligible if units[measurement(p["value"])[0]] > 1]


def paired_match(claim: str, rows: list[Column]) -> bool | None:
    """Compare explicit columns only. A matching number alone cannot select a product."""
    if not rows:
        return None
    requested = _pairs(claim, False)
    if not requested:
        # A leading product may precede a verb phrase outside our small grammar.
        # A single quantity and a unique named subject still identify the row.
        quantities = list(_AMOUNT.finditer(claim))
        names = [
            p["label"]
            for p in rows
            if re.search(rf"(?<!\w){re.escape(p['label'])}(?![\w-])", claim)
        ]
        if len(quantities) != 1 or len(names) != 1:
            return None
        requested = [
            Column(label=names[0], value=quantities[0].group(), sentence=claim, selected=False)
        ]
    actual = {(p["label"].casefold(), measurement(p["value"])) for p in rows}
    return all((p["label"].casefold(), measurement(p["value"])) in actual for p in requested)
