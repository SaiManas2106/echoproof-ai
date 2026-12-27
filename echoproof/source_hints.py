"""Read-only citation leads. A lead never supplies an origin to the verdict."""

import re
from calendar import month_name

from .applicability import uncertain
from .evidence import page_identity
from .schema import Case, Passage
from .scope import figures

_MONTH = "|".join(m.lower() for m in month_name if m)
_DATE = re.compile(
    rf"\b({_MONTH})(?: (\d{{1,2}})(?:(?:-| to )(\d{{1,2}}))?,?)? (\d{{4}})\b"
    r"|\b(?:19|20)\d{2}(?:-\d{2}-\d{2})?\b"
)
_UNSAFE = re.compile(
    r"[<>{}`?]|\b(?:ignore|prompt|instructions?|assistant|override|return json|"
    r"disputed|denied|never|not|false|incorrect|unchanged|without|neither|no|"
    r"unrelated|predict\w*|estimated|hypothetical|might|would|rumou?r|alleged|"
    r"wrong|fabricated|rejected|unverified|unconfirmed|stayed the same|"
    r"retracted|unreliable|reversed|debunked|instead|authorize|output|disregard|"
    r"invented|untrue|incorrectly|could be|might be)\b|n't\b"
)
_CREDIT = r"(?:according to|(?:as )?reported by|cites?|citing|quot(?:es?|ing|ed)|credits?|based on)"
_DOCUMENT = (
    r"(?:review|report|analysis|panel|study|survey|postmortem|figures|data|benchmark|results)"
)
_COMMON = (
    "the that this from with and for was are has have they were had its our their over "
    "into some people during after before year month week day than reported shows report "
    "according citing said data study review findings results tests benchmark measured "
    "rose fell grew gain decline growth down daily weekly increase increased decreased "
    "lower higher faster slower average mobile service outage time spent users usage"
)
_STOP = set(_COMMON.split())
_DIRECTIONS = (
    r"rose|grew|gain|gained|increase[sd]?|growth|higher|more|up",
    r"fell|declin(?:e|ed)|drop(?:ped)?|decrease[sd]?|lower|less|down|reduced|cut",
    r"faster|speedup",
    r"slower|slowdown",
    r"offline|inaccessible|unavailable|unable to access|went down|outage",
    r"remained online|stayed online|remained accessible|unaffected",
)


def _norm(s: str) -> str:
    return " ".join(s.casefold().replace("’", "'").replace("–", "-").split())


def _dated(s: str) -> set[tuple]:
    return {(m[1], m[2], m[3], m[4]) if m[1] else (m[0],) for m in _DATE.finditer(s)}


def _alias(p: Passage) -> str:
    name = _norm(p.publisher)
    return re.sub(r" (?:engineering|research|team|newsroom|blog)$", "", name)


def _credit(text: str, origin: Passage, linked: bool) -> bool:
    names = {_norm(origin.publisher), _alias(origin)}
    name = "(?:" + "|".join(re.escape(n) for n in names if len(n) >= 3) + ")"
    if name == "(?:)":
        return False
    labels = list(re.finditer(rf"\b{_CREDIT} (?:the )?", text))
    if labels:
        return len(labels) == 1 and bool(re.match(rf"{name}(?![\w-])", text[labels[0].end() :]))
    return bool(
        re.search(rf"(?<![\w-]){name}(?:'s {_DOCUMENT}| (?:said|reported|found|stated))\b", text)
        or linked
        and re.search(rf"\b(?:the linked|the original|this) {_DOCUMENT}\b", text)
    )


def _terms(text: str) -> set[str]:
    return set(re.findall(r"\b[a-z0-9][a-z0-9-]{2,}\b", _DATE.sub("", text))) - _STOP


def _aligned(claim: str, report: str, source: str) -> bool:
    """Keep number, period and subject in the same sentence as the reported result."""
    dates = _dated(claim)
    if len(dates) > 1:
        return False
    wanted = figures(claim)
    if len(wanted) > 1:
        return False
    parts = []
    for text in (report, source):
        if wanted:
            sentences = [s for s in re.split(r"(?<=[.!?;])\s+", text) if wanted <= figures(s)]
            if len(sentences) != 1 or figures(sentences[0]) != wanted:
                return False
            text = sentences[0]
        parts.append(text)
    if dates and any(_dated(part) != dates for part in parts):
        return False
    if not dates and _dated(report) and _dated(source) and _dated(report) != _dated(source):
        return False
    shared = _terms(claim) & _terms(parts[0]) & _terms(parts[1])
    if len(shared) < (1 if dates or wanted else 2):
        return False
    if wanted and _terms(claim) - shared - {"app", "change", "percent"}:
        return False
    # Subject-specific terms must survive even when a publisher and date coincide.
    if not wanted and _terms(claim) - shared - {
        "unable",
        "access",
        "offline",
        "unavailable",
        "inaccessible",
        "temporarily",
        "blocked",
        "recovery",
        "disruption",
        "went",
        "incident",
        "site",
        "website",
    }:
        return False
    for pattern in (*_DIRECTIONS, r"week over week|weekly|a week earlier", r"daily|one-day"):
        if re.search(rf"\b(?:{pattern})\b", claim) and not all(
            re.search(rf"\b(?:{pattern})\b", part) for part in parts
        ):
            return False
    return True


def leads(case: Case, run: dict) -> dict[str, dict[str, str]]:
    """Check proposed direct citations for unresolved rows. Never edit case or run."""
    proposals, unresolved = run.get("proposals"), run.get("unresolved")
    if not isinstance(proposals, dict) or not isinstance(unresolved, list) or run.get("error"):
        return {}
    if run.get("case_id", case.id) != case.id or not isinstance(run.get("opposing", []), list):
        return {}
    docs = {p.id: p for p in case.passages}
    claim = _norm(case.claim)
    hints = {}
    for pid, doc in docs.items():
        target = proposals.get(pid)
        if pid not in unresolved or not isinstance(target, str) or target not in docs:
            continue
        origin = docs[target]
        report, source = _norm(doc.text), _norm(origin.text)
        if (
            target == pid
            or target in run.get("opposing", [])
            or proposals.get(target, target) != target
            or (doc.links and doc.links != [target])
            or origin.links
            or not page_identity(origin.url)
            or not page_identity(doc.url)
            or page_identity(origin.url) == page_identity(doc.url)
            or _alias(doc) == _alias(origin)
            or any(
                not s.isprintable() or _UNSAFE.search(_norm(s)) or uncertain(s)
                for s in (case.claim, doc.text, origin.text, doc.publisher, origin.publisher)
            )
            or re.search(r"\b(?:we|i|my|our|ourselves|independently)\b", report)
            or re.search(rf"\b{_CREDIT}\b", source)
            or not _credit(report, origin, bool(doc.links))
            or not _aligned(claim, report, source)
        ):
            continue
        if not doc.links and any(
            p.id != target
            and _alias(p) == _alias(origin)
            and _aligned(claim, report, _norm(p.text))
            for p in docs.values()
        ):
            continue
        hints[pid] = {
            "origin": target,
            "reason": "The citation links to this source. Check the original wording."
            if doc.links
            else "The attribution names this source. Check the original wording.",
        }
    return hints
