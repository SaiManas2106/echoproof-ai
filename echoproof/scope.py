"""Conservative checks for explicit measurements in short English benchmark passages.

Supported numeric forms are deliberately small. A match means the supplied passage
is compatible with the claim, not that an experiment has been independently verified.
"""

import re
from decimal import Decimal

from .rates import RATE, cache_comparison, rate_check, rates
from .schema import Case, Passage
from .storage import storage_check, storage_claim

Disposition = tuple[str, str]
_NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_VERSION = r"\d+(?:\.\d+)*"
_LABEL = re.compile(rf"\b([a-z][a-z_-]*)\s+v?({_VERSION})\b(?!\.\d|%)", re.IGNORECASE)
_IGNORED = frozenset(
    [
        "in",
        "of",
        "on",
        "over",
        "from",
        "below",
        "for",
        "above",
        "by",
        "at",
        "to",
        "than",
        "with",
        "versus",
        "vs",
        "and",
        "was",
        "is",
        "the",
        "a",
        "under",
        "took",
        "using",
        "across",
        "after",
        "before",
        "about",
        "between",
        "around",
        "against",
        "per",
        "reached",
        "quality",
        "level",
    ]
)
_STATISTICS = (
    r"median|p50|50th percentile",
    r"p99|99th percentile",
    r"p95|95th percentile",
    r"p90|90th percentile",
    r"mean|average|averaged",
    r"best|fastest",
)
_METRICS = (
    *_STATISTICS,
    r"latency|response time",
    r"peak|max(?:imum)?",
    r"memory|ram|resident set",
    r"throughput|per second|(?:images|files|requests)/s",
    r"startup|cold starts?|start.up time",
    r"render(?:ing)? time",
    r"build times?|elapsed time|cold builds?",
    r"geometric mean|geomean",
    r"cpu time",
    r"read latency|latency of reads",
    r"writ(?:e|es|ten|ing)|wrote",
    r"file size",
    r"compile time",
    r"frame rate|fps",
    r"sustained throughput",
    r"energy",
    r"per replay",
    r"routing time",
    r"compaction",
    r"load time|loading time",
    r"disk space|more space|less space",
)
_UNITS = {
    "ns": ("time", "0.000000001"),
    "us": ("time", "0.000001"),
    "µs": ("time", "0.000001"),
    "ms": ("time", "0.001"),
    "s": ("time", "1"),
    "min": ("time", "60"),
    "kb": ("bytes", "1000"),
    "mb": ("bytes", "1000000"),
    "gb": ("bytes", "1000000000"),
    "kib": ("bytes", "1024"),
    "mib": ("bytes", "1048576"),
    "gib": ("bytes", "1073741824"),
    "bytes": ("bytes", "1"),
}
_ALIASES = {
    "nanosecond": "ns",
    "microsecond": "us",
    "millisecond": "ms",
    "second": "s",
    "sec": "s",
    "minute": "min",
    "byte": "bytes",
    "percent": "%",
    "times": "x",
    "×": "x",
}
_FIGURE = re.compile(
    rf"(?<![\d.,])({_NUMBER})\s*(%|×|(?:x|times|percent|nanoseconds?|microseconds?|milliseconds?|seconds?|secs?|minutes?|bytes?|[kmg]i?b|[nmuµ]s|s|min|(?:files|images|requests|records|tokens)(?:/s| per second)|fps|rps)\b)",
    re.IGNORECASE,
)
_LOWER = re.compile(
    r"\b(?:reduc(?:ed|tion)|fell|cut|decreas(?:ed|e)|lower(?:ed|ing)?|fewer|smaller|less|shorter|drop(?:ped)?|slower|declined|below|shrank)\b"
)
_HIGHER = re.compile(
    r"\b(?:increas(?:ed|e)|raised|boosted|higher|larger|more|rose|speed advantage|faster|improv(?:ed|ement)|speedups?|grew|rise|gain(?:ed|s)?|above|up from)\b"
)
_NEGATED = re.compile(
    r"\b(?:did not|didn't|never|failed to|could not|couldn't)\s+(?:find|observe|confirm|replicate|reproduce|show|achieve|see|detect|record|measure|test|sample|reach)\b|\bno (?:test|measurements?|change|improvement|increase|speedup|decrease|gain)\b|\b(?:unchanged|flat|(?:no|not) (?:any )?(?:faster|slower|higher|lower)|not (?:a )?(?:gain|increase|improvement))\b"
)
# A percentage or a metric can sit between the denial and the direction.
# Restrict the intervening words to a short measurement phrase so that
# "no errors" cannot negate a later gain, even in the same sentence.
_DENIED_CHANGE = re.compile(
    r"\b(?:no|not|neither)\s+(?:(?:a|an|any|the)\s+)?"
    rf"(?:(?:{_NUMBER}\s*(?:%|percent)|average|mean|overall|measurable|observed|actual|"
    r"significant|statistically|performance|throughput|latency|sustained)\s+){0,4}"
    r"(?:speedups?|gains?|improvements?|increases?|decreases?|reductions?|"
    r"faster|slower|higher|lower)\b"
)
_SPECULATION = re.compile(
    r"\b(?:project(?:ed|ion)|target(?:ed)?|planned|predict(?:ed|ion)|expected|hypothetical|estimated|aim(?:s|ed)? to|forecast)\b"
)
_COMPARE = r"(?:over|vs\.?|versus|than|relative to|against|compared (?:to|with))"


def figures(text: str) -> set[tuple[str, Decimal]]:
    values = rates(text)
    masked = re.sub(RATE, "", text)
    # Size, byte rate and bit rate are distinct. Keep non-second intervals
    # explicit instead of accidentally matching them as a file size.
    large = rf"({_NUMBER})\s+([KMGT]i?[Bb]/(?:min|h)|Ti?B)\b"
    values.update((u, Decimal(n.replace(",", ""))) for n, u in re.findall(large, masked))
    masked = re.sub(large, "", masked)
    if re.search(r"\btwo[ -]?fold\b", masked, re.IGNORECASE):
        values.add(("x", Decimal(2)))
    for number, unit in _FIGURE.findall(masked.lower()):
        alias = _ALIASES.get(unit, _ALIASES.get(unit.removesuffix("s"), unit))
        kind, factor = _UNITS.get(alias, (alias.replace(" per second", "/s"), "1"))
        values.add((kind, Decimal(number.replace(",", "")) * Decimal(factor)))
    return values


def _subject(claim: str) -> tuple[str, list[str]] | None:
    for m in _LABEL.finditer(claim.lower()):
        name = m[1]
        if name in {
            "windows",
            "ubuntu",
            "debian",
            "macos",
            "gcc",
            "clang",
            "msvc",
            "android",
            "ios",
        } and re.search(r"(?:on|under|with|using|for|in) $", claim[: m.start()], re.IGNORECASE):
            continue
        # A possessive followed by a publication year is not a product version.
        if name == "s" and claim[max(0, m.start() - 1) : m.start()] in ("'", "’"):
            continue
        if name in _IGNORED or re.match(
            r"\s*(?:ms|seconds?|[kmgt]i?b|%)\b", claim.lower()[m.end() :]
        ):
            continue
        if name in {"cli", "sdk", "server", "engine", "compiler", "browser", "css"}:
            # Do not let a generic product suffix match another vendor's CLI.
            before = claim[: m.start()].strip().split()
            if before and before[-1].lower() not in _IGNORED:
                name = before[-1].lower() + " " + name
        return name, _versions(name, claim.lower())
    return None


def _versions(name: str, text: str) -> list[str]:
    product = rf"\b{re.escape(name)}\b"
    if not re.search(product, text):
        return []
    # Only inherit the product across a comparison when the next number
    # isn't a measurement (e.g. "240 with X 3 versus 200 with X 2").
    tag = rf"(?:{product}(?:\s+version)?|\bversion)\s+v?({_VERSION})\b"
    units = r"[nmuµ]s|s|seconds?|[gmk]i?b|trials?|runs?|requests?|files?|tokens?|records?|images?|iterations?|[a-z]+ per second"
    units += r"|builds?|executions?|repetitions?|samples?|sessions?|cycles?|jobs?|measurements?|tests?|benchmarks?|starts?"
    units += r"|connections?|threads?|cores?|workers?|clients?|servers?|hosts?|nodes?|machines?"
    followed_by_version = rf"\s+(?:(?:for|with) )?v?({_VERSION})\b(?![.,]\d|%|\s+(?:{units})\b|\s+(?:with|for|on|under|in)\s+{product}\s+\d)"
    second = rf"(?:{_COMPARE}|and|to){followed_by_version}"
    versions = []
    for m in re.finditer(tag, text):
        versions.append(m[1])
        short = re.match(rf"\s+{second}", text[m.end() :])
        if short:
            versions.append(short[1])
    if len(set(versions)) == 1:
        # "X 5 reduced build time compared with 4" may put the metric
        # between a product version and a bare comparison.
        implicit = _COMPARE + followed_by_version
        versions.extend(re.findall(rf"\b{implicit}", text))
    return list(dict.fromkeys(versions))


def _matches(wanted: str, observed: str) -> bool:
    return observed == wanted or observed.startswith(wanted + ".")


def version_mismatch(claim: str, text: str) -> bool:
    target = _subject(claim)
    if not target:
        return False
    name, requested = target
    measured = _versions(name, text.lower())
    return bool(
        measured
        and (
            any(not any(_matches(w, v) for w in requested) for v in measured)
            or (
                len(measured) >= 2
                and any(not any(_matches(w, v) for v in measured) for w in requested)
            )
        )
    )


def _direction(text: str) -> int:
    return int(bool(_HIGHER.search(text))) - int(bool(_LOWER.search(text)))


def _paired_values(
    text: str, name: str, target: str, base: str
) -> tuple[Decimal, Decimal, str] | None:
    """Extract comparable 'A produced n vs m for B' or 'n on A to m on B' values."""
    ver = rf"{re.escape(name)}\s+v?({_VERSION})\b"
    number = rf"({_NUMBER})"
    units = r"[a-z]+ per second|(?:images|files|requests)/s|[nmuµ]s|seconds?|s|gb|mb|mib|gib"
    before = rf"{number}\s*(?:({units})(?: per (?:operation|request|item))?\s+)?(?:on|in|for|under|with)\s+{ver}"
    samples = [(v, n, u) for n, u, v in re.findall(before, text)]
    if len(samples) < 2:
        after = rf"{ver}\s+(?:averaged|generated|exported|imported|processed|handled|packed|achieved|reached|recorded|ingested|took|used|at)\s+{number}(?:\s*({units})\b)?"
        samples.extend(re.findall(after, text))
    if len(samples) != 2 or len({u for _, _, u in samples if u}) != 1:
        return None
    values = {v: Decimal(n.replace(",", "")) for v, n, _ in samples}
    a = next((x for v, x in values.items() if _matches(target, v)), None)
    b = next((x for v, x in values.items() if _matches(base, v)), None)
    if a is None or b is None:
        return None
    return a, b, next(u for _, _, u in samples if u)


def _values_direction(
    text: str, name: str, target: str, base: str, *, speed: bool = False
) -> int | None:
    pair = _paired_values(text, name, target, base)
    if pair is None:
        # A ratio of durations reports which version is slower, even if a
        # replication mentions the releases in the opposite order to the claim.
        ver = rf"{re.escape(name)}\s+v?({_VERSION})\b"
        ratios = re.findall(
            rf"{ver}\s+took\s+({_NUMBER})\s+times as long(?: to [^.;]{{1,60}}?)? as {ver}", text
        )
        if len(ratios) != 1:
            return None
        left, number, right = ratios[0]
        ratio = Decimal(number.replace(",", ""))
        if ratio <= 0:
            return None
        delta = int(ratio > 1) - int(ratio < 1)
        if _matches(target, right) and _matches(base, left):
            delta = -delta
        elif not (_matches(target, left) and _matches(base, right)):
            return None
        return -delta if speed else delta
    a, b, unit = pair
    delta = int(a > b) - int(a < b)
    # A shorter measured duration means higher speed. A rate compares directly.
    if speed and unit in {"ns", "us", "µs", "ms", "s", "second", "seconds"}:
        return -delta
    return delta


_REPEATED_ACTIVITY = re.compile(
    r"(?:^|[.!?]\s+|,\s+)we (?:played|imported|rendered|exported|converted|decoded|processed)\b"
    r"[^.!?]{1,120}\b(?:[2-9]|[1-9]\d+|two|three|four|five|six|seven|eight|nine|ten) times "
    r"(?:per|with each|for each) (?:release|version)\b[^.!?]{0,60}"
    r"\bon (?:our (?:own |test )?|the same )(?:server|machine|workstation|laptop|device)\b"
)


def repeated_activity(claim: str, passage: str) -> bool:
    """A first-person workload description needs two measurements and a test setting."""
    claim, text = claim.lower(), passage.lower()
    match = _REPEATED_ACTIVITY.search(text)
    subject = _subject(claim)
    if not match or not subject or len(subject[1]) != 2:
        return False
    if re.search(r'["“”]|\b(?:according to|quoted|copied|as reported by|no new tests)\b', text):
        return False
    name, (target, base) = subject
    if re.search(rf"\bfrom {re.escape(name)} \d[\d.]* to ", claim):
        target, base = base, target
    pair = _paired_values(text[match.end() :], name, target, base)
    if pair is None:
        return False
    a, b, unit = pair
    rate = re.search(r"\b([a-z]+) per second\b", claim)
    if rate and rate[1] not in {"more", "fewer"} and rate[0] != unit:
        return False
    if " time" in claim and unit not in {"ns", "us", "µs", "ms", "s", "second", "seconds"}:
        return False
    percentages = re.findall(rf"({_NUMBER})%", claim)
    return not percentages or (
        len(percentages) == 1
        and b > 0
        and abs(a - b) * 100 == Decimal(percentages[0].replace(",", "")) * b
    )


def _relevant_text(claim: str, text: str) -> str | None:
    """Keep distinct measured quantities attached to the metric in their clause."""
    for pair in ((r"import(?:s|ed|ing)?", r"export(?:s|ed|ing)?"), (r"playback", r"recording")):
        for operation, other in (pair, pair[::-1]):
            if re.search(rf"\b{operation}\b", claim) and re.search(rf"\b{other}\b", text):
                sentences = re.split(r"(?<!\d)[.;]\s+|[.]\s+(?!\d)", text)
                keep = [s for s in sentences if re.search(rf"\b{operation}\b", s)]
                if keep and any(re.search(rf"\b{other}\b", s) for s in keep):
                    return None
                if keep:
                    text = " ".join(keep)
    topics = [
        r"throughput|per second|(?:images|files|requests)/s",
        r"latency|response time",
        r"memory|ram",
        r"startup|cold start",
        r"build time|elapsed time|cold builds?",
        r"render(?:ing)? time",
    ]

    def mixed(part: str) -> bool:
        return any(
            sum(bool(re.search(rf"\b(?:{m})\b", part)) for m in group) > 1
            for group in (_STATISTICS, topics, (r"read latency", r"write latency"))
        )

    if mixed(text):
        # A number for median latency cannot substantiate the p95, even when both
        # clauses mention latency. Avoid guessing how parallel lists are paired.
        required = [m for m in _METRICS if re.search(rf"\b(?:{m})\b", claim)]
        if required:
            parts = re.split(
                r"[.;]\s+|,\s+(?!a[n]? \d+(?:\.\d+)?% (?:reduction|increase|drop|gain))|\s+(?:but|while|whereas|and)\s+",
                text,
            )
            matches = [p for p in parts if all(re.search(rf"\b(?:{m})\b", p) for m in required)]
            if len(matches) != 1 or mixed(matches[0]) or "respectively" in text:
                return None
            return matches[0]

    topic = next((m for m in topics if re.search(rf"\b(?:{m})\b", claim)), None)
    if not topic:
        return text
    parts = re.split(
        r"(?<!\d)[.;]\s+|[.]\s+(?!\d)|\s+(?:but|while|whereas|and)\s+(?=(?:the )?(?:memory|ram|throughput|latency|startup|response|p\d\d|mean|average|median|peak)\b)",
        text,
    )
    selected = [p for p in parts if re.search(rf"\b(?:{topic})\b", p)]
    return " ".join(selected) or text


def _attributed_version(case: Case, passage: Passage, name: str, versions: list[str]) -> bool:
    """A narrowly scoped abbreviation can inherit context, never a new origin."""
    if len(passage.links) != 1 or not re.search(
        r"\b(?:points? to|links? to|cites?|quotes?|credits?|summarizes|attributes?)\b",
        passage.text,
        re.IGNORECASE,
    ):
        return False
    source = next((p for p in case.passages if p.id == passage.links[0]), None)
    if source is None or source.id == passage.id:
        return False
    text = passage.text.lower()
    if re.search(r"\b(?:we|our|ourselves)\b", text) or not re.search(
        rf"\b{re.escape(name)}\b", text
    ):
        return False
    if _subject(text):
        return False
    # Require explicit attribution to the linked publisher and a compatible
    # measurement. A generic hyperlink must not fill in missing product names.
    if source.publisher.casefold() not in passage.text.casefold():
        return False
    if not figures(passage.text).intersection(figures(source.text)):
        return False
    found = _versions(name, source.text.lower())
    return all(any(_matches(v, w) for w in found) for v in versions)


def _ordered_times(subject: tuple[str, list[str]] | None, text: str) -> dict[str, Decimal]:
    """Keep ordered build timings bound to the two releases tested in that order."""
    if not subject or re.search(r"\b(?:reverse|reversed|opposite order)\b", text):
        return {}
    product = re.escape(subject[0])
    versions = re.findall(
        rf"\b{product} v?({_VERSION})\s+{_COMPARE}\s+(?:{product} )?v?({_VERSION})\b", text
    )
    times = re.findall(
        rf"\b(?:build|compile|render|execution) times? (?:of |were |was )?({_NUMBER})\s*(ms|seconds?|s) "
        rf"(?:versus|vs\.?|compared (?:to|with)) ({_NUMBER})\s*(ms|seconds?|s)\b",
        text,
    )
    if len(versions) != 1 or len(times) != 1 or _versions(subject[0], text) != list(versions[0]):
        return {}
    a, u, b, v = times[0]
    quantities = [figures(a + u), figures(b + v)]
    if any(len(q) != 1 for q in quantities):
        return {}
    return {release: next(iter(q))[1] for release, q in zip(versions[0], quantities, strict=True)}


def scope_check(case: Case, passage: Passage) -> Disposition | None:
    claim, full = case.claim.lower(), passage.text.lower()
    if re.search(
        r"\b(?:each|every|all) (?:measured |individual )?(?:rounds?|trials?|iterations?|runs?)\b",
        claim,
    ) and not re.search(
        r"\b(?:each|every|all) (?:measured |individual )?(?:rounds?|trials?|iterations?|runs?)\b",
        full,
    ):
        return "unclear", "An aggregate does not establish a result in each individual trial."
    # A caller cannot turn a numerical promise into a direction-only check.
    # Rates and benchmark sizes have their own dimensional checks below.
    if case.scope == "direction" and re.search(r"\d\s*(?:%|percent\b|[x×]\b)", claim):
        return "unclear", "This claim specifies a magnitude. Use exact scope or remove the number."
    if re.search(
        r"\b(?:all|any|every) (?:systems?|workloads?|platforms?|machines?|configurations?|deployments?)\b",
        claim,
    ):
        return "unclear", "A finite benchmark cannot establish a guarantee for every deployment."
    for operation in ("playback", "recording", "import", "export"):
        if re.search(rf"\b{operation}(?:s|ed|ing)?\b", claim):
            term = rf"\b{operation}(?:s|ed|ing)?\b"
            if not re.search(term, full) or re.search(rf"\b(?:skipped|no|without) {term}", full):
                return "irrelevant", "The requested operation was not measured here."
    text = _relevant_text(claim, full)
    if text is None:
        return "unclear", "The requested metric cannot be isolated from the other results."
    year = re.search(r"['’]s ((?:19|20)\d{2})\b", claim)
    if year and year[1] not in re.findall(r"\b(?:19|20)\d{2}\b", full):
        cited = [p for p in case.passages if p.id in passage.links]
        if len(cited) != 1 or not re.search(rf"\b{year[1]}\b", cited[0].text):
            return "irrelevant", "This passage does not identify the requested study year."
    guard, measured = rate_check(case.claim, passage.text)
    if guard:
        return guard
    subject = _subject(claim)
    storage = storage_claim(claim)
    cached = "throughput" in claim and bool(re.search(r"\bcache\b", claim))
    if not (storage or cached) and case.scope == "direction" and not _direction(claim):
        return "unclear", "The requested direction could not be established."
    upper = bool(re.search(r"\b(?:up to|at most|as much as)\b", claim))
    if case.scope == "exact" and upper != bool(
        re.search(r"\b(?:up to|at most|as much as)\b", text)
    ):
        return "irrelevant", "An upper bound and a measured average are different claims."
    micro = r"\b(?:microbenchmarks?|per operation|ns/op)\b"
    if (
        re.search(micro, claim)
        and re.search(r"\b(?:full applications?|end.to.end)\b", full)
        and not re.search(micro, full)
    ):
        return (
            "irrelevant",
            "An application-wide result does not establish an operation-level measurement.",
        )
    pair = _ordered_times(subject, full)
    if pair and subject and case.scope == "exact" and len(subject[1]) == 1:
        selected = pair.get(subject[1][0])
        if selected is None or figures(case.claim) != {("time", selected)}:
            return "irrelevant", "The requested time does not belong to this version."
    elif version_mismatch(claim, full):
        return "irrelevant", "This measurement explicitly compares different product versions."
    if subject:
        name, versions = subject
        found = _versions(name, full)
        if not found:
            if not _attributed_version(case, passage, name, versions):
                return "irrelevant", "The named product and version are absent from this passage."
        elif any(not any(_matches(v, w) for w in found) for v in versions):
            return "unclear", "The passage does not identify both versions in the comparison."
    # Keep a named workload and an explicit setting attached to the claim.
    # A passage can use the name alone ("on Willow") after identification.
    workloads = r"(?:codebase|workload|dataset|project|application|trace|clip|photos|import|circuit|request test|map|archive|session|collection)"
    for target in re.findall(
        rf"\b(?:on|for|during|in|decoding) (?:the )?([\w.-]+(?: [\w.-]+)?) {workloads}\b", claim
    ):
        if not re.search(rf"\b{re.escape(target)}\b", full):
            return "irrelevant", "The named workload is absent from this measurement."
    for setting in re.findall(r"\b(?:quality|level|batch size|resolution) \d+\b", claim):
        if not re.search(rf"\b{re.escape(setting)}\b", full):
            return "irrelevant", "This measurement does not establish the requested setting."
    if not subject and "compiler" in claim:
        product = re.search(r"\b(\w+) compiler\b", claim)
        if product and product[1] not in full:
            return "irrelevant", "The compiler named in this claim is absent from the passage."
    if "peak" in claim and re.search(
        r"\b(?:did not|didn't|never) (?:measure|record|sample) (?:the )?peak\b|\bpeak (?:usage )?was (?:never|not) (?:measured|recorded|sampled)\b",
        full,
    ):
        return "irrelevant", "The source explicitly says peak usage was not recorded."
    for feature in re.findall(r"\b(\w+) scheduler\b", claim):
        if not re.search(rf"\b{re.escape(feature)}\b", full):
            return "irrelevant", "The named scheduler is absent from this measurement."
    for metric in _METRICS:
        pattern = rf"\b(?:{metric})\b"
        requested_metric = re.search(pattern, claim)
        if requested_metric and not re.search(pattern, text):
            return (
                "irrelevant",
                f"The passage does not establish the requested metric ({requested_metric[0]}).",
            )
    if _NEGATED.search(text) or _DENIED_CHANGE.search(text) or _SPECULATION.search(text):
        return "unclear", "A denial, prediction or target cannot establish a measured change."
    if storage:
        return storage_check(case, passage)
    if cached:
        return cache_comparison(claim, full, case.scope == "exact")
    if case.scope == "exact":
        requested = figures(case.claim)
        if not requested:
            return "unclear", "The requested exact quantity or unit is not supported."
        if not requested.issubset(figures(passage.text if text == full else text)):
            return "irrelevant", "The requested quantity and unit are missing for this metric."
    wanted, observed = _direction(claim), _direction(text)
    if re.search(r"\b(?:faster|slower|speedups?)\b", claim):
        # A change in latency is not the same percentage change in speed.
        # Never borrow the sign or magnitude of an unrelated resource metric.
        duration = re.search(
            r"\b(?:latency|duration|elapsed time|response time|execution time|runtime)\b", text
        )
        speed = re.search(r"\b(?:speedups?|speed|faster|slower|throughput|per second)\b", text)
        if (
            re.search(
                r"\b(?:memory (?:use|usage)|peak memory|file size|disk space|power consumption|energy consumption)\b",
                text,
            )
            and not speed
        ):
            return "irrelevant", "A resource measurement does not establish a change in speed."
        if duration and not speed:
            if case.scope == "exact":
                return (
                    "unclear",
                    "A percentage change in duration is not a percentage change in speed.",
                )
            observed = -observed
    # A measured gain can coexist with a regression on another operation.
    # An existential claim allows that. A universal improvement does not.
    if _HIGHER.search(text) and _LOWER.search(text):
        if (
            (
                re.search(r"\bfaster\b", claim)
                and re.search(r"\bfaster\b", text)
                and re.search(
                    r"\b(?:runtime|elapsed time|duration) (?:fell|dropped|decreased) from\b", text
                )
                and not _LOWER.search(
                    re.sub(
                        r"\b(?:runtime|elapsed time|duration) (?:fell|dropped|decreased) from\b",
                        "",
                        text,
                    )
                )
            )
            or (upper or "at least one" in claim)
            and re.search(r"\b(?:speedups?|faster)\b", text)
        ):
            observed = 1
        else:
            return "unclear", "Mixed directions require a more specific comparison."
    if re.search(r"\b(?:every|all|always)\b", claim) and re.search(
        r"\b(?:some|edge cases?|varied|up to)\b", text
    ):
        return "unclear", "A qualified result cannot establish an improvement in every case."
    # A time improvement is a reduction. Avoid guessing a sign for mixed changes.
    if (
        re.search(r"\b(?:build time|render time|latency|cold builds?|elapsed time)\b", claim)
        and re.search(r"\b(?:improvement|improved|faster)\b", text)
        and not re.search(r"\b(?:increased|higher|rose|grew|slower)\b", text)
    ):
        observed = -1
    if wanted and subject and len(subject[1]) == 2:
        name, (a, b) = subject
        if re.search(rf"\bfrom {name} \d[\d.]* to ", claim):
            a, b = b, a
        raw = _values_direction(
            text, name, a, b, speed=bool(re.search(r"\b(?:faster|slower|speedups?)\b", claim))
        )
        if a in pair and b in pair and re.search(r"\b(?:faster|slower)\b", claim):
            raw = int(pair[a] < pair[b]) - int(pair[a] > pair[b])
        if raw is not None:
            if not raw:
                return "unclear", "The reported measurements are equal."
            observed = raw
        elif re.search(
            rf"\b{name} v?{re.escape(b)}\b.{{0,80}}?\b{_COMPARE}\s+(?:{name} )?v?{re.escape(a)}\b"
            rf"|\bfrom {name} v?{re.escape(a)}\b to (?:{name} )?v?{re.escape(b)}\b",
            text,
        ):
            observed = -observed
    if measured is not None:
        observed = measured
    if wanted and observed and wanted != observed:
        if "at least one" in claim:
            return "irrelevant", "One contrary example does not disprove an existential claim."
        return "opposes", "The reported change runs in the opposite direction."
    if wanted and not observed and not passage.links:
        return "unclear", "The direction of change could not be established from the passage."
    return None
