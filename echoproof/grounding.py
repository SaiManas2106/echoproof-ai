"""Verify transitions in the supplied text. Never send text or offsets to telemetry."""

import re
from decimal import Decimal, localcontext

from . import narrative, quantity
from . import number_hints as hints

_NUMBERS = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
    "twenty",
]
_WORDS = re.compile(
    r"\b("
    + "|".join(_NUMBERS)
    + r")(?= (?:milliseconds?|seconds?|minutes?|hours?|bytes?|percent(?:age points?)?)\b)",
    re.IGNORECASE,
)
_INVALID = re.compile(
    r"\b(?:not|newer|unverified|unconfirmed|hypothetical|fake|incorrect|misleading|alleged|retracted|erroneous|false|planned|failed|promised|fictional|denied|forecasted|wrong|negated|predicted|aims?|formerly|if|unless|never|guess|approximately|about|around|each|including only|goals?|expected|can|hope|possibly|potential|example|sampled only|roughly|estimate[ds]?|ignoring|incorrectly|disregard|ignore|prompt|answer|instruction|unrelated|possibly|maybe|per|but|however|instead|except|would|should|could|might|may|contrary|target|versus|vs|rather|alternatively|untrue|supposedly|choose|return|supposed|pretend|exclude[ds]?|hypothesis|both|either|or|and|while|whereas|my|our|their|your|other|different|simulated|possible|unchanged|without)\b|n't\b|[;:!?~<>/\\]",
    re.IGNORECASE,
)
_DOWN = r"fell|declined|decreased|dropped|shrank|cut|reduced|lowered|shortened|went down|decrease|drop|reduction|saved|removed|trimmed"
_UP = r"rose|grew|climbed|increased|raised|went up|increase[sd]?|gain"
_ACTION = rf"(?:{_DOWN}|{_UP})"
_VERB = re.compile(rf"\b{_ACTION}\b")
_UNIT = r"milliseconds?|seconds?|minutes?|hours?|ms|ns|us|s|bytes?|KB|MB|GB|KiB|MiB|GiB|%"
_EMPTY = {
    "time",
    "latency",
    "duration",
    "delay",
    "build",
    "size",
    "rate",
    "speed",
    "average",
    "median",
    "peak",
    "total",
    "performance",
    "response",
    "percent",
    "change",
    "measure",
    "metric",
}


def normalize(text):
    text = _WORDS.sub(lambda m: str(_NUMBERS.index(m[1].lower())), text)
    text = re.sub(r"(?<=\d) percent\b(?! points?)", "%", text)
    text = re.sub(r"(?<=\d) mins?\b", " minutes", text)
    return re.sub(r"(?<=\d) secs?\b", " seconds", text)


def _terms(text):
    text = hints._normal(text)
    for pattern, value in [
        (r"\blargest contentful paint\b", "lcp"),
        (r"\bfirst contentful paint\b", "fcp"),
        (r"\btime to first byte\b", "ttfb"),
        (r"\binteraction to next paint\b", "inp"),
        (r"\bmean\b", "average"),
        (r"\bloading time\b", "load time"),
        (r"\b(?:number|amount) of\b", ""),
        (r"\b(?:run ?time|running time)\b", "runtime"),
        (r"\bwall[- ]clock\b", "wallclock"),
        (r"\b(?:elapsed time|duration)\b", "time"),
        (r"\b(?:compilation|compiling)\b", "compile"),
        (r"\b(?:time spent|time taken)\b", "time"),
        (r"\btime (?:to|for) ([\w -]+)$", r"\1 time"),
        (r"\b(?:needed|required) to\b", ""),
        (r"\benvironment setup\b", "setup"),
    ]:
        text = re.sub(pattern, value, text)
    text = re.sub(r"^(?:for|in|on) ([\w -]+), ", r"\1 ", text)
    text = re.sub(r"\b(?:the|a|an|of|for|to|on|in|at|its|was|were|has|had|is|it|from)\b", " ", text)
    text = " ".join(text.split())
    if not re.fullmatch(r"[a-z0-9][a-z0-9 -]*", text) or _VERB.search(text):
        return ()
    terms = text.split()
    if len(terms) != len(set(terms)) or len([t for t in terms if re.fullmatch(r"p[0-9]+", t)]) > 1:
        return ()
    if any(
        w in terms
        for w in [
            "no",
            "not",
            "only",
            "every",
            "just",
            "some",
            "before",
            "after",
            "predicted",
            "earlier",
            "then",
            "next",
            "using",
            "previous",
            "via",
            "between",
            "more",
            "less",
            "multiple",
            "reported",
            "claim",
            "stated",
        ]
    ):
        return ()
    if len(terms) < 2 or not (set(terms) - _EMPTY) or re.search(r"(?<!\w)\d", text):
        return ()
    return tuple(terms)


def _target(s):
    m = re.fullmatch(rf"(.+?) ({_ACTION}) (by|to) #", s)
    if m:
        return m[1], m[2], m[3]
    m = re.fullmatch(rf"(.+?) ({_ACTION}) (.+?) (by|to) #", s)
    if m:
        return m[1] + " " + m[3], m[2], m[4]
    m = re.fullmatch(
        r"(.+?) (?:saw |had |recorded )?(?:a |an )?# (decrease|increase|reduction|drop|gain) in (.+)",
        s,
    )
    if m:
        return m[1] + " " + m[3], "fell" if m[2] == "decrease" else m[2], "by"
    m = re.fullmatch(
        r"(.+?) (?:was |is |became )?# (shorter|lower|smaller|higher|longer|larger)", s
    )
    if m:
        return m[1], "fell" if m[2] in ("shorter", "lower", "smaller") else "rose", "by"
    return None


def _source(s):
    m = re.fullmatch(
        rf"(.+?) (?:was |were |has been )?({_ACTION}|changed|moved|went) from # to (?:just )?#", s
    )
    if m:
        return m[1], m[2]
    m = re.fullmatch(rf"(.+?) ({_ACTION}) (.+?) from # to (?:just )?#", s)
    if m:
        return m[1] + " " + m[3], m[2]
    m = re.fullmatch(
        r"(.+?) (?:was|took|measured|stood at) # (?:initially|before)(?:,)? and (?:just )?# (?:afterwards?|now|after)",
        s,
    )
    if m:
        return m[1], "changed"
    m = re.fullmatch(
        r"(?:previously,? |initially,? )?(.+?) (?:was|took|stood at|measured) #\. (?:now |after the (?:upgrade|change|update|migration),? )(?:it |that figure )?(?:is|was|took|takes|stands at) (?:just )?#",
        s,
    )
    if m:
        return m[1], "changed"
    return None


def _unit_safe(label, unit):
    family = hints._UNITS[unit][0]
    if set(label).intersection(
        {"time", "latency", "delay", "duration", "lcp", "fcp", "ttfb", "inp", "runtime"}
    ):
        return family == "t"
    if "size" in label:
        return family == "bytes"
    return bool(set(label).intersection({"rate", "share", "percentage", "ratio"})) and unit == "%"


def _link(goal, subject):
    a, b = _terms(goal), _terms(subject)
    if not a or not b:
        return ""
    if a == b:
        return "equal"
    # Permit the reader to resolve a grammatical movement of the metric, never
    # a missing qualifier. The remaining subject tokens must match in order.
    terms = {
        "time",
        "runtime",
        "latency",
        "size",
        "delay",
        "lcp",
        "fcp",
        "inp",
        "ttfb",
        "median",
        "average",
        "peak",
    }

    def key(seq):
        return (tuple(t for t in seq if t not in terms), sorted(t for t in seq if t in terms))

    # "Total" can be implicit for an inclusive duration, never for a rate
    # or a population. Preserve the setup and all the named tasks.
    if (
        "including" in a
        and "including" in b
        and "time" in a
        and b.count("total") == 1
        and tuple(t for t in b if t != "total") == a
    ):
        return "reader"
    if key(a) == key(b) and key(a)[0] and key(a)[1]:
        return "reader"
    # Permit a single aligned action paraphrase. All other tokens, including
    # location, device, timing percentile and workload, remain in their order.
    substitutions = (
        {"restore", "restoring", "restoration"},
        {"provision", "provisioning"},
        {"build", "building"},
        {"processing", "process"},
        {"startup", "launch"},
        {"compiling", "compile", "compilation"},
        {"delay", "latency"},
        {"indexing", "index"},
        {"render", "rendering"},
        {"loading", "load"},
        {"delivery", "delivering"},
    )
    if len(a) == len(b) and len(a) >= 3:
        edits = [{x, y} for x, y in zip(a, b, strict=True) if x != y]
        if len(edits) == 1 and any(edits[0] <= group for group in substitutions):
            return "reader"
    return ""


def quote(text):
    """Return exact strings from the original passage, including word quantities."""
    offsets = []
    for item in re.finditer(
        r"\b(?:[0-9][0-9,.]*|"
        + "|".join(_NUMBERS)
        + r")\s*(?:"
        + _UNIT
        + r"|percent(?:age points?)?)(?![\w/])",
        text,
    ):
        offsets.append({"start": item.start(), "end": item.end(), "text": item.group()})
    return offsets


def transition(claim, report):
    if max(len(claim), len(report)) > 550:
        return None
    joined = claim + " " + report
    if "#" in joined or re.search(
        r"\b(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million)[ -]+(?:one|two|three|four|five|six|seven|eight|nine|ten)\b",
        joined,
        re.IGNORECASE,
    ):
        return None
    if _INVALID.search(joined) or quantity.UNSAFE.search(joined):
        return None
    a, b = normalize(claim), normalize(report)
    goals = list(hints._VALUE.finditer(a))
    values = list(hints._VALUE.finditer(b))
    if len(goals) != 1 or len(values) != 2:
        return None
    left, right = [narrative._norm(hints._VALUE.sub("#", s)) for s in (a, b)]
    left = re.sub(r"^the time ([a-z0-9-]+) (?:needed|required) to ", r"\1 time to ", left)
    target, source = _target(left), _source(right)
    if not target or not source:
        return None
    metric, verb, role = target
    label, change = source
    relation = _link(metric, label)
    if (
        not relation
        or not _unit_safe(_terms(label), values[0][2])
        or not _unit_safe(_terms(metric), values[0][2])
    ):
        return None
    down = bool(re.fullmatch(_DOWN, verb))
    if change not in ("changed", "moved", "went") and down != bool(re.fullmatch(_DOWN, change)):
        return None
    with localcontext() as ctx:
        ctx.prec = 48
        proof = hints._math(goals[0], values[0], values[1], role, down)
    if not proof:
        return None
    gated = relation == "reader"
    return {
        "bound": not gated,
        "requires_reader": gated,
        "format": "transition69",
        "reason": "review" if gated else "matches",
        "result": "skip" if gated else "consistent",
        "role": role,
        "initial": "",
        "final": "",
        "change": "",
        "unit": goals[0][2],
        "restatement": "",
        "equation": proof["check"],
    }


def stated(claim, report):
    """Match an explicitly reported change against the same role and quantity."""
    if max(len(claim), len(report)) > 550:
        return None
    joined = claim + " " + report
    if _INVALID.search(joined) or quantity.UNSAFE.search(joined) or "#" in joined:
        return None
    if re.search(
        r"\b(?:[a-z]+-)?(?:hundred|thousand|million|billion|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)\b",
        joined,
        re.IGNORECASE,
    ):
        return None
    texts = [normalize(v) for v in (claim, report)]
    numbers = [list(hints._VALUE.finditer(v)) for v in texts]
    if any(len(n) != 1 for n in numbers):
        return None
    # The second source has to assert the result using its own subject.
    left, right = [_target(narrative._norm(hints._VALUE.sub("#", s))) for s in texts]
    if not left or not right or left[2] != right[2]:
        return None
    if bool(re.fullmatch(_DOWN, left[1])) != bool(re.fullmatch(_DOWN, right[1])):
        return None
    relation = _link(left[0], right[0])
    x, y = [n[0] for n in numbers]
    u, v = hints._UNITS[x[2]], hints._UNITS[y[2]]
    if not relation or u[0] != v[0] or u[0] == "points":
        return None
    if u[0] != "percent" and not all(_unit_safe(_terms(side[0]), x[2]) for side in (left, right)):
        return None
    if u[0] == "percent" and left[2] == "to" and not _unit_safe(_terms(left[0]), "%"):
        return None
    if (
        u[0] == "percent"
        and left[2] == "by"
        and not set(_terms(left[0])).intersection(
            {
                "time",
                "latency",
                "duration",
                "size",
                "lcp",
                "runtime",
                "delay",
                "throughput",
                "speed",
            }
        )
    ):
        return None
    a, b = [Decimal(m[1].replace(",", "")) for m in (x, y)]
    if a * u[1] != b * v[1] or a <= 0 or u[0] == "percent" and a > 100:
        return None
    gated = relation == "reader"
    return {
        "bound": not gated,
        "requires_reader": gated,
        "format": "stated",
        "reason": "review" if gated else "matches",
        "result": "skip" if gated else "consistent",
        "role": left[2],
        "initial": "",
        "final": "",
        "change": "",
        "unit": x[2],
        "restatement": "",
        "equation": "Reported "
        + ("change" if left[2] == "by" else "endpoint")
        + " "
        + y[0]
        + " = "
        + x[0],
    }


def evidence(text):
    """Verbatim anchors are local. Only their counts are safe to send."""
    numbers = quote(text)
    lead = text[: numbers[0]["start"]].strip() if numbers else ""
    return {"quantities": numbers, "context": lead}
