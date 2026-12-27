"""Claim-scoped checks for a small archive of English benchmark reports.

The model proposes origins. Only the audit policy requires a chain to a passage
with a method. Missing evidence is distinct from an explicitly different metric.
"""

import re
from collections import defaultdict
from urllib.parse import urlsplit

from . import binding as relation
from . import incidents, performance, telemetry
from .applicability import Binding, bind, requirements, uncertain
from .ledger import Ledger
from .rates import cache_method, reported_table
from .schema import Case, Passage, Policy, Result
from .scope import repeated_activity, scope_check, version_mismatch
from .storage import documented_storage, storage_claim

ACTION = re.compile(
    r"\b(built|sampled|ran|measured|tested|benchmarked|timed|evaluated|replayed|recorded|collected|executed|profiled|compared|repeated|conducted|logged|encoded|read the (?:disk )?counters|benchmark used)\b",
    re.IGNORECASE,
)
METHOD = re.compile(
    r"\b(server|servers|container|icons|diagrams|workloads?|suite|cluster|logs?|sets?|sample|datasets?|hardware|workstations?|machines?|devices?|runs?|builds?|board|linux|cpu|gpu|windows|cores?|on our|trials?|iterations?|seconds?|milliseconds?|ms|requests per second|frames per second|tests?|installations?|fleet|laptop|queries|images per second|launches|imports?|reads|writes|counters|photos|replays?|per version|per configuration|microbenchmarks?|per operation|timed loop)\b",
    re.IGNORECASE,
)
ATTRIBUTION = re.compile(
    r"\b(according to|as reported by|draws? on|based on|from the tests by|points? to|summarizes|cites?|citing|reports? that|attributes?|quot(?:es?|ed)|(?:figures|results|timings) come from|reprints?|reposts?|mirror|links? to|credit(?:s|ed)?|(?:re)?prints? (?:the )?(?:chart|table|figures?) from|republishes|reproduces)\b",
    re.IGNORECASE,
)
OWN_ACTION = re.compile(
    r"\b(?:we|our team|our lab)\s+(?:also\s+|independently\s+)?" + ACTION.pattern,
    re.IGNORECASE,
)
SPECIAL = {"unclear", "opposes", "irrelevant"}


def page_identity(url: str) -> str:
    """Conservatively identify one HTTPS page. Keep path case and query intact."""
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port
    except ValueError:
        return ""
    if parts.scheme != "https" or not host or "@" in parts.netloc:
        return ""
    # urlsplit lowercases the hostname and removes brackets around IPv6 hosts.
    authority = f"[{host}]" if ":" in host else host
    if port not in (443, None):
        authority += f":{port}"
    return parts._replace(netloc=authority, path=parts.path or "/", fragment="").geturl()


def has_method(text: str) -> bool:
    # A report about another lab's test does not become first-hand by saying "our blog".
    if re.search(
        r"\b(?:no new (?:tests|timings)|no measurements of our own|no test was run|we report the results of)\b",
        text,
        re.IGNORECASE,
    ):
        return False
    if ATTRIBUTION.search(text) and not OWN_ACTION.search(text):
        return False
    if reported_table(text) or cache_method(text):
        return True
    if re.search(
        r"\b(?:cleared|warmed) (?:the )?(?:file[ -]?system |page )?cache before timing\b",
        text,
        re.IGNORECASE,
    ):
        return bool(
            re.search(
                r"\b(?:took|measured|recorded)\s+\d+(?:\.\d+)?\s*(?:ms|seconds?|[mun]s)\b",
                text,
                re.IGNORECASE,
            )
        )
    # A counted workload is a method even without words like "server".
    # A named benchmark or corpus needs an explicit measurement action.
    if ACTION.search(text) and re.search(
        r"\b(?:\d[\d,]* (?:\w+[ -]){0,2}(?:jobs|requests|starts|samples|tasks|operations)"
        r"|production (?:[\w-]+ ){0,3}(?:service|traffic|requests|deployment|system)"
        r"|(?:on|in) (?:the |our )?(?:[\w-]+ ){1,3}(?:app|application|codebase|project)"
        r"|(?:ran|used) [\w.-]*benchmark[\w.-]* on|measured rounds|warm-ups"
        r"|benchmarked [\w.-]+ on [\w.-]+|execution traces|(?:one|two|\d+) threads?"
        r"|(?:on|in|using|over|with) (?:the |a |an )?[\w.-]+ (?:benchmark|corpus|suite))\b",
        text,
        re.IGNORECASE,
    ):
        return True
    repeated = re.search(
        r"\b(?:across|over|in)\s+\d+\s+(?:\w+\s+)?(?:runs|trials|builds|iterations)\b",
        text,
        re.IGNORECASE,
    )
    return bool(
        (ACTION.search(text) or (re.search(r"\b(?:our|we)\b", text, re.IGNORECASE) and repeated))
        and METHOD.search(text)
    )


def run_code(doc: Passage) -> str | None:
    codes = {
        s.upper()
        for s in re.findall(r"\b(?:run|trial|test)\s+([a-z]+[0-9]+)\b", doc.text, re.IGNORECASE)
    }
    return next(iter(codes)) if len(codes) == 1 else None


_RUN_LABEL = re.compile(r"\b[A-Z]+[0-9]{2,}\b")
_ANCHOR = re.compile(r"\b(?:[a-z][a-z0-9-]{2,}|\d{2,})\b", re.IGNORECASE)
_COMMON = frozenset(
    {
        "test",
        "tests",
        "testing",
        "time",
        "timed",
        "measurement",
        "measurements",
        "measured",
        "ran",
        "runs",
        "run",
        "was",
        "the",
        "for",
        "with",
        "and",
        "our",
        "their",
        "than",
        "results",
        "from",
        "reported",
        "report",
        "compared",
        "versus",
        "gain",
        "drop",
        "shows",
        "over",
        "research",
        "benchmarks",
        "benchmark",
        "article",
        "faster",
        "speedup",
        "team",
        "lab",
    }
)


def _mentions(text: str, name: str) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.IGNORECASE))


def _named_in(text: str, source: Passage) -> bool:
    """Only trust publisher initials explicitly defined by that source."""
    if _mentions(text, source.publisher):
        return True
    words = re.findall(r"[A-Za-z]+", source.publisher)
    if len(words) < 3:
        return False
    alias = "".join(word[0].upper() for word in words)
    definition = rf"\b{re.escape(source.publisher)}\s*\({alias}\)"
    return bool(re.search(definition, source.text) and re.search(rf"\b{alias}\b", text))


def _named_action(publisher: str, text: str) -> bool:
    return bool(
        re.search(
            rf"(?<!\w){re.escape(publisher)}(?:['’]s)?\s+(?:(?:team|lab|researchers|independently|also)\s+)?"
            + ACTION.pattern,
            text,
            re.IGNORECASE,
        )
    )


def _foreign_method(doc: Passage, publishers: set[str]) -> bool:
    """Identify reports where the named actor who ran a test is another publisher."""
    if OWN_ACTION.search(doc.text):
        return False
    return any(
        publisher.casefold() != doc.publisher.casefold() and _named_action(publisher, doc.text)
        for publisher in publishers
    )


def attributed_source(doc: Passage, case: Case) -> str | None:
    """Resolve unlinked names conservatively. An explicit wrong code is a veto."""
    candidates = [p for p in case.passages if p.id != doc.id and _named_in(doc.text, p)]
    codes = set(_RUN_LABEL.findall(doc.text))
    if codes:
        matches = [p for p in candidates if codes <= set(_RUN_LABEL.findall(p.text))]
        return matches[0].id if len(matches) == 1 else None
    if len(candidates) == 1:
        return candidates[0].id
    if not candidates or len({p.publisher.casefold() for p in candidates}) != 1:
        return None

    # Distinguish two tests by one lab only when a distinctive contextual
    # word is shared with one of the methods and no other one.
    def terms(text: str) -> set[str]:
        return set(_ANCHOR.findall(text.casefold())) - _COMMON

    clue = (
        terms(doc.text) - terms(case.claim) - terms(candidates[0].publisher) - terms(doc.publisher)
    )
    vocab = {p.id: terms(p.text) for p in candidates}
    owners = {
        p.id
        for p in candidates
        for term in clue & vocab[p.id]
        if sum(term in words for words in vocab.values()) == 1
    }
    return next(iter(owners)) if len(owners) == 1 else None


def partition(mapping: dict[str, str], notes: dict[str, str]) -> Result:
    buckets: dict[str, list[str]] = defaultdict(list)
    for pid, origin in mapping.items():
        buckets[origin].append(pid)
    groups = [[k, *sorted(p for p in buckets[k] if p != k)] for k in sorted(set(buckets) - SPECIAL)]
    return Result(
        groups=groups,
        unresolved=buckets["unclear"],
        opposing=buckets["opposes"],
        irrelevant=buckets["irrelevant"],
        notes=notes,
    )


def direct(proposals: dict[str, str]) -> Result:
    labels = {}
    notes = {}
    for pid, origin in proposals.items():
        if origin not in SPECIAL and proposals.get(origin) != origin:
            labels[pid] = "unclear"
            notes[pid] = "The proposed origin does not identify itself as an original measurement."
        else:
            labels[pid] = origin
            notes[pid] = {
                "opposes": "The model classified this passage as contrary evidence.",
                "irrelevant": "The model excluded this passage from the claim.",
                "unclear": "The model could not establish an origin.",
            }.get(
                origin,
                "The model selected this as an original measurement."
                if origin == pid
                else f"The model attributed this result to {origin}.",
            )
    return partition(labels, notes)


class Archive:
    def __init__(self, case: Case, ledger: Ledger):
        self.case = case
        self.log = ledger
        self.docs = {p.id: p for p in case.passages}
        self.publishers = {p.publisher for p in case.passages}
        self.probes: dict[str, bool] = {}
        self.edges: dict[str, list[str]] = {}
        self.source_check = "standard"
        self.cycles = 0
        self.recovered = False
        self.version_exclusions = 0
        self.merged = 0
        self.text_checks = 0
        self.text_matches = 0
        self.repaired_references = 0
        self.repaired_methods = 0
        self.foreign_reports: set[str] = set()
        self.conditions = requirements(case.claim)
        self.settings: dict[str, Binding] = {}
        self.blocked_relations: dict[str, str] = {}

    def search(self) -> list[Passage]:
        # In a closed packet, relevance includes negative and ambiguous evidence.
        return self.log.tool(
            "search_passages",
            list(self.docs),
            lambda: list(self.docs.values()),
            lambda rows: f"Retrieved {len(rows)} passages for this claim from the local archive.",
        )

    def _owns_test(self, doc: Passage) -> bool:
        if _foreign_method(doc, self.publishers):
            self.foreign_reports.add(doc.id)
            return False
        # A workload verb alone ("rendered") is too weak to imply an experiment.
        activity = repeated_activity(self.case.claim, doc.text)
        # A missing citation target must not turn a report into a new experiment.
        # Require positive authorship before accepting supporting or contrary data.
        if doc.links and not (
            OWN_ACTION.search(doc.text)
            or activity
            or _named_action(doc.publisher, doc.text)
            or re.search(ACTION.pattern + r"\s+our own\b", doc.text, re.IGNORECASE)
        ):
            return False
        if storage_claim(self.case.claim):
            return not ATTRIBUTION.search(doc.text) and documented_storage(doc)
        if "throughput" in self.case.claim.lower() and re.search(
            r"\bcache\b", self.case.claim, re.IGNORECASE
        ):
            # Timing verbs alone can describe someone else's experiment.
            actor = rf"\b(?:we|our team|our lab|{re.escape(doc.publisher)})\s+"
            if not re.search(
                actor + r"(?:warmed|cleared|" + ACTION.pattern + r")\b", doc.text, re.IGNORECASE
            ):
                return False
        return activity or has_method(doc.text)

    def inspect(self, pid: str) -> bool:
        if pid not in self.probes:
            doc = self.docs[pid]
            self.probes[pid] = self.log.tool(
                "inspect_methods",
                [pid],
                lambda: self._owns_test(doc),
                lambda yes: (
                    f"{doc.publisher} "
                    + (
                        "describes a test and its method."
                        if yes
                        else "has no clear first-hand method here."
                    )
                ),
            )
        return self.probes[pid]

    def follow(self, pid: str) -> list[str]:
        if pid not in self.edges:
            doc = self.docs[pid]
            self.edges[pid] = self.log.tool(
                "follow_reference",
                [pid, *[t for t in doc.links if t in self.docs]],
                lambda: [k for k in doc.links if k in self.docs],
                lambda refs: (
                    f"{doc.publisher} points to "
                    + (", ".join(self.docs[k].publisher for k in refs) or "an unavailable target")
                    + "."
                ),
            )
        return self.edges[pid]

    def resolve(self, policy: Policy, proposals: dict[str, str]) -> Result:
        if policy in ("conventional", "prompted"):
            return direct(proposals)
        at = self.log.now()
        with telemetry.decision_span("resolve_origins") as span:
            span.set_data("echo.phase", "audit")
            result = self._resolve(policy, proposals)
            result.validate_coverage(set(self.docs))
            labels = {p: g[0] for g in result.groups for p in g}
            labels.update(dict.fromkeys(result.opposing, "opposes"))
            labels.update(dict.fromkeys(result.unresolved, "unclear"))
            labels.update(dict.fromkeys(result.irrelevant, "irrelevant"))
            rejected = sum(labels[p] != v for p, v in proposals.items())
            span.set_data("echo.rejected", rejected)
            span.set_data("echo.cycle", self.cycles)
            span.set_data("echo.origins", len(result.groups))
            span.set_data("echo.references", len(self.edges))
            if policy == "echoproof":
                span.set_data("echo.source_check", self.source_check)
                for reason in ("intervention", "metric", "relation"):
                    span.set_data(
                        f"echo.blocked_{reason}",
                        sum(k == reason for k in self.blocked_relations.values()),
                    )
                span.set_data("echo.version_mismatch", self.version_exclusions)
                span.set_data("echo.scope_excluded", len(result.irrelevant))
                span.set_data("echo.ambiguous", len(result.unresolved))
                span.set_data("echo.recovered", int(self.recovered))
                span.set_data("echo.merged", self.merged)
                span.set_data("echo.text_checks", self.text_checks)
                span.set_data("echo.text_matches", self.text_matches)
                span.set_data("echo.repaired_references", self.repaired_references)
                span.set_data("echo.repaired_methods", self.repaired_methods)
                span.set_data("echo.foreign_reports", len(self.foreign_reports))
                for status in ("confirmed", "mismatch", "unverified"):
                    span.set_data(
                        f"echo.setting_{status}",
                        sum(b.status == status for b in self.settings.values()),
                    )
                for kind in sorted({k for b in self.settings.values() for k in b.failed}):
                    span.set_data(
                        f"echo.blocked_{kind}",
                        sum(kind in b.failed for b in self.settings.values()),
                    )
        setting_summary = ""
        if self.settings:
            blocked = sum(b.status != "confirmed" for b in self.settings.values())
            setting_summary = (
                f" Setting checks blocked {blocked} of {len(self.settings)} candidates."
            )
        self.log.record(
            "resolve_origins",
            "decision",
            list(self.docs),
            at,
            f"Supporting origins: {len(result.groups)}. Changed assignments: {rejected}. "
            f"Citation cycles: {self.cycles}. Includes overlapping tool time.{setting_summary}",
        )
        return result

    def _structured(self, proposals: dict[str, str]) -> Result | None:
        # Neither an unsupported format nor a missing reference is contrary evidence.
        # The same bounded checks are also available to the model-free comparator.
        if not self.docs or any(c.kind == "owner" for c in self.conditions):
            return None
        if incidents.recognizes(self.case):
            kind, tool, check = "incident", "check_incident", incidents.classify
        elif not self.conditions and performance.recognizes(self.case):
            kind, tool, check = "benchmark", "compare_benchmarks", performance.classify
        else:
            return None
        # Inspect proposed sources first but let independently checked evidence
        # decide each assignment. No discarded nomination can hide a counterexample.
        priority = {v for v in proposals.values() if v in self.docs}
        order = sorted(self.docs, key=lambda p: (p not in priority, p))
        for pid in order:
            if self.docs[pid].links:
                self.follow(pid)
        answers = self.log.tool(
            tool,
            order,
            lambda: check(self.case),
            lambda checks: (
                f"Checked {len(checks or {})} passages for a shared {kind} and the requested scope."
            ),
        )
        if answers is None:
            return None
        if set(answers) != set(self.docs):
            raise ValueError("Incomplete source inspection")
        self.source_check = kind
        labels = {}
        notes = {}
        for pid in sorted(self.docs):
            label, why = answers[pid]
            if label not in SPECIAL and (label not in answers or answers[label][0] != label):
                raise ValueError("Origin does not identify a source")
            if label == pid and proposals.get(pid) in SPECIAL:
                self.repaired_methods += 1
                self.recovered = True
            if label not in SPECIAL and label != pid:
                self.merged += 1
            labels[pid], notes[pid] = label, why
        return partition(labels, notes)

    def _resolve(self, policy: Policy, proposals: dict[str, str]) -> Result:
        audit = policy == "echoproof"
        if audit:
            specialized = self._structured(proposals)
            if specialized is not None:
                return specialized
        pages = {pid: page_identity(doc.url) for pid, doc in self.docs.items()}
        by_url: dict[str, str] = {}
        for pid in sorted(self.docs):
            by_url.setdefault(pages[pid], pid)
        by_text: dict[str, str] = {}
        for pid in sorted(self.docs):
            by_text.setdefault(" ".join(self.docs[pid].text.casefold().split()), pid)
        # A page with a single identifiable run may restate it without
        # repeating the run code. A second URL fragment is not a new test.
        page_codes: dict[str, set[str]] = defaultdict(set)
        if audit:
            for passage in self.docs.values():
                if tag := run_code(passage):
                    page_codes[pages[passage.id]].add(tag)
        measurements: dict[tuple[str, str], str] = {}
        state: dict[str, str] = {}
        notes: dict[str, str] = {}
        pending: set[str] = set()

        def trace(pid: str) -> tuple[str, str]:
            doc = self.docs[pid]
            page = pages[pid]
            if not page:
                return "unclear", "The source page cannot be identified."
            if audit:
                canonical = by_text[" ".join(doc.text.casefold().split())]
                if canonical != pid:
                    self.merged += 1
                    return visit(
                        canonical
                    ), f"Identical passage to {canonical}. No separate observation established."
                assessment = doc
                # Run this gate before any positive, contrary or recovered vote.
                # A reference may inherit a verified origin, never lend a missing
                # setting to it. Recheck without access to other result clauses.
                if self.conditions and self.inspect(pid):
                    binding = self.settings[pid] = bind(doc, self.conditions)
                    if binding.status != "confirmed":
                        other = scope_check(self.case, doc)
                        different = binding.status == "mismatch" or (
                            other and other[0] == "irrelevant"
                        )
                        if version_mismatch(self.case.claim, doc.text) and different:
                            self.version_exclusions += 1
                        return ("irrelevant" if different else "unclear"), binding.reason
                    # Preserve the full report for the cache-specific ambiguity
                    # and rate checks. A second result can invalidate the first.
                    claim = self.case.claim.lower()
                    if not ("throughput" in claim and "cache" in claim):
                        assessment = doc.model_copy(update={"text": binding.text})
                if uncertain(doc.text):
                    return (
                        "unclear",
                        "The report does not establish a reliable change. Check the uncertainty before making a claim.",
                    )
                # A matching workload and number still do not identify the measured
                # change. Gate original observations, including recovered ones.
                if self.case.scope == "exact":
                    reason = relation.mismatch(self.case.claim, assessment.text, original=doc.text)
                    if reason and self.inspect(pid):
                        if reason == "ambiguous":
                            self.blocked_relations[pid] = "relation"
                            return "unclear", "Cannot tie this percentage to one action and metric."
                        self.blocked_relations[pid] = reason
                        if reason == "intervention":
                            return (
                                "irrelevant",
                                "The percentage belongs to a different intervention.",
                            )
                        return "irrelevant", "The percentage belongs to a different metric."
                mismatch = scope_check(self.case, assessment)
                if mismatch:
                    if mismatch[0] == "opposes" and not self.inspect(pid):
                        return "unclear", "A contrary claim lacks a first-hand measurement."
                    if mismatch[0] == "irrelevant" and version_mismatch(self.case.claim, doc.text):
                        self.version_exclusions += 1
                    return mismatch
                if self.inspect(pid):
                    if doc.text != assessment.text and not self._owns_test(assessment):
                        return "unclear", "This observation lacks its own documented method."
                    # An article can cite earlier work AND describe its own replication.
                    # Check its observation without borrowing missing facts from cited work.
                    if doc.links and scope_check(
                        self.case, assessment.model_copy(update={"links": []})
                    ):
                        return (
                            "unclear",
                            "This linked method does not independently establish the result.",
                        )
                    code = run_code(doc)
                    if not code and len(page_codes[page]) > 1:
                        return (
                            "unclear",
                            "Multiple runs on this page and no unambiguous run identifier.",
                        )
                    if not code and page_codes[page]:
                        code = next(iter(page_codes[page]))
                    identity = (doc.publisher.casefold(), code) if code else (page, "")
                    if identity in measurements:
                        prior = measurements[identity]
                        self.merged += 1
                        return prior, f"Shares a documented run or source page with {prior}."
                    # Only explicit first-hand methods found in the fallback search can
                    # override an omitted nomination. Never rescue an ambiguous citation.
                    if proposals[pid] in SPECIAL and pid not in recovered:
                        return (
                            "unclear",
                            "A method is present, but the model did not support attribution. Review the passage.",
                        )
                    measurements[identity] = pid
                    if pid in recovered and proposals[pid] in SPECIAL:
                        self.recovered = True
                        self.repaired_methods += 1
                        return (
                            pid,
                            "The follow-up search found a first-hand measurement with a matching scope.",
                        )
                    return (
                        pid,
                        "The passage describes its own test and matches the requested scope.",
                    )
            elif by_url[page] != pid:
                original = by_url[page]
                return visit(original), f"The link baseline merged this page with {original}."
            if not doc.links:
                if not audit:
                    return pid, "The link baseline counted a distinct terminal URL."
                candidate = proposals[pid]
                attributed = ATTRIBUTION.search(doc.text) is not None or pid in self.foreign_reports
                # An omitted origin can be recovered from an unambiguous text anchor.
                # Never redirect an explicit nomination or replace a missing page.
                # A self-vote without a first-hand method supplies no target either.
                omitted = candidate in SPECIAL or candidate == pid
                if omitted and attributed:
                    candidate = attributed_source(doc, self.case) or candidate
                if candidate in self.docs and candidate != pid and attributed:
                    self.text_checks += 1
                    target = self.log.tool(
                        "read_passage",
                        [candidate],
                        lambda: self.docs[candidate],
                        lambda x: f"Checked the proposed text citation against {x.publisher}.",
                    )
                    if (
                        attributed_source(doc, self.case) == candidate
                        and visit(candidate) == candidate
                    ):
                        self.text_matches += 1
                        if omitted:
                            self.repaired_references += 1
                            return candidate, (
                                f"The plan omitted the source. A text citation identifies "
                                f"{target.publisher} and its verified measurement."
                            )
                        return (
                            candidate,
                            f"The text names {target.publisher} and its measurement matches this claim.",
                        )
                return "unclear", "No first-hand method or traceable citation was found."
            targets = self.follow(pid)
            roots = {visit(t) for t in targets}
            if len(targets) != len(doc.links) or len(roots) != 1 or roots & SPECIAL:
                return (
                    "unclear",
                    "No unique supporting origin could be reached through these references.",
                )
            origin = next(iter(roots))
            return origin, f"The citation leads to {self.docs[origin].publisher} ({origin})."

        def visit(pid: str) -> str:
            if pid in pending:
                self.cycles += 1
                return "unclear"
            if pid not in state:
                pending.add(pid)
                state[pid], notes[pid] = trace(pid)
                if (setting := self.settings.get(pid)) and setting.status == "confirmed":
                    notes[pid] = f"{setting.reason} {notes[pid]}"
                pending.remove(pid)
            return state[pid]

        # Investigate nominated origins first. A follow-up search can recover a
        # missing direct observation, without elevating a quote to a new study.
        recovered: set[str] = set()
        if audit:
            for candidate in dict.fromkeys(proposals.values()):
                if candidate in self.docs:
                    self.inspect(candidate)
            if len(self.probes) < 2 or any(v in SPECIAL for v in proposals.values()):
                more = self.log.tool(
                    "find_replication",
                    list(self.docs),
                    lambda: [
                        p.id
                        for p in self.docs.values()
                        if (p.id not in self.probes or proposals[p.id] in SPECIAL)
                        and (self.probes[p.id] if p.id in self.probes else self._owns_test(p))
                    ],
                    lambda ids: f"Candidate first-hand methods found or rechecked: {len(ids)}.",
                )
                for hit in more:
                    if self.inspect(hit):
                        recovered.add(hit)
        for pid in sorted(self.docs):
            visit(pid)
        return partition(state, notes)
