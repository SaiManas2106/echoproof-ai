"""Bind a byte rate to an operation and a named product in a short benchmark excerpt."""

import re
from decimal import Decimal

# The final letter is case sensitive. Mb/s, MB and MB/s are different dimensions.
RATE = r"(?<![\d.,])(\d+(?:,\d{3})*(?:\.\d+)?)\s*([kKmMgG]i?[Bb])/s\b"
_PAIR = re.compile(RATE + r"\s+for\s+([A-Za-z][\w+-]*)\b")
_OPERATION = re.compile(r"\b((?:de)?compress)(?:ion|es|ed|ing)?\b(?!\s+ratios?)", re.IGNORECASE)
_VERB = re.compile(r"\b([\w+-]+) (?:de)?compressed ([\w+-]+) data\b", re.IGNORECASE)
_VERSIONED = re.compile(
    r"\b([\w+-]+) (v?\d+(?:\.\d+)*) (?:de)?compressed ([\w.+-]+)(?: data)? "
    r"(?:faster|slower) than ([\w+-]+) (v?\d+(?:\.\d+)*)\b",
    re.IGNORECASE,
)
_FACTORS = {"k": 1, "m": 2, "g": 3}


def rates(text: str) -> set[tuple[str, Decimal]]:
    return {_quantity(n, unit) for n, unit in re.findall(RATE, text)}


def _quantity(number: str, unit: str) -> tuple[str, Decimal]:
    power = _FACTORS[unit[0].lower()]
    base = 1024 if "i" in unit else 1000
    kind = "bytes/s" if unit.endswith("B") else "bits/s"
    return kind, Decimal(number.replace(",", "")) * base**power


def _pairs(text: str) -> dict[str, tuple[str, Decimal]]:
    samples = _PAIR.findall(text)
    result = {name.lower(): _quantity(n, u) for n, u, name in samples}
    if len(samples) != len(result) or len(samples) != len(re.findall(RATE, text)):
        return {}
    return result


def reported_table(text: str) -> bool:
    """A primary results table can supply methods even without a first-person verb."""
    pairs = _pairs(text)
    if (
        len(pairs) != 2
        or not _OPERATION.search(text)
        or re.search(
            r"\b(?:reporting on|reviewed|summari[sz]ed|borrowed|repeated the figures|taken from|copied|republished)\b",
            text,
            re.IGNORECASE,
        )
    ):
        return False
    return bool(
        re.search(r"\b(?:table|reported|measured|benchmark)\b", text, re.IGNORECASE)
        and re.search(
            r"\b(?:corpus|dataset|hardware|CPU|core|ratios?|level|trials?)\b", text, re.IGNORECASE
        )
    )


def rate_check(claim: str, text: str) -> tuple[tuple[str, str] | None, int | None]:
    """Return a blocking disposition or a measured comparison sign, when unambiguous."""
    wanted = {op.lower() for op in _OPERATION.findall(claim)}
    if not wanted:
        return None, None
    seen = {op.lower() for op in _OPERATION.findall(text)}
    if not wanted <= seen:
        return ("irrelevant", "The requested operation is missing from this measurement."), None
    if len(seen) != 1:
        return ("unclear", "More than one operation could own this rate."), None
    for hardware in re.findall(r"\b[a-z]\d+-\d{3,5}[a-z]*\b", claim, re.IGNORECASE):
        if not re.search(rf"\b{re.escape(hardware)}\b", text, re.IGNORECASE):
            return ("irrelevant", "The requested hardware identifier is missing."), None
    if comparison := _VERSIONED.search(claim):
        first, version, corpus, second, base = comparison.groups()
        if not re.search(rf"\b{re.escape(corpus)}\b", text, re.IGNORECASE):
            return ("irrelevant", "The requested benchmark corpus is missing."), None
        # Both subjects and versions must own their own printed rates.
        parallel = re.search(
            rf"(?i:\b{re.escape(first)} {re.escape(version)} (?:de)?compressed [\w .-]{{1,45}}?"
            rf"(faster|slower) than {re.escape(second)} {re.escape(base)},? at )"
            rf"{RATE} versus {RATE}",
            text,
        )
        values = []
        if parallel:
            word, n1, u1, n2, u2 = parallel.groups()
            values = [_quantity(n1, u1), _quantity(n2, u2)]
            if (values[0][1] > values[1][1]) != (word.lower() == "faster"):
                return ("unclear", "The description disagrees with the reported rates."), None
        else:
            for name, release in ((first, version), (second, base)):
                subject_rate = (
                    rf"(?i:\b{re.escape(name)} {re.escape(release)} (?:at|reached|recorded)) {RATE}"
                )
                samples = re.findall(subject_rate, text)
                if len(samples) != 1:
                    return ("unclear", "Both product versions need an attributable rate."), None
                values.append(_quantity(*samples[0]))
        left, right = values
        if len(re.findall(RATE, text)) != 2 or left[0] != right[0] or left[1] == right[1]:
            return ("unclear", "Two distinct, comparable measurements are required."), None
        return None, 1 if left[1] > right[1] else -1
    subject = _VERB.search(claim)
    if not subject:
        # A ratio must refer to the named products, not a different table on the same page.
        ratio = re.search(
            r"\b([\w+-]+) (?:de)?compression speed\b.{1,55}?\bthat of ([\w+-]+)\b",
            claim,
            re.IGNORECASE,
        )
        if ratio:
            target, base = (s.lower() for s in ratio.groups())
            corpus = re.search(r"\b([\w+-]+) (?:comparison|corpus|dataset)\b", claim, re.IGNORECASE)
            if corpus and not re.search(rf"\b{re.escape(corpus[1])}\b", text, re.IGNORECASE):
                return ("irrelevant", "The comparison does not identify this workload."), None
            pairs = _pairs(text)
            if not all(
                re.search(rf"\b{re.escape(key)}\b", text, re.IGNORECASE) for key in (target, base)
            ):
                return ("irrelevant", "The requested products are absent."), None
            if pairs:
                if set(pairs) != {target, base} or pairs[target][0] != pairs[base][0]:
                    return ("unclear", "The ratio cannot be bound to comparable rates."), None
                if pairs[target][1] <= pairs[base][1]:
                    return (
                        "unclear",
                        "The rate ordering does not support a speed advantage.",
                    ), None
                factor = re.search(r"(\d+(?:\.\d+)?)\s*[x×]", ratio[0], re.IGNORECASE)
                if factor:
                    n = Decimal(factor[1])
                    # Permit rounding to the stated precision only for an approximate ratio.
                    approximate = re.search(
                        r"\b(?:roughly|about|approximately)\b", ratio[0], re.IGNORECASE
                    )
                    decimals = len(factor[1].partition(".")[2])
                    tolerance = Decimal(1).scaleb(-decimals) / 2 if approximate else Decimal(0)
                    a, b = pairs[target][1], pairs[base][1]
                    if b <= 0 or abs(a - n * b) > tolerance * b:
                        return (
                            "unclear",
                            "The stated multiplier conflicts with the paired rates.",
                        ), None
            elif not re.search(
                rf"\bfor {re.escape(target)} over {re.escape(base)}\b", text, re.IGNORECASE
            ):
                return ("unclear", "The ratio has no clear direction."), None
        elif rates(claim):
            return ("unclear", "No unambiguous product and workload for this rate."), None
        return None, None
    name, workload = (word.lower() for word in subject.groups())
    if not all(
        re.search(rf"\b{re.escape(key)}\b", text, re.IGNORECASE) for key in (name, workload)
    ):
        return ("irrelevant", "The requested product or workload is missing."), None
    pairs = _pairs(text)
    requested = rates(claim)
    if requested:
        if not requested <= rates(text):
            return ("irrelevant", "The requested rate or unit is absent."), None
        if pairs.get(name) not in requested:
            # Also accept an explicit subject directly followed by a single rate.
            lone = re.search(rf"(?i:\b{re.escape(name)}\s+(?:reached|recorded|at))\s+{RATE}", text)
            if len(re.findall(RATE, text)) != 1 or not lone:
                return ("unclear", "The rate cannot be attributed to this product."), None
    comparison = re.search(r"\b(?:faster|slower) than ([\w+-]+)\b", claim, re.IGNORECASE)
    if not comparison:
        return None, None
    other = comparison[1].lower()
    if not re.search(rf"\b{re.escape(other)}\b", text, re.IGNORECASE):
        return ("irrelevant", "The comparison product is missing."), None
    if not re.search(RATE, text):
        # A summary can describe the comparison and link to a source with the numbers.
        phrase = rf"\b(?:advantage|gain) for {re.escape(name)} over {re.escape(other)}\b"
        if re.search(phrase, text, re.IGNORECASE):
            return None, 1
        return ("unclear", "A product-specific comparison is needed."), None
    if len(pairs) != 2 or set(pairs) != {name, other} or pairs[name][0] != pairs[other][0]:
        return ("unclear", "The two rates cannot be compared in a common unit."), None
    a, b = pairs[name][1], pairs[other][1]
    if a == b:
        return ("unclear", "The reported rates are equal."), None
    return None, 1 if a > b else -1


# Cache state is a workload constraint. An experiment can prepare it explicitly
# before timing even when the result sentence omits the word "cache".
_WARM = re.compile(r"\bwarm[- ]cache\b|\bwarmed (?:the )?cache\b")
_COLD = re.compile(r"\bcold[- ]cache\b|\bcleared (?:the )?cache\b")
_RPS = r"(\d+(?:,\d{3})*(?:\.\d+)?)"
_ENGINE = r"([\w-]+)"


def cache_method(text: str) -> bool:
    return bool(
        re.search(r"\bwe (?:warmed|cleared) the cache before\b", text, re.IGNORECASE)
        and re.search(r"\b(?:timing|runs|trials)\b", text, re.IGNORECASE)
        and "requests per second" in text.lower()
    )


def cache_comparison(claim: str, text: str, exact: bool) -> tuple[str, str] | None:
    """Compare two engines on the same workload. The caller checks method ownership."""
    ambiguous = "unclear", "This comparison cannot be tied to a single pair and cache state."
    match = re.search(rf"\bfavou?red {_ENGINE} over {_ENGINE}\b", claim) or re.search(
        rf"\b{_ENGINE} (?:sustained |had )?(?:\d+(?:\.\d+)?% )?higher throughput than {_ENGINE}\b",
        claim,
    )
    if not match or match[1] == match[2]:
        return ambiguous
    a, b = match.groups()
    if not all(re.search(rf"\b{re.escape(key)}\b", text) for key in (a, b)):
        return "irrelevant", "Both engines must be identified."
    allowed = {state for state in ("warm", "cold") if re.search(rf"\b{state}\b", claim)}
    seen = {key for key, pattern in (("warm", _WARM), ("cold", _COLD)) if pattern.search(text)}
    if len(seen) != 1 or not allowed or re.search(r"\b(?:not|never|no)\b", text):
        return ambiguous
    if not seen <= allowed:
        return "irrelevant", "The cache state differs from the requested workload."

    requested = re.findall(r"(\d+(?:\.\d+)?)%", claim)
    percentages = re.findall(r"(\d+(?:\.\d+)?)%", text)
    if len(percentages) > 1 or (exact and len(requested) != 1):
        return ambiguous
    if exact and percentages and requested != percentages:
        return "irrelevant", "The measured gain differs from the requested percentage."

    if "requests per second" in text:
        # Either both rates carry units, or a parallel comparison elides the second.
        pair = re.findall(
            rf"\b{_ENGINE} (?:handled|managed|sustained|delivered|processed) {_RPS} requests per second\b",
            text,
        )
        if len(pair) == 1 and text.count("requests per second") == 1:
            pair += re.findall(
                rf"requests per second (?:against|versus) {_ENGINE}['’]s {_RPS}(?=[,;.] |[.]?$)",
                text,
            )
        if len(pair) != 2 or {name for name, _ in pair} != {a, b}:
            return ambiguous
        values = {name: Decimal(n.replace(",", "")) for name, n in pair}
        if min(values.values()) <= 0 or values[a] == values[b]:
            return ambiguous
        delta = values[a] - values[b]
        if percentages and (pair[0][0] != a or delta * 100 != Decimal(percentages[0]) * values[b]):
            return "unclear", "The measured pair does not establish the reported percentage gain."
        if exact and not percentages and delta * 100 != Decimal(requested[0]) * values[b]:
            return "irrelevant", "The measured pair does not yield the requested gain."
        ahead = delta > 0
    else:
        direct = re.findall(
            rf"\b{_ENGINE} (?:delivered|sustained|had) (?:\d+(?:\.\d+)?% )?higher throughput than {_ENGINE}\b",
            text,
        )
        direct += re.findall(rf"higher throughput for {_ENGINE} than (?:for )?{_ENGINE}\b", text)
        if len(direct) != 1 or set(direct[0]) != {a, b}:
            return ambiguous
        if exact and not re.search(rf"\b{re.escape(requested[0])}% higher throughput\b", text):
            return ambiguous
        ahead = direct[0][0] == a
    if not ahead:
        return "opposes", "The requested engine trails its comparator in this cache state."
    return None
