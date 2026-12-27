"""Independent condition checks for short performance claims. No network or learned labels."""

import re
from dataclasses import dataclass
from decimal import Decimal

from ..columns import _AMOUNT, columns, measurement
from ..schema import Case

# Preserve order: a specific term must be recognized before its more general form.
_ALIASES = [
    (r"95th[- ]percentile|p95", "p95"),
    (r"99th[- ]percentile|p99", "p99"),
    (r"90th[- ]percentile|p90", "p90"),
    (r"(?:50th[- ]percentile|p50|median)", "median"),
    (r"geometric mean|geomean", "geomean"),
    (r"averag(?:e|ing|ed)|mean", "mean"),
    (r"high.water mark|(?:a )?maximum(?: of)?|peak(?:ed)?|largest", "peak"),
    (r"best|shortest|fastest|minimum", "minimum"),
    (r"first contentful paint|fcp", "fcp"),
    (r"first paint", "firstpaint"),
    (r"first (?:execution|run|launch|visit)", "firstpass"),
    (r"second (?:execution|run|launch|visit)", "secondpass"),
    (r"resident (?:set(?: size)?|memory)|rss", "resident memory"),
    (r"per watt|per unit of power", "perwatt"),
    (r"wall(?: clock)? time|elapsed time|duration", "time"),
    (r"response time|round.trip time|acknowledgement time", "latency"),
    (r"throughput|requests per second|operations per second", "throughput"),
    (
        r"clean builds?|clean(?= (?:linux |release |debug )+build)|from scratch|empty output (?:tree|directory)|fresh build",
        "cleanbuild",
    ),
    (r"incremental builds?|one.file edit|incremental", "incremental"),
    (r"cache (?:was )?(?:empty|cleared)|cold cache|(?:empty|clean) (?:http )?cache", "coldcache"),
    (
        r"(?:warm|populated|primed) (?:http )?cache|cache (?:was )?(?:populated|primed)|reused cached responses",
        "warmcache",
    ),
    (r"macos|mac os x|macs?|macbook", "macos"),
    (r"64.bit arm|aarch64|arm.64|arm64", "arm64"),
    (r"amd64|x86.64|x64", "x86_64"),
    (r"native (?:build|executable|binary)", "native"),
    (r"profile.guided optimi[sz]ation|pgo", "pgo"),
    (r"compil(?:ation|ing|ed|e)|building|built|builds?", "build"),
    (r"rendering|rendered", "render"),
    (r"(?:no.op|unchanged)", "unchanged"),
    (r"startup|start.up|starting", "startup"),
    (r"enabled|enabling|turned on", "enabled"),
    (r"disabled|disabling|turned off", "disabled"),
    (r"milliseconds?", "ms"),
    (r"seconds?|secs?", "s"),
    (r"percent", "%"),
    (r"times|fold", "x"),
]
_PATTERNS = [(re.compile(rf"(?<!\w)(?:{p})(?!\w)", re.IGNORECASE), v) for p, v in _ALIASES]
_NUMBERS = dict(
    zip(
        [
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
            "twelve",
            "sixteen",
        ],
        ["1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "12", "16"],
        strict=True,
    )
)
_STOP = frozenset(
    """a an the and or only of off on in by at to for with using than as about around approximately against that was were is are from through before after between over versus vs it its had reached recorded achieved measured showed results result tested tests test benchmark benchmarks run runs suite score compared delivered used  took time per version on by their these gave did has more less  during across which under when while same task tasks out up into each other file files just whether improved made came highest produced reduction required increase did seen doing report showed faster slower lower higher increased decreased longer shorter sooner fell rose reduced reduce cut x s ms kb gb tib mib mb kiB seconds""".casefold().split()
)
_HARD = frozenset(
    [
        "median",
        "geomean",
        "mean",
        "minimum",
        "peak",
        "firstpass",
        "secondpass",
        "fcp",
        "firstpaint",
        "perwatt",
        "p95",
        "p99",
        "p90",
        "p999",
        "memory",
        "resident",
        "heap",
        "cpu",
        "gpu",
        "latency",
        "throughput",
        "read",
        "write",
        "insertion",
        "search",
        "upload",
        "download",
        "startup",
        "incremental",
        "cleanbuild",
        "release",
        "debug",
        "warmcache",
        "coldcache",
        "cold",
        "warm",
        "enabled",
        "disabled",
        "cached",
        "uncached",
        "local",
        "remote",
        "serial",
        "parallel",
        "single",
        "multithreaded",
        "android",
        "ios",
        "linux",
        "ubuntu",
        "windows",
        "macos",
        "intel",
        "arm64",
        "x86_64",
        "wasm",
        "native",
        "jvm",
        "docker",
        "chrome",
        "firefox",
        "safari",
        "http",
        "https",
        "tls",
        "ipv4",
        "ipv6",
        "sql",
        "jpeg",
        "webp",
        "png",
        "iops",
        "psnr",
        "ssim",
        "encryption",
        "compression",
        "watt",
        "power",
        "energy",
        "training",
        "inference",
        "build",
        "render",
    ]
)
_STATS = frozenset(["median", "mean", "geomean", "p95", "p99", "p90", "minimum", "peak"])
_SIGN = re.compile(
    r"\b(faster|slower|more|less|lower|higher|smaller|bigger|larger|sooner|later|earlier|shorter|longer|outperformed|beat|quicker|dropped|decreased|fell|declined|reduced|cut|shortened|increased|grew|rose|improved|gain|speedup|ahead|saved|down|up)\b",
    re.IGNORECASE,
)
_DOWN = {
    "slower",
    "less",
    "lower",
    "smaller",
    "sooner",
    "earlier",
    "shorter",
    "dropped",
    "decreased",
    "fell",
    "declined",
    "reduced",
    "cut",
    "shortened",
    "saved",
    "down",
}
_SUBJ = re.compile(
    r"\b[A-Z][A-Z0-9+.-]{1,}(?![a-z])\b|\b[A-Za-z]+[A-Z0-9][A-Za-z0-9]+(?:\.[0-9]+)*\b"
)
_WORD = re.compile(r"[^\W_]+(?:[._][a-z0-9]+)*", re.IGNORECASE)
_SCALED = re.compile(r"(?<!\w)(\d+(?:\.\d+)?)\s*(%|x\b|\u00d7)")
_UNKNOWN = frozenset(
    {
        "min",
        "max",
        "ram",
        "mb",
        "gb",
        "kb",
        "mib",
        "kib",
        "gib",
        "tb",
        "fps",
        "api",
        "os",
        "ide",
        "csv",
    }
)
_SPEC = re.compile(
    r"\b(?:not tested|never measured|did not (?:test|run|measure)|projected|predicted|hypothetical|target of|intended to|could (?:be|reach)|aims to|forecast|expect(?:ed|s) to|may be|unverified|unmeasured|planned|next year|assumed|up to|at most|at least|didn't (?:measure|run|test))\b",
    re.IGNORECASE,
)
_NEG = re.compile(
    r"\b(?:not|never|failed to|no change|unchanged|no difference|no improvement|didn't|did not|didn.t)\b",
    re.IGNORECASE,
)


def normalize(text: str) -> str:
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text.casefold()).replace("\u2011", "-")
    text = re.sub(r"\b(\d+)\s+concurrent\s+", r"\g<1> ", text)
    text = re.sub(
        r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|twelve|sixteen)(?=[ -](?:threads?|cores?|workers?|clients?|builds?|runs?|nodes?)\b)",
        lambda m: _NUMBERS[m[0]],
        text,
    )
    text = re.sub(r"\boff,? then on\b", "disabled then enabled", text)
    text = re.sub(r"\b(?:asm|assembly)\b", "build", text)
    text = re.sub(r"\b(?:primed|warmed|warming|warm) (?:\w+ ){0,3}cache\b", "warmcache", text)
    text = re.sub(r"\b(?:emptied|cleared|clearing|cold) (?:the )?cache\b", "coldcache", text)
    text = re.sub(r"\b(?:each|both|either) sides?\b", "twosided", text)
    text = re.sub(r"\b(?:on (?:the )?wire|wire bytes|network traffic)\b", "wiretotal", text)
    text = re.sub(r"\bsearches\b", "search", text)
    text = re.sub(
        r"\b(?:lowers?|lowered|cuts?|decreases?|decreased|reduces|reducing|fewer|saving|drop)\b",
        "reduced",
        text,
    )
    text = re.sub(r"\b(?:increases?|raising|raises?|raised)\b", "increased", text)
    text = re.sub(r"\b(?:improves|improve|improving)\b", "improved", text)
    text = re.sub(r"\b(?:as fast|speed-up)\b", "faster", text)
    text = re.sub(
        r"\b(?:at |@)(one|two|three|four|five|six|seven|eight|nine|ten|twelve|sixteen)\b",
        lambda m: "at " + _NUMBERS[m[1]],
        text,
    )
    text = re.sub(r"\bcaching\b", "cache", text)
    for pattern, value in _PATTERNS:
        text = pattern.sub(value, text)
    return text


def words(text: str) -> set[str]:
    parts = set()
    for word in _WORD.findall(normalize(text)):
        if word in _STOP or len(word) == 1 and word.isalpha():
            continue
        if (
            word.endswith("s")
            and len(word) > 4
            and not word.endswith(("ss", "os", "ws", "is", "us", "ps"))
        ):
            word = word[:-1]
        parts.add(word)
    return parts


def quantities(text: str) -> set[tuple[str, Decimal]]:
    values = {measurement(m.group()) for m in _AMOUNT.finditer(text)}
    for n, u in _SCALED.findall(normalize(text)):
        values.add(("%" if u == "%" else "x", Decimal(n)))
    for n, u in re.findall(
        r"(?<!\w)(\d+(?:\.\d+)?)\s*(exaflops|petaflops|teraflops|gflops|tflops|iops|kwh)\b",
        text,
        re.IGNORECASE,
    ):
        values.add((u.lower(), Decimal(n)))
    for n in re.findall(r"(?<!\w)(\d+(?:,\d{3})*) bytes?\b", text, re.IGNORECASE):
        values.add(("bytes", Decimal(n.replace(",", ""))))
    return values


def outcomes(claim: str) -> set[tuple[str, Decimal]]:
    """Keep inputs as passage constraints, not mandatory output amounts."""
    target = quantities(claim)
    if any(k in {"%", "x"} for k, _ in target):
        return {(k, v) for k, v in target if k in {"%", "x"}}
    inputs = {
        measurement(m[0])
        for m in _AMOUNT.finditer(claim)
        if re.match(
            r"[ -]+(?:requests?|messages?|reads?|writes?|blocks?|chunks?|pages?|payloads?|records?|buffers?|inputs?|packets?|database|objects?)\b",
            claim[m.end() :],
            re.IGNORECASE,
        )
    }
    return target - inputs


def sign(text: str) -> int:
    q = normalize(text)
    found = set()
    for m in _SIGN.finditer(q):
        if m[1] == "up" and not re.search(r"\b(?:went|was|rose|moved) up\b", q):
            continue
        found.add(-1 if m[1] in _DOWN else 1)
    return found.pop() if len(found) == 1 else 0


def compare_sign(claim: str, result: str) -> int:
    aim = sign(claim)
    observed = sign(result)
    if not aim or not observed:
        return 0
    speed = r"\b(?:faster|slower|speedup|quicker|beat|outperformed|ahead)\b"
    if bool(re.search(speed, claim.lower())) != bool(
        re.search(speed, result.lower())
    ) and re.search(
        r"\b(?:time|latency|sooner|later|earlier|seconds?|ms|duration|took|longer)\b",
        claim + " " + result,
        re.IGNORECASE,
    ):
        observed = -observed
    return aim * observed


@dataclass(frozen=True)
class Arithmetic:
    role: str
    note: str


def named_order(claim: str, line: str) -> Arithmetic | None:
    """Resolve lowercase or multi-word subjects using two explicit time labels."""
    comparator = re.search(
        r"(?:^|,\s*)([\w+.-]+(?: [\w+.-]+){0,2})\s+(?:beat|outperformed|(?:was|ran) faster than)\s+([\w+.-]+(?: [\w+.-]+){0,2}?)(?=\s+(?:in|on|with|for|when|under|at|using)\s|[.?]?$)",
        claim,
        re.IGNORECASE,
    )
    if not comparator:
        return None
    left, right = (n.rstrip(".?") for n in comparator.groups())
    if left.casefold() == right.casefold():
        return None

    def resolve(label: str) -> str | None:
        hits = []
        name = re.escape(label)
        for match in _AMOUNT.finditer(line):
            if measurement(match[0])[0] != "time":
                continue
            if re.match(
                rf"\s+(?:for|with|on|using)\s+{name}(?![\w-])", line[match.end() :], re.IGNORECASE
            ) or re.search(
                rf"(?<![\w-]){name}\s+(?:took|needed|required|finished in|completed in|ran in)\s*$",
                line[: match.start()],
                re.IGNORECASE,
            ):
                hits.append(match[0])
        return hits[0] if len(hits) == 1 else None

    x, y = resolve(left), resolve(right)
    if not x or not y:
        return None
    a, b = measurement(x)[1], measurement(y)[1]
    return Arithmetic(
        "supports" if a < b else "opposes" if a > b else "unresolved",
        f"{left} {x} {'<' if a < b else '>' if a > b else '='} {y} {right}.",
    )


def arithmetic(case: Case, lines: list[str]) -> Arithmetic | None:
    """Compare two explicitly named results in the claim's subject order."""
    if (
        case.scope == "direction"
        and len(lines) == 1
        and (decided := named_order(case.claim, lines[0]))
    ):
        return decided
    rows = columns(lines, 0)
    named = []
    for row in rows:
        hit = re.search(
            r"(?<![\w-])" + re.escape(row["label"]) + r"(?![\w-])", case.claim, re.IGNORECASE
        )
        if hit:
            named.append((hit.start(), row))
    if len(named) == 1 and case.scope == "exact":
        row = named[0][1]
        unit, value = measurement(row["value"])
        wanted = outcomes(case.claim)
        if (
            len(wanted) == 1
            and unit == next(iter(wanted))[0]
            and not re.search(
                r"\b(?:about|approximately|roughly|around|at least|under|less than|more than)\b",
                case.claim,
                re.IGNORECASE,
            )
        ):
            return Arithmetic(
                "supports" if (unit, value) in wanted else "opposes",
                f"{row['label']} measured {row['value']}. Check that named value against the claim.",
            )
    if len(named) != 2 or named[0][0] == named[1][0]:
        return None
    left, right = [r for _, r in sorted(named, key=lambda pair: pair[0])]
    a, x = measurement(left["value"])
    b, y = measurement(right["value"])
    if a != b or case.scope == "exact" and any(k in {"%", "x"} for k, _ in outcomes(case.claim)):
        return None
    note = f"{left['label']} {left['value']} {'=' if x == y else '<' if x < y else '>'} {right['value']} {right['label']}."
    compare = case.claim[: case.claim.casefold().find(right["label"].casefold())]
    expectation = sign(compare)
    if (
        re.search(r"\b(?:faster|slower|quicker|outperformed|beat)\b", compare, re.IGNORECASE)
        and a == "time"
    ):
        expectation = -expectation
    if (
        not expectation
        or x == y
        or not re.search(
            r"\b(?:than|versus|vs|against|over|beat|outperformed|compared)\b",
            case.claim,
            re.IGNORECASE,
        )
    ):
        return Arithmetic("unresolved", note)
    return Arithmetic("supports" if (x > y) == (expectation > 0) else "opposes", note)


@dataclass(frozen=True)
class Fit:
    anchors: list[str]
    gaps: list[str]
    missing: list[str]
    overlap: float
    reason: str


def align(case: Case, text: str) -> Fit:
    target, observed = words(case.claim), words(text)
    # A major version covers patch-level releases, never a different major.
    for name, version in re.findall(
        r"\b([A-Za-z][A-Za-z_.+-]+) (?:v)?(\d+(?:\.\d+)*)\b", case.claim
    ):
        if re.search(
            rf"\b{re.escape(name)} v?{re.escape(version)}(?:\.\d+)+\b", text, re.IGNORECASE
        ):
            observed.add(version)
    if "enabled" in target and re.search(r"\bwith and without\b", text, re.IGNORECASE):
        observed.add("enabled")
    requested = quantities(case.claim)
    measured = quantities(text)
    proper = words(" ".join(_SUBJ.findall(case.claim))) - _UNKNOWN
    if requested and requested <= measured:
        # Unit conversions can legitimately change the digit string.
        target -= set(_WORD.findall(" ".join(m["number"] for m in _AMOUNT.finditer(case.claim))))
    hard = {w for w in target if w in _HARD or any(ch.isdigit() for ch in w) or w in proper}
    gaps = sorted(target - observed)
    missing = sorted(hard - observed)
    anchors = sorted(target & observed, key=lambda k: (k not in hard, k))
    reason = ""
    if _SPEC.search(case.claim) or re.search(
        r"\b(?:any|every|all) (?:workloads|runs|platforms|devices|systems)\b",
        case.claim,
        re.IGNORECASE,
    ):
        reason = "A bounded observation cannot establish this qualifier."
    elif requested and not requested <= measured:
        reason = "The requested quantity or unit is absent."
    elif missing:
        reason = "Missing evidence for " + ", ".join(missing[:4]) + "."
    elif not anchors:
        reason = "There is no shared subject or test condition."
    return Fit(anchors, gaps, missing, len(anchors) / max(1, len(target)), reason)
