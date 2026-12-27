"""Narrow incident-report checks. An incident is not a benchmark replication.

Keep the operator, month, revision and measured population together. A named
restatement can point to an existing report but cannot supply its missing facts.
"""

import re
from dataclasses import dataclass

from . import availability
from .schema import Case, Passage

Disposition = tuple[str, str]
_OTHER = "irrelevant", "This report concerns a different incident, population or revision."
_OPEN = "unclear", "The excerpt does not establish this incident and impact together."
_DATE = (
    r"(?:january|february|march|april|may|june|july|august|september|october|november|december)"
    r" \d{4}"
)
_N = r"(?:\d{1,3}(?:,\d{3})+|\d+)"
_UNIT = r"(?:(?:new |active )?(?:user )?accounts?|(?:cloud )?customers?|users?|projects?|sites?)"
_COUNT = rf"(?P<count>{_N}) (?:affected )?(?P<unit>{_UNIT})"
_APPROX = r"(?:roughly|approximately|about) "
_SERIES = (
    rf"(?P<who>[\w-]+)'s (?P<stage>initial|final|corrected) (?:count|estimate) "
    rf"for (?:its |the )?(?P<date>{_DATE}) (?:incident|outage) was "
    rf"|(?P<operator>[\w-]+) (?P<when>initially|finally) estimated (?:that )?"
    rf"|(?:the )?(?P<month>{_DATE}) (?P<owner>[\w-]+) (?P<kind>[\w-]+ )?"
    r"(?:incident|outage) affected "
)
_COUNTS = re.compile(
    rf"(?:{_SERIES})(?P<approx>{_APPROX})?{_COUNT}"
    rf"(?: experienced (?:the )?(?P<period>{_DATE}) (?:incident|outage))?"
)
_COMMAND = re.compile(
    rf"an? (?:incorrect|mistaken|erroneous) command in (?P<date>{_DATE}) removed more "
    r"(?P<service>[\w-]+) servers than (?:planned|intended) in (?P<region>[\w-]+)"
)
_NETWORK = re.compile(
    rf"in (?P<date>{_DATE}), (?P<pct>\d+)% of (?P<who>[\w-]+)'s network returned errors "
    r"after a customer configuration change"
)
_DISRUPTION = re.compile(
    r"(?P<cause>[\w-]+ incidents|configuration changes|operational changes) disrupted "
    r"(?:service (?:on |in )?)?(?P<scope>[\w-]+(?: [\w-]+){0,3})"
)
_DOUBT = re.compile(
    r"\b(?:not|never|neither|without|denied|unconfirmed|hypothetical|if|simulation|drill|"
    r"rumou?rs?|possibly|probably|could|would|might|likely|may(?! \d{4})|predicted|"
    r"projected|forecast|expected|test scenario|mistakenly reported|retracted|up to|"
    r"at least|at most|over|under|more than|less than|fewer than|nearly)\b"
    r"|n't\b|\bno (?!loss of user data\b)|[?]|\b(?:disputed|alleged|speculat\w*|potentially|"
    r"simulated|hypothesized|suspected|unverified|unrelated|incorrectly|falsely)\b"
)
_FIRST = r"\b(?:initial(?:ly)?|preliminary|early|first (?:estimate|update))\b"
_FINAL = r"\b(?:final(?:ly)?|corrected|retrospective|revised|updated count)\b"
_CREDIT = (
    r"(?:according to |as reported by |citing )([\w-]+)\b"
    r"|\b([\w-]+)(?:'s (?:postmortem|report|retrospective|review)|"
    r" (?:attributed|said|reported|announced|confirmed))\b"
)


def _norm(s: str) -> str:
    return " ".join(s.casefold().replace("\u2019", "'").split()).rstrip(".")


def _has(text: str, term: str) -> bool:
    return bool(re.search(rf"(?<![\w-]){re.escape(term)}(?![\w-])", text))


def _revision(text: str) -> tuple[bool, bool]:
    return bool(re.search(_FIRST, text)), bool(re.search(_FINAL, text))


def _count(claim: re.Match[str], text: str, owner: str) -> Disposition | None:
    wanted = _revision(claim[0])
    stated = _revision(text)
    if all(stated):
        return _OPEN
    if any(wanted) and wanted != stated:
        return _OTHER if any(stated) else _OPEN
    if not any(wanted) and stated[0]:
        return _OPEN
    if claim["kind"] and not re.search(re.escape(claim["kind"]) + r"(?:incident|outage)\b", text):
        return _OTHER
    # Allow the operator's own name immediately before a population.
    text = text.replace(f" {owner} cloud customers", " cloud customers")
    values = [
        m
        for m in re.finditer(rf"(?<![\w.,-]){_COUNT}\b", text)
        if m["unit"].rstrip("s") == claim["unit"].rstrip("s")
    ]
    if len(values) != 1:
        return _OPEN if values else _OTHER
    m = values[0]
    prefix, suffix = text[: m.start()], text[m.end() :]
    role = re.search(
        rf"\b(?:affected|impacted|impact of [^.;]+ at|(?:count|estimate) was) (?:{_APPROX})?$",
        prefix,
    ) or ("affected " in m[0] and re.search(rf"\b(?:counted|was) (?:{_APPROX})?$", prefix))
    if not (role or re.match(r" (?:experienced|were affected by) (?:an? |the )?outage", suffix)):
        return _OPEN
    if not claim["approx"] and re.search(rf"{_APPROX}$", prefix):
        return _OPEN
    if m["count"].replace(",", "") != claim["count"].replace(",", ""):
        if wanted[1] and "affected" in m[0] and not claim["approx"] and "we counted" in prefix:
            return "opposes", "The operator gives a different final count for this population."
        return _OTHER
    return None


def _scope(claim: re.Match[str], text: str, owner: str) -> Disposition | None:
    if _DOUBT.search(text):
        return _OPEN
    dates = set(re.findall(rf"\b{_DATE}\b", text))
    if len(dates) != 1:
        return _OPEN
    if claim.re == _DISRUPTION:
        target = claim["scope"]
        if not _has(text, target) and not (
            target.endswith(("networks", "platforms", "services"))
            and _has(text, target.removesuffix("s"))
        ):
            return _OPEN
        cause = claim["cause"].removesuffix("s")
        observed = (
            r"automated scaling triggered|command (?:error|input)|operational change"
            if cause == "operational change"
            else re.escape(cause) + (r"|settings change" if cause == "configuration change" else "")
        )
        disrupted = r"disrupt(?:ed|ing)|degraded|failed|suffered delays|returned errors|outage"
        if re.search(rf"\b(?:{observed})\b.{{0,140}}\b(?:{disrupted})\b", text):
            return None
        return _OPEN
    if not dates.intersection(claim.groupdict().values()):
        return _OTHER
    if claim.re == _COUNTS:
        if not re.search(r"\b(?:outage|incident)\b", text):
            return _OPEN
        return _count(claim, text, owner)
    if claim.re == _NETWORK:
        change = re.search(r"customer(?:'s)? (?:valid )?(?:configuration|settings) change", text)
        if not change or re.search(r"\b(?:before|prior to|unaffected)\b", text):
            return _OPEN
        if re.findall(r"(?<![\d.])(\d+)%", text) != [claim["pct"]]:
            return _OTHER
        pct = re.escape(claim["pct"]) + "%"
        if re.search(
            rf"errors across {pct} of (?:the )?{re.escape(owner)} network\b"
            rf"|{pct} of (?:its|our|{re.escape(owner)}'s) network returned errors\b",
            text[change.end() :],
        ):
            return None
        return _OPEN
    if not _has(text, claim["region"]) or not _has(text, claim["service"]):
        return _OTHER
    if not re.search(rf"\bin {re.escape(claim['region'])}(?:\.|,|$)", text):
        return _OPEN
    if re.search(
        r"\b(?:(?:incorrect|mistaken|erroneous) command(?: input)?|command error)"
        rf"(?: in {_DATE})? (?:removed|took) (?:too many {re.escape(claim['service'])} servers\b"
        rf"|more {re.escape(claim['service'])} servers than (?:planned|intended)\b)",
        text,
    ):
        return None
    return _OPEN


@dataclass(frozen=True)
class _Candidate:
    doc: Passage
    text: str
    credit: str
    page: str


def recognizes(case: Case) -> bool:
    if availability.target(case):
        return True
    raw = _norm(case.claim)
    patterns = (_COUNTS, _NETWORK, _COMMAND) if case.scope == "exact" else (_DISRUPTION,)
    return any(pat.fullmatch(raw) for pat in patterns)


def classify(case: Case) -> dict[str, Disposition] | None:
    """Return all dispositions for a recognized claim shape, otherwise defer."""
    from .evidence import page_identity

    if target := availability.target(case):
        return availability.classify(case, target)

    raw = _norm(case.claim)
    patterns = (_COUNTS, _NETWORK, _COMMAND) if case.scope == "exact" else (_DISRUPTION,)
    claim = next((m for pattern in patterns if (m := pattern.fullmatch(raw))), None)
    if not claim or _DOUBT.search(raw):
        return None
    if claim.re == _COUNTS and bool(claim["when"]) != bool(claim["period"]):
        return None
    fields = claim.groupdict()
    owner = fields.get("who") or fields.get("owner") or fields.get("operator") or ""
    result: dict[str, Disposition] = {}
    candidates: list[_Candidate] = []
    for doc in sorted(case.passages, key=lambda p: p.id):
        text = _norm(doc.text)
        publisher = _norm(doc.publisher)
        credits = {a or b for a, b in re.findall(_CREDIT, text)} - {"we", "it", publisher}
        page = page_identity(doc.url)
        issue = _scope(claim, text, owner)
        if (
            not page
            or len(credits) > 1
            or owner
            and any(
                name != owner
                for name in re.findall(
                    rf"\b([\w-]+)'s (?:{_DATE} )?(?:[\w-]+ )?(?:network|outage|incident)\b", text
                )
            )
        ):
            result[doc.id] = _OPEN
        elif owner and next(iter(credits), publisher) != owner:
            result[doc.id] = _OTHER
        elif issue:
            if issue[0] == "opposes" and (credits or doc.links):
                issue = _OPEN
            result[doc.id] = issue
        else:
            candidates.append(_Candidate(doc, text, next(iter(credits), ""), page))

    roots: dict[tuple[str, str], str] = {}
    for c in candidates:
        if c.credit:
            continue
        doc, text = c.doc, c.text
        publisher = _norm(doc.publisher)
        direct = re.search(
            rf"\b(?:we (?:observed|counted|estimate[d]?|recorded)|"
            rf"our (?:(?:{_DATE}|initial|final|corrected|[\w-]+) ){{0,3}}"
            r"(?:incident|update|outage|review|estimate|report|data centers|network))\b",
            text,
        )
        credited = any(ref.credit == publisher and ref.doc.links == [doc.id] for ref in candidates)
        removal = re.search(r"\b(?:command (?:error|input)|incorrect command)\b", text)
        if not direct and not (credited and removal and not doc.links):
            result[doc.id] = _OPEN
            continue
        date = re.findall(_DATE, text)[0]
        keys = (("page", c.page), ("text", text), (publisher, date))
        origin = next((roots[key] for key in keys if key in roots), doc.id)
        for key in keys:
            roots[key] = origin
        reason = (
            "The operator documents the incident and its impact."
            if origin == doc.id
            else f"Shares an incident report with {origin}."
        )
        result[doc.id] = origin, reason
    for c in candidates:
        if c.credit:
            date = re.findall(_DATE, c.text)[0]
            source = roots.get((c.credit, date))
            if source and (not c.doc.links or c.doc.links == [source]):
                result[c.doc.id] = source, f"The operator's report is attributed to {source}."
            else:
                result[c.doc.id] = _OPEN
    return result
