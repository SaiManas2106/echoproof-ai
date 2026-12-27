"""Bind two quoted endpoints to one metric before comparing a claim.

Separate chronological anchors from subject tokens. Retain the order of the
subject words and all named qualifiers. Do not rank by numeric proximity.
"""

import re

from . import number_hints as hints
from . import quantity

_DOWN = "decreased|fell|declined|dropped|shrank|cut|reduced|lowered|went down|slashed|shortened"
_UP = "increased|grew|climbed|rose|jumped|raised|went up"
_VERB = rf"(?:{_DOWN}|{_UP})"
_BLOCK = re.compile(
    r"(?i)\b(?:except|versus|vs|against|all|both|then again|most|some|few|fewer|only|goal|"
    r"roughly|less|more|other|another|different|ignore|prompt|answer|none|choose|return|"
    r"discard|contrary|output|trick|says?|said|rather|uncertain|claims?|failed|proposal|"
    r"claimed|disputed|misleading|probably|wrong|synthetic|simulated|fake|predicted|"
    r"incorrect|incorrectly|estimate|likely|alleged|contradicted|rumor|false|hypothetical|"
    r"intended|assumed|believed|disregard|despite|possible|planned|aim|future|invalid|"
    r"might|projected|between|while|if|but|or|our|their|your|my|each|every|no|unchanged|"
    r"unconfirmed|can|isn't|wasn't|weren't|cannot|without|supposed|allegedly|"
    r"retracted|contradiction|never|doesn't|yet|forecast|expect|promise|could|seems?)\b|n't\b"
)
_WINDOW = r"(?:the )?(?:update|fix|upgrade|change|optimization|deployment|switch|migration|release|work|improvements?|changes)"
_PREFIX = re.compile(
    rf"^(?:before {_WINDOW}|initially|at first|previously|originally|at baseline|prior to {_WINDOW}),? "
)
_AFTER = rf"(?:after {_WINDOW}|with {_WINDOW}|following {_WINDOW}|afterwards?|now|today|later|subsequently|since then|once optimized|then)"
_SAME = r"(?:it|that (?:time|value|figure|measurement|number)|this(?: (?:figure|value))?|the same (?:operation|check|test|task|metric)|the result|the new (?:time|value|figure))"
_OBS = r"(?:took|was|were|weighed|stood at|came in at|clocked in at|measured|averaged|needed|used|lasted|took up|ran in|finished in|came to|sat at|recorded|started at|took just|is|has reached|reached)"
_METRIC = re.compile(
    r"\b(?:p\d{1,3}|median|average|mean|maximum|minimum|peak|latency|duration|time|size|rate|lcp|inp|fcp|ttfb|throughput|load|delay|build|startup|response|bundle|download|payload|memory|archive|page|seconds|bytes|requests|tasks?)\b"
)
_BAD = re.compile(
    r"\b(?:than|before|after|prior|since|now|from|into|and|instead|by|to|baseline|then|next|new|previous|was|is|were|at|it|we|be|for|using|used|took|measured|had|has|changed|reported)\b"
)
_GENERIC = {
    "average",
    "median",
    "maximum",
    "minimum",
    "mean",
    "typical",
    "total",
    "peak",
    "size",
    "time",
    "speed",
    "response",
    "latency",
    "processing",
    "rate",
    "duration",
    "load",
    "delay",
}
_TARGET = re.compile(rf"(?P<label>.+?) (?P<verb>{_VERB}) (?P<role>by|to) #")
_ACT = re.compile(rf"(?P<who>[\w -]+?) (?P<verb>{_VERB}) (?:the )?(?P<label>.+?) (?P<role>by|to) #")


# Keep explicit scopes separate from the subject. "processor A to B" and
# "processor B to A" are deliberately outside this parser.
def _norm(s: str) -> str:
    s = hints._normal(s.strip().removesuffix("."))
    return " ".join(s.split())


def _label(s: str) -> tuple[str, ...] | None:
    s = re.sub(
        r"\b(?:largest contentful paint|interaction to next paint|first contentful paint|time to first byte)\b",
        lambda m: {
            "largest contentful paint": "lcp",
            "interaction to next paint": "inp",
            "first contentful paint": "fcp",
            "time to first byte": "ttfb",
        }[m[0]],
        s,
    )
    s = s.replace("in field data", "field").replace("in lab tests", "lab")
    s = re.sub(r"\b(?:load|loading) time\b", "load time", s)
    s = re.sub(r"\b(?:field data|real user data)\b", "field", s)
    s = re.sub(r"\bthe\b", " ", s)
    s = re.sub(r"^for ([\w -]+), ", "\\1 ", s.strip())
    s = re.sub(r"\b(?:in|on|of)\b", " ", s)
    s = " ".join(s.strip().split())
    if (
        not re.fullmatch(r"[a-z0-9][a-z0-9 -]*", s)
        or _BAD.search(s)
        or re.search(rf"\b{_VERB}\b", s)
    ):
        return None
    if not _METRIC.search(s) or len(s.split()) < 2 or not (set(s.split()) - _GENERIC):
        return None
    if len(re.findall(r"\bp\d+\b", s)) > 1 or re.search(r"\bp(?:0\d*|1\d{2,}|[2-9]\d\d)\b", s):
        return None
    if re.search(r"(?<!\w)\d+\b", s):
        return None
    # The placement of a statistical qualifier can move. Retain its identity.
    scope = ("field", "lab", "median", "mean", "average", "peak", "minimum", "maximum")
    qualifiers = []
    subject = []
    for word in s.split():
        if word in scope or re.fullmatch(r"p\d{1,2}", word):
            qualifiers.append(word)
        else:
            subject.append(word)
    if not subject or len(qualifiers) != len(set(qualifiers)):
        return None
    return tuple(subject + ["|"] + sorted(qualifiers))


def _goal(s: str) -> tuple[str, bool, str] | None:
    passive = _TARGET.fullmatch(s)
    verb = passive or _ACT.fullmatch(s)
    if not verb:
        return None
    label = verb["label"]
    if not passive:
        label = verb["who"] + " " + label
    if re.search(r"\blatency for \w+ing\b", label):
        label = re.sub(r"latency for (\w+ing .+)$", r"\1 latency", label)
    return label, bool(re.fullmatch(_DOWN, verb["verb"])), verb["role"]


def _report(s: str) -> tuple[str, str] | None:
    # Split once. Words after the initial value may carry a percentile or
    # a measurement mode. They can never introduce another subject.
    if s.count("#") != 2:
        return None
    head, mid, tail = s.split("#")
    head = head.strip()
    mid = mid.strip()
    tail = tail.strip()
    if tail and not re.fullmatch(rf"(?:afterwards?|after {_WINDOW}|now|today|in the end)", tail):
        return None
    pref = bool(_PREFIX.match(head))
    head = _PREFIX.sub("", head)
    signal = ""
    if mid in ("to", "down to", "up to") and head.endswith(" from"):
        found = re.fullmatch(
            rf"(.+?) (?:was |were |has |had )?({_VERB}|went|moved|changed|improved) from", head
        )
        if not found:
            return None
        signal = found[2]
        if mid != "to":
            if signal not in {"went", "changed", "moved"}:
                return None
            signal = "fell" if mid == "down to" else "rose"
        return found[1], signal
    instead = re.fullmatch(r"(.+?) (?:fell|dropped|decreased) to", head)
    if instead:
        return None
    # Two explicitly linked sentences or before / after markers.
    flag = ""
    field = re.match(r"^(?:at (?:the )?)?(p\d{1,3})\b", mid)
    if field:
        flag = " " + field[1]
        mid = mid[field.end() :].strip()
    mid = re.sub(r"\bin (field) data\b", r"\1", mid)
    if mid.startswith("field"):
        flag += " field"
        mid = mid[5:].strip()
    before = re.match(rf"^(?:before(?: {_WINDOW})?|originally|initially|previously)\b", mid)
    if before:
        mid = mid[before.end() :].strip()
    join = re.match(r"^(?:\. |, and |and |, |\.)", mid)
    if not join and not (before and mid == "and" and tail):
        return None
    if join:
        mid = mid[join.end() :].strip()
    else:
        mid = ""
    updated = re.match(rf"^{_AFTER}\b,? *", mid)
    if updated:
        mid = mid[updated.end() :].strip()
    if not (updated or tail):
        return None
    if not mid and not (before or pref):
        return None
    if mid and not re.fullmatch(
        rf"(?:{_SAME} )?(?:{_OBS}|(?:was |is )?down to|(?:was |is )?up to|{_VERB} to)", mid
    ):
        return None
    step = re.search(rf"\b({_VERB}|down|up) to$", mid)
    if step:
        signal = step[1]
    normal = re.fullmatch(
        rf"(.+?) (?:previously |originally |initially |once |used to )?{_OBS}", head
    )
    special = re.fullmatch(r"(.+?) (?:measured|recorded|reported)", head)
    if special:
        # "Acme measured 3 s for LCP at the 75th percentile in field data."
        # The post-value subject is moved by the caller before parsing.
        return special[1] + flag, signal
    if not normal:
        return None
    label = normal[1] + flag
    if field and re.search(r"\b\w+ing (?:of )?\w+", label) and head.endswith(" took"):
        label += " latency"
    return label, signal


def check(claim: str, report: str) -> dict | None:
    if max(len(claim), len(report)) > 550:
        return None
    raw = claim + " " + report
    if (
        _BLOCK.search(raw)
        or hints._BLOCK.search(raw)
        or quantity.UNSAFE.search(raw)
        or re.search(r"[^\w .,'\u2019%\-]", raw)
    ):
        return None
    nums = list(hints._VALUE.finditer(claim))
    values = list(hints._VALUE.finditer(report))
    if len(nums) != 1 or len(values) != 2:
        return None
    left, right = (_norm(hints._VALUE.sub("#", s)) for s in (claim, report))
    # Shape carries the direction of the measurement rather than the role
    # of the surrounding prose. Never move a qualifier between sources.
    right = re.sub(
        r"^(.+?) (?:measured|recorded) # for ([a-z -]+?) (at the p\d{1,3}[^.]*)\.",
        r"\1 \2 measured # \3.",
        right,
    )
    right = re.sub(
        r"^for ([\w -]+), field data showed the (p\d{1,3}) for ([a-z]+) at ",
        r"\1 field \2 \3 was ",
        right,
    )
    target = _goal(left)
    source = _report(right)
    if not target or not source or not all(n[1].isascii() for n in nums + values):
        return None
    if " averaged " in right and not re.search(r"\b(?:average|mean)\b", source[0]):
        return None
    goal, down, role = target
    label, verb = source
    # A single backend qualifier next to a named operation requires the AI to
    # confirm this interpretation. Never drop platform, geography or population.
    gated = False
    a, b = _label(goal), _label(label)
    if a is None or b is None:
        return None
    family = hints._UNITS[values[0][2]][0]
    if "rate" in a and family != "percent":
        return None
    if "size" in a and family != "bytes":
        return None
    if (
        set(a).intersection(("latency", "delay", "duration", "lcp", "inp", "fcp", "ttfb", "time"))
        and family != "t"
    ):
        return None
    if "throughput" in a or "speed" in a:
        return None
    if a != b:
        if (
            b.count("backend") == 1
            and any(w.endswith("ing") for w in b)
            and any(re.fullmatch(r"p\d+", w) for w in b)
            and "latency" in b
            and tuple(w for w in b if w != "backend") == a
        ):
            gated = True
        else:
            return None
    if (
        verb
        and verb not in ("moved", "went", "changed", "improved")
        and bool(re.fullmatch(_DOWN + "|down", verb)) != down
    ):
        return None
    # Leave existing simple literal and comparison paths intact. Repeated
    # confirmation is still required for a weak unanchored one-clause clue.
    if " and " in right and " before" in right and not re.search(r"\bp\d+\b", right):
        gated = True
    result = hints._math(nums[0], values[0], values[1], role, down)
    if not result:
        return None
    return {
        "bound": not gated,
        "reason": "matches" if not gated else "review",
        "format": "narrative",
        "result": "consistent" if not gated else "skip",
        "role": role,
        "initial": "",
        "final": "",
        "change": "",
        "unit": nums[0][2],
        "restatement": "",
        "equation": result["check"],
        "requires_reader": gated,
    }
