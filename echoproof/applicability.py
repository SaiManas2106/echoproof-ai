"""Bind deployment qualifiers to an observed result in a short benchmark summary.

This is a deliberately bounded English grammar. Missing data cannot prove a
target-specific claim. A different setting is not an opposing measurement.
"""

import re
from dataclasses import dataclass

from .schema import Passage

# Canonical families, aliases and version boundaries. Never conflate Linux with
# a distribution, or a provider with one of its execution environments.
_TERMS = {
    "system": [
        r"windows(?: server)?",
        r"macos|mac os x|os x",
        r"ubuntu",
        r"debian",
        r"linux",
        r"fedora",
        r"alpine(?: linux)?",
        r"rhel|red hat enterprise linux",
        r"android",
        r"ios",
        r"freebsd",
        r"chromeos",
        r"wsl2?",
    ],
    "compiler": [
        r"gcc|gnu compiler collection",
        r"msvc|microsoft visual c\+\+",
        r"apple clang",
        r"clang",
        r"icc",
        r"mingw(?:-w64)?",
        r"llvm",
    ],
    "architecture": [
        r"x86[-_ ]?64|amd64|x64",
        r"aarch64|arm[-_ ]?64",
        r"armv7(?:l)?",
        r"risc[- ]?v(?:64)?",
        r"wasm(?:32|64)?|webassembly",
        r"x86(?![-_ ]?64)",
    ],
    "runtime": [
        r"(?:aws |amazon )?lambda",
        r"(?:aws |amazon )?ec2",
        r"azure functions?",
        r"(?:google )?cloud run",
        r"cloudflare workers?",
        r"fargate",
        r"kubernetes|k8s",
        r"docker",
        r"bare[ -]metal",
        r"graviton\d*",
        r"node(?:\.js|js)",
        r"openjdk",
        r"jvm",
        r"chrome",
        r"firefox",
        r"safari",
    ],
    "state": [
        r"cold[ -]starts?",
        r"warm[ -]starts?",
        r"cold[ -]cache|cleared (?:the )?cache",
        r"warm[ -]cache|warmed (?:the )?cache",
        r"cold[ -](?:file[ -]?system|page) cache|cleared (?:the )?(?:file[ -]?system|page) cache",
        r"warm[ -](?:file[ -]?system|page) cache|warmed (?:the )?(?:file[ -]?system|page) cache",
    ],
    "threading": [
        r"multithreading enabled|multi[ -]threaded",
        r"multithreading disabled|single[ -]threaded",
    ],
    "build": [
        r"release[ -]builds?",
        r"debug[ -]builds?",
        r"full[ -]builds?",
        r"incremental[ -]builds?",
        r"clean[ -]builds?",
    ],
    "tier": [
        r"low[ -]end",
        r"high[ -]end",
        r"mid[ -]range",
    ],
    "capacity": [
        r"\d+ (?:[\w.-]+ )?(?:machines|hosts|nodes|instances)",
        r"(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve|sixteen|thirty-two|sixty-four)[ -](?:concurrent[ -])?(?:threads?|workers?|clients?|vcpus?|cores?|processes?|connections?|users?)",
        r"\d+\s*(?:[gmt]i?b)\s+(?:of\s+)?(?:ram|memory)",
        r"concurrency (?:of )?\d+",
        r"pipeline (?:depth )?(?:of )?\d+",
    ],
    "suite": [
        r"pyperformance",
        r"speedometer",
        r"jetstream",
        r"geekbench",
        r"sysbench",
        r"tpc-c",
        r"tpc-h",
        r"ycsb",
    ],
    "hardware": [
        r"(?:intel )?core i[3579]-[\w-]+",
        r"(?:amd )?ryzen [3579] \w+",
        r"(?:apple )?m\d(?: pro| max| ultra)?",
        r"(?:nvidia )?(?:(?:rtx|gtx) )?[ah]\d{2,3}",
        r"(?:nvidia )?rtx ?\d{4}(?: ti)?",
        r"raspberry pi \d+",
        r"macbook (?:pro|air)",
    ],
}
_TOKEN = re.compile(
    r"(?<!\w)(?:"
    + "|".join(
        f"(?P<t{i}>{pattern})"
        for i, pattern in enumerate(p for family in _TERMS.values() for p in family)
    )
    + r")(?!\w)(?:\s+(?:version\s+|v)?(?P<version>\d+(?:\.\d+)*)(?![\w%]|\.\d))?",
    re.IGNORECASE,
)
_FAMILIES = [kind for kind, terms in _TERMS.items() for _ in terms]
_NAMED = re.compile(
    r"\b(?:on|for|in|under|against|using|running|with|during)\s+"
    r"(?:(?:our|the|my|a|an|their|your|[\w.-]+['’]s)\s+)?"
    r"(?P<name>(?:[\w.-]+[ -]){0,3}(?:api|endpoint|service|pipeline|backend|deployment|website|"
    r"app|application|serverless function|cluster|workload|dataset|query set|dashboard|test suite|benchmark suite))\b",
    re.IGNORECASE,
)
_SETTING = re.compile(
    r"\b(?:on|under|using|with|inside|running on|deployed to|in)\s+"
    r"(?:(?:the|our|my|their|your|a|an)\s+)?"
    r"(?P<target>[\w+.-]+(?:\s+[\w+.-]+){0,3})[.?]?$",
    re.IGNORECASE,
)
_GENERIC = re.compile(
    r"(?:tested |the |our |these |both |all |published |reported |selected |their |real[ -]world |representative |synthetic |a |several |same )*(?:benchmarks?|tests?|runs?|trials?|measurements?|examples?|workloads?|requests?|averages?|average|cases?|builds?|comparisons?|experiments?|applications?|hardware|datasets?|results?|practice|total|size)\b",
    re.IGNORECASE,
)
# The author of a report and the person asking a question are different
# principals. A text match on "our" cannot establish a shared deployment.
_RELATIVE_TARGET = re.compile(
    r"\b(?:our|your|my|ours|yours)\b"
    r"|\b(?:for|to|by|among)\s+(?:us|me|you)\b"
    r"|\b(?:we|i|you)\s+(?:(?:will|would|actually|currently)\s+)?"
    r"(?:deploy|migrate|upgrade|ship|use|run|install|switch|roll out|host)\b",
    re.IGNORECASE,
)
_AUDIENCE = re.compile(
    r"\b(?:live|customer|user|production|end[ -]user|real[ -]user)[ -]"
    r"(?:traffic|requests?|workloads?|sessions?|deployments?|jobs?|queries|transactions?)\b",
    re.IGNORECASE,
)
_SPLIT = re.compile(
    r"(?<=[.!?;])\s+|,\s*(?:but|while|whereas|yet|although)\s+|\s+(?:but|whereas|while)\s+",
    re.IGNORECASE,
)
_MENTION = re.compile(
    r"\b(?:except|unlike|without|excluding|excluded|unsupported|unmeasured|untested|not|never|"
    r"only mentioned|documentation|mentions?|discuss(?:ed|es)?|future|planned|next year|roadmap|"
    r"(?:also )?supports?|compatible with|targets?|availability|available (?:for|on)|"
    r"will test|will run|intend|recommend|notebook mentions|port to|download for|"
    r"no (?:runs?|tests?|results?|measurements?|data)|skipped|rather than|instead of)\b",
    re.IGNORECASE,
)
# Identify the same observation for "9 percent" and "9%". Direction,
# precision and percentage points are still checked by the scope audit.
_RESULT = re.compile(
    r"\b(?:faster|slower|higher|lower|less|more|smaller|bigger|larger|shorter|improv\w*|"
    r"speedups?|reduc\w*|gains?|increas\w*|decreas\w*|rose|dropped|grew|took|cut|fell|"
    r"per second|outperform\w*|elapsed|reached|scored|occupied|"
    r"accelerat\w*|outpac\w*)\b|\d\s*(?:%|percent\b|(?-i:x)\b|ms\b|[mun]s\b|seconds?\b|[kmgt]i?b/(?:s|min|h)\b|fps\b)",
    re.IGNORECASE,
)
_SETUP = re.compile(
    r"\b(?:benchmarks?|benchmarked|ran|runs?|used|measured|built|compiled|configured|tested|timed|tests?|using|setup|hardware|machine|environment|executed|profiled|trials?|host|platform|system|workload|dataset|device|compiler|warmed|cleared|replayed|timing|example|study)\b",
    re.IGNORECASE,
)
_UNCERTAIN = re.compile(
    r"\b(?:retract(?:ed|ion)|withdrawn|withdrew|invalidated|discarded (?:the|these|our) results|"
    r"not (?:statistically )?significant|inconclusive|no (?:clear |reliable |significant |consistent |statistically significant )+(?:change|winner|difference|effect|advantage|gain|speedup|improvement)|"
    r"(?:interval|ci)\b.{0,55}\b(?:cross(?:ed|es)|includ(?:es|ed)|spans?) (?:zero|0)\b)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Condition:
    kind: str
    phrase: str
    token: str
    version: str = ""


@dataclass(frozen=True)
class Binding:
    status: str
    reason: str
    text: str
    failed: tuple[str, ...] = ()


_COUNTS = dict(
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
            "thirty-two",
            "sixty-four",
        ],
        (*range(1, 11), 12, 16, 32, 64),
        strict=True,
    )
)


def _normalize_count(match: re.Match[str]) -> str:
    return str(_COUNTS.get(match[0], match[0]))


def _tokens(text: str) -> list[Condition]:
    items = []
    for m in _TOKEN.finditer(text):
        if re.match(
            r"\s+(?:team|contributors|developers|project|maintainers|foundation)\b",
            text[m.end() :],
            re.IGNORECASE,
        ):
            continue
        idx = next(i for i, group in enumerate(m.groups()[:-1]) if group)
        # Exact devices retain their model numbers.
        kind = _FAMILIES[idx]
        token = str(idx)
        if kind in {"hardware", "capacity"}:
            token = re.sub(r"^[a-z-]+(?= )", _normalize_count, m[0].lower())
            token = re.sub(r"\s+of\s+|[ -]+", " ", token)
            token = token.replace("pipeline depth ", "pipeline ")
        items.append(Condition(kind, m[0], token, m["version"] or ""))
    return items


def _literal(phrase: str) -> Condition:
    return Condition("workload", phrase, phrase.lower())


def requirements(claim: str) -> tuple[Condition, ...]:
    items = _tokens(claim)
    if _RELATIVE_TARGET.search(claim):
        items.append(Condition("owner", "the requested deployment", "unbound"))
    for audience in _AUDIENCE.finditer(claim):
        items.append(_literal(audience[0]))
    for qualifier in re.finditer(
        r"\b(?:git|npm|cargo|pip) [a-z][\w-]*\b(?= (?:ran|took|was|completed|command))"
        r"|\b(?:un)?cached \d+(?:\.\d+)? [kmgt]i?b (?:files?|objects?)\b",
        claim,
        re.IGNORECASE,
    ):
        items.append(_literal(qualifier[0]))
    if "per call" in claim.lower() or "per invocation" in claim.lower():
        for symbol in re.findall(r"\b[A-Za-z]+[a-z][A-Z][A-Za-z0-9_]*\b", claim):
            items.append(_literal(symbol))
    for benchmark in re.finditer(r"\b([A-Z][\w.-]+)(?: \d+(?:\.\d+)*)? score\b", claim):
        if not _tokens(benchmark[0]):
            items.append(_literal(benchmark[1]))
    for build in re.finditer(
        r"\b(?:clean|full|incremental|debug|release) builds? of ([\w-]+)", claim, re.IGNORECASE
    ):
        items.append(_literal(build[1]))
    if "throughput" in claim.lower() and "cache" in claim.lower():
        # The rate checker handles joint warm and cold requests separately.
        items = [c for c in items if not (c.kind == "state" and "cache" in c.phrase.lower())]
    for m in _NAMED.finditer(claim):
        phrase = m["name"]
        if phrase.lower() != "pipeline" and not _GENERIC.fullmatch(phrase) and not _tokens(phrase):
            items.append(_literal(phrase))
    # Preserve otherwise unknown trailing names. Do not silently drop a new
    # cloud service, chip or proprietary benchmark simply because it is novel.
    tail = _SETTING.search(claim)
    if tail:
        target = tail["target"].rstrip(".")
        if (
            not _tokens(target)
            and not _GENERIC.fullmatch(target)
            and not re.search(r"\bcompared\s+$", claim[: tail.start()], re.IGNORECASE)
            and not re.search(
                r"\b(?:than|versus|over|by|compared|from|average|during|at|with|under|using|in|on|to|per|level|quality|across|cache)\b",
                target,
                re.IGNORECASE,
            )
            and not re.search(
                r"\b(?:codebase|project|trace|clip|photos|import|circuit|request test|map|archive|session|collection|microbenchmarks?)\b",
                target,
                re.IGNORECASE,
            )
            and not any(c.phrase.lower() in target.lower() for c in items)
            and re.search(
                r"[A-Z]|^production\b|^staging\b|[-_]|\b(?:api|cloud|container|machine|runtime|database|model|server|device|compiler|service|pipeline)\b",
                target,
            )
        ):
            items.append(_literal(target))
    return tuple(dict.fromkeys(items))


def _found(condition: Condition, text: str, tokens: list[Condition]) -> str | None:
    if condition.kind == "workload":
        name = re.escape(condition.phrase).replace(r"\ ", r"[\s-]+")
        exact = re.search(rf"(?<!\w){name}(?!\w)", text, re.IGNORECASE)
        if exact:
            return exact[0]
        # An application named in the claim is sometimes referred to by name alone.
        short = re.sub(
            r" (?:workload|application|dataset|query set)$",
            "",
            condition.phrase,
            flags=re.IGNORECASE,
        )
        if short != condition.phrase and short[0].isupper():
            match = re.search(rf"(?<!\w){re.escape(short)}(?!\w)", text, re.IGNORECASE)
            if match:
                return match[0]
        return None
    for other in tokens:
        if other.kind != condition.kind:
            continue
        if condition.phrase.lower() == "linux" and other.phrase.lower().split()[0] in {
            "ubuntu",
            "debian",
            "alpine",
            "fedora",
            "rhel",
        }:
            return other.phrase
        if other.token == condition.token and (
            not condition.version
            or other.version == condition.version
            or other.version.startswith(condition.version + ".")
        ):
            return other.phrase
    return None


_PAIR = re.compile(
    r"(?P<head>.*?\b(?:at|of|was|were|by|took|measured|recorded|observed)\s+)"
    r"(?P<a>\d+(?:\.\d+)?\s*(?:%|ms|seconds?|[mun]s)\s+[^;]{1,70}?)\s+and\s+"
    r"(?P<b>\d+(?:\.\d+)?\s*(?:%|ms|seconds?|[mun]s)\s+[^;]{1,70})$",
    re.IGNORECASE,
)


def _observations(text: str, needed: tuple[Condition, ...]) -> list[str]:
    parts = _SPLIT.split(text)
    # Keep concurrent client setup together when neither half is a result.
    # Never join the measured timings of two clients.
    if " while " in text.lower():
        parts = re.split(r"(?<=[.!?;])\s+", text)
        parts = [
            piece
            for part in parts
            for piece in (_SPLIT.split(part) if _RESULT.search(part) else [part])
        ]
    windows = []
    for i, part in enumerate(parts):
        if not _RESULT.search(part) or _MENTION.search(part):
            continue
        # A setup can qualify the adjacent result. Never borrow conditions
        # from a second result or an unrelated support/compatibility sentence.
        start = i
        while start > 0 and i - start < 2:
            prior = parts[start - 1]
            if (
                _MENTION.search(prior)
                or _RESULT.search(prior)
                or not (
                    _SETUP.search(prior)
                    or re.search(
                        r"\b(?:client|server) (?:repeatedly )?requested\b", prior, re.IGNORECASE
                    )
                )
            ):
                break
            start -= 1
        end = i + 1
        # A following method sentence can specify how *that* value was
        # aggregated. Do not treat a later environment mention as evidence.
        if end < len(parts):
            after = parts[end]
            if (
                (
                    re.match(
                        r"(?:we|they|the team) (?:used|took|averaged|reported) (?:the |a )?(?:median|mean|average)\b",
                        after,
                        re.IGNORECASE,
                    )
                    and not _MENTION.search(after)
                    and not _RESULT.search(after)
                    and not _tokens(after)
                    and not any(c in after.lower() for c in (" api", " workload", " dataset"))
                )
                or re.match(
                    r"^(?:the )?(?:cluster|server|system|engine) (?:sorted|processed|read|wrote) \d",
                    after,
                    re.IGNORECASE,
                )
                and not _RESULT.search(after)
            ):
                end += 1
        # "X ms on A and Y ms on B" carries two separate observations.
        # Only share the subject and metric. Never import a sibling value.
        pair = _PAIR.fullmatch(part)
        if pair and any(
            bool(_found(c, pair["a"], _tokens(pair["a"])))
            != bool(_found(c, pair["b"], _tokens(pair["b"])))
            for c in needed
        ):
            for side in ("a", "b"):
                windows.append(" ".join([*parts[start:i], pair["head"] + pair[side]]))
            continue
        if (
            end < len(parts)
            and re.search(
                r"\b(?:in|for) (?:this|that) (?:test|run|experiment)\b", parts[end], re.IGNORECASE
            )
            and not _tokens(parts[end])
            and not _MENTION.search(parts[end])
        ):
            end += 1
        windows.append(" ".join(parts[start:end]))
    return windows


def bind(doc: Passage, needed: tuple[Condition, ...]) -> Binding:
    if any(c.kind == "owner" for c in needed):
        return Binding(
            "unverified",
            "Setting unverified. The report cannot identify whose workload you mean. "
            "Name the measured workload "
            "in the claim and supply a result from it.",
            doc.text,
            ("owner",),
        )
    windows = _observations(doc.text, needed)
    evidence = []
    seen: dict[str, list[str]] = {}
    for window in windows:
        tokens = _tokens(window)
        for t in tokens:
            seen.setdefault(t.kind, []).append(t.phrase)
        found = [_found(c, window, tokens) for c in needed]
        if all(found):
            evidence.append((window, found, tokens))
    if len(evidence) == 1:
        window, hits, tokens = evidence[0]
        # Multiple targets and numbers in one undivided result are ambiguous.
        mixed = any(
            t.kind in {c.kind for c in needed}
            and not any(_found(c, window, [t]) for c in needed if t.kind == c.kind)
            and not (
                t.kind == "system"
                and t.phrase.lower() == "linux"
                and any(
                    p.lower().startswith(("ubuntu", "alpine", "debian", "fedora"))
                    for p in seen["system"]
                )
            )
            for t in tokens
        )
        if not mixed:
            phrases = ", ".join(dict.fromkeys(p for p in hits if p))
            return Binding("confirmed", f"Setting confirmed. The result names {phrases}.", window)
    missing = [c for c in needed if not any(_found(c, w, _tokens(w)) for w in windows)]
    conflicts = [
        c for c in missing if c.kind in seen and not _found(c, doc.text, _tokens(doc.text))
    ]
    if conflicts:
        wanted = ", ".join(c.phrase for c in conflicts)
        actual = ", ".join(dict.fromkeys(p for c in conflicts for p in seen[c.kind]))
        return Binding(
            "mismatch",
            f"Setting mismatch. Requested {wanted}. The measurement names {actual}.",
            doc.text,
            tuple(c.kind for c in conflicts),
        )
    target = ", ".join(c.phrase for c in (missing or needed))
    return Binding(
        "unverified",
        f"Setting unverified. No single result establishes {target}.",
        doc.text,
        tuple(c.kind for c in (missing or needed)),
    )


def uncertain(text: str) -> bool:
    return bool(_UNCERTAIN.search(text))
