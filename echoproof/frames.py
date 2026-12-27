"""Parse a bounded time/size result before linking its textual subject.

Operands keep their actual direction, units and role. A subject match cannot
change a bound into an exact value. Unknown qualifiers survive tokenization.
"""

import re
from collections import Counter
from decimal import Decimal, localcontext

from . import grounding as g
from . import number_hints as hints
from . import relations as rel

_D = r"(?:fell|dropped|declined|decreased|was reduced|shrank|went down|reduced|was cut|slashed|cut|decrease[sd]|shortened)"
_U = r"(?:rose|grew|climbed|increased|was increased|went up|jumped)"
_CHANGE = rf"(?:{_D}|{_U}|improved)"
_BAD = re.compile(
    r"\b(?:or|no|not|never|nearly|some|other|either|former|latter|presumably|roughly|against|extra|across|says?|said|cannot|should|guaranteed|planned|targeted|anticipated|untrue|possible|relatively|thought|false|assumed|up to|capped|likely|outliers|typical|aim|median of|afterwards only|unchanged|and then|isn't|per|supposed|almost|unrelated|despite|probably|instead|best of|neither|negative|hypothetical|at most|at least|often|approximately)\b|[\[\]{}~<>/\\%]|n't\b"
)
_METRICS = {
    "time",
    "duration",
    "runtime",
    "latency",
    "delay",
    "size",
    "build",
    "load",
    "startup",
    "response",
    "ttfb",
    "fcp",
    "lcp",
    "inp",
    "fid",
    "benchmark",
    "query",
    "feedback",
    "job",
    "download",
    "upload",
    "execution",
    "speed",
    "processing",
    "planning",
    "render",
    "memory",
    "bundle",
    "paint",
}
_MOVE = {"time", "runtime", "latency", "delay", "size", "response"}
_FLAGS = {
    "median",
    "average",
    "maximum",
    "minimum",
    "overall",
    "total",
    "all",
    "users",
    "user",
    "first",
    "repeat",
    "mobile",
    "android",
    "ios",
    "linux",
    "macos",
    "windows",
    "cached",
    "uncached",
    "cold",
    "warm",
    "desktop",
    "field",
    "lab",
    "production",
    "staging",
    "test",
    "private",
    "local",
    "public",
    "paid",
    "free",
    "global",
    "regional",
    "server",
    "client",
    "backend",
    "frontend",
}
_QUAL = re.compile(r"(?:p[1-9]\d?|[\d.]+x|\d+)")
_ORD = r"(?:st|nd|rd|th)"
_PREFIX = r"(?:previously|initially|originally|at first|before the (?:update|change|migration|optimization|fix))"
_AFTER = r"(?:after the (?:update|fix|migration|optimization|change|upgrade|release|switch)|afterwards?|now|today|later|then)"


def _strings(s):
    s = hints._normal(s.strip().removesuffix("."))
    s = re.sub(r"\b(?:was|were|has been|had been) reduced\b", "decreased", s)
    s = re.sub(r"\b(?:was|were|has been|had been) increased\b", "increased", s)
    return " ".join(s.split())


def _subject(s):
    if re.search(
        r"\b(?:then|nearly|around|just|from|than|unless|firstly|where|before|while|always|without|during the previous|except|prior|sometimes|after|though|and also|is|was|were|claimed|between|such|might|promised|best|several|compared|went|became|despite|until|over|only)\b",
        s,
    ):
        return ()
    if "." in s or re.search(r"[^a-z0-9+ ,_-]", s):
        return ()
    for pat, t in [
        ("time to first byte", "ttfb"),
        ("largest contentful paint", "lcp"),
        ("first contentful paint", "fcp"),
        ("first input delay", "fid"),
        ("interaction to next paint", "inp"),
        ("time to interactive", "tti"),
        ("end-to-end", "endtoend"),
        ("wall clock", "wallclock"),
        ("wall-clock", "wallclock"),
        ("load times?", "load time"),
        ("loading time", "load time"),
        ("run time", "runtime"),
        ("running time", "runtime"),
        ("execution duration", "execution time"),
        ("web site|website", "web"),
        ("first (?:view|visit)", "first visit"),
        ("average|mean", "average"),
        ("build and test", "build_test"),
        ("test and build", "test_build"),
        ("time taken|elapsed time", "time"),
        ("startup|start-up", "startup"),
    ]:
        s = re.sub(rf"\b(?:{pat})\b", t, s)
    if " and " in s:
        return ()
    s = re.sub(r"^(?:on|in|for|at) (.+?), ", r"\1 ", s)
    if "," in s:
        return ()
    terms = tuple(
        w for w in s.split() if w not in {"an", "the", "for", "in", "of", "on", "its", "at"}
    )
    if not set(terms).intersection(_METRICS) or not set(terms) - _METRICS - _FLAGS:
        return ()
    if len(terms) > 24 or any(
        t in terms
        for t in (
            "my",
            "his",
            "their",
            "our",
            "us",
            "your",
            "these",
            "some",
            "former",
            "that",
            "it",
            "any",
            "each",
        )
    ):
        return ()
    return terms


def match(a, b):
    if not a or not b:
        return ""
    if a == b:
        return "direct"

    # Keep every context marker. Never infer a region, percentile or population.
    def flags(seq):
        return Counter(w for w in seq if w in _FLAGS or _QUAL.fullmatch(w))

    if flags(a) != flags(b):
        return ""

    def stem(w):
        groups = (
            ("response", "respond"),
            ("load", "loading"),
            ("launch", "startup"),
            ("latency", "delay"),
            ("compilation", "compile"),
            ("time", "duration", "runtime"),
            ("build", "building"),
            ("execution", "execute"),
            ("installation", "install"),
            ("render", "rendering"),
            ("download", "downloading"),
            ("upload", "uploading"),
            ("process", "processing"),
            ("delivery", "deliver"),
            ("deployment", "deploy"),
            ("initialization", "initialize"),
        )
        return next((row[0] for row in groups if w in row), w)

    a1, b1 = ([stem(w) for w in seq] for seq in (a, b))
    # Reordering a directional pair (region A to B) is never permitted.
    if Counter(a1) != Counter(b1):
        return ""
    if [v for v in a1 if v not in _MOVE] != [v for v in b1 if v not in _MOVE]:
        return ""
    return "semantic"


def target(s):
    m = re.fullmatch(rf"(.+?) ({_CHANGE}) (by|to|below|under) #", s)
    if m:
        return m[1], not re.fullmatch(_U, m[2]), m[3] if m[3] != "under" else "below"
    m = re.fullmatch(
        r"(.+?) (?:saved #|got # (?:shorter|faster)|(?:was|is) # (?:shorter|faster)|took # less)", s
    )
    if m:
        return m[1], True, "by"
    m = re.fullmatch(r"(.+?) (?:was|measured|took|stood at|came in at|finished in|averaged) #", s)
    if m:
        return (m[1] + (" average" if " averaged " in s else "")), None, "level"
    return None


def source(s):
    s = re.sub(rf"^{_PREFIX},? ", "", s)
    m = re.fullmatch(
        rf"(.+?) ({_CHANGE}|went|changed|moved) from # to (?:just )?(?:(under|below) )?#(?: after (?:indexing|the (?:fix|change|update|migration|upgrade)))?",
        s,
    )
    if m:
        return m[1], m[2], bool(m[3])
    m = re.fullmatch(
        rf"(.+?) (?:was|took|measured|stood at|needed|ran in|lasted|finished in|started at) #(?: initially| originally| before)?(?:\. |,? and |, ){_AFTER},? (?:it |that figure |the same operation )?(?:was|is|took|takes|stands at|measured|needed|ran in|dropped to|fell to|finished in) #",
        s,
    )
    if m:
        return m[1], "changed", False
    m = re.fullmatch(
        r"(.+?) (?:went|dropped|fell|decreased|rose|increased) from # to # (?:afterwards?|now)", s
    )
    if m:
        return m[1], s.split(" from ")[0].split()[-1], False
    return None


def prove(claim, report):
    if max(len(claim), len(report)) > 550:
        return None
    joined = claim + " " + report
    if (
        rel._BAD.search(joined)
        or _BAD.search(joined.casefold())
        or re.search(
            r"\b(?:hundred|thousand|million|billion|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)[ -]+(?:one|two|three|four|five|six|seven|eight|nine|ten)\b",
            joined,
            re.IGNORECASE,
        )
    ):
        return None
    a, b = g.normalize(claim), g.normalize(report)
    goals, values = [list(hints._VALUE.finditer(t)) for t in (a, b)]
    if len(goals) != 1 or len(values) not in (1, 2):
        return None
    goal = goals[0]
    family, _scale = hints._UNITS[goal[2]]
    if family not in ("t", "bytes") or any(hints._UNITS[v[2]][0] != family for v in values):
        return None
    left, right = [_strings(hints._VALUE.sub("#", s)) for s in (a, b)]
    # A moved test condition must occur verbatim on both sides.
    cond = re.fullmatch(r"(.+ #) (with|using|under|during|on) ([a-z0-9 +_-]+)", left)
    if cond:
        prefix = cond[2] + " " + cond[3] + ", "
        if not right.startswith(prefix) or " and " in cond[3]:
            return None
        left, right = cond[1], right[len(prefix) :]
    t = target(left)
    if not t:
        return None
    topic, down, role = t

    def number(m):
        return Decimal(m[1].replace(",", "")) * hints._UNITS[m[2]][1]

    equation = ""
    if len(values) == 1:
        literal = target(right)
        if not literal or (down, role) != literal[1:] or number(goal) != number(values[0]):
            return None
        label = literal[0]
        equation = (
            "Reported "
            + ("change" if role == "by" else "value")
            + " "
            + values[0][0]
            + " = "
            + goal[0]
        )
    else:
        pair = source(right)
        if not pair or role == "level":
            return None
        label, verb, bounded = pair
        if verb not in ("changed", "went", "moved") and bool(re.fullmatch(_U, verb)) == down:
            return None
        if bounded:
            if (
                not down
                or role != "below"
                or number(goal) != number(values[1])
                or number(values[0]) <= number(goal)
            ):
                return None
            equation = "Below " + values[1][0]
        else:
            if role not in ("by", "to"):
                return None
            with localcontext() as ctx:
                ctx.prec = 48
                math = hints._math(goal, values[0], values[1], role, down)
            if not math:
                return None
            equation = math["check"]
    subject, operation = _subject(topic), _subject(label)
    kind = match(subject, operation)
    if not kind:
        return None
    if family == "bytes" and not set(subject).intersection({"size", "memory", "bundle"}):
        return None
    if family == "t" and set(subject).intersection({"size", "memory", "throughput", "speed"}):
        return None
    if ("improved" in left or "improved" in right) and not set(subject).intersection(
        {"lcp", "inp", "fcp", "ttfb", "latency", "delay", "time", "runtime", "duration", "fid"}
    ):
        return None
    gated = kind == "semantic"
    return {
        "format": "frame",
        "bound": not gated,
        "requires_reader": gated,
        "result": "skip" if gated else "consistent",
        "reason": "review" if gated else "matches",
        "role": role,
        "initial": "",
        "final": "",
        "change": "",
        "unit": goal[2],
        "restatement": "",
        "equation": equation,
    }
