"""Date-specific service access. Attribute reports before counting observations."""

import re
from datetime import datetime

from .schema import Case

_MONTH = "january|february|march|april|may|june|july|august|september|october|november|december"
_DAY = rf"(?:{_MONTH}) [0-3]?\d,? \d{{4}}"
_MISSED = r"(?:could not|couldn't|were unable to|were not able to)"
_VISIT = r"(?:access|reach|open|use|log in to|get into|connect to)"
_EVENT = r"(?:was (?:down|offline|inaccessible|unavailable)|went (?:down|offline)|experienced an outage|suffered an outage)"
_USERS = r"(?:some (?:users|people|customers)|users|customers|people)"
_PREFIX = rf"{_USERS} {_MISSED} {_VISIT}"
_UNSAFE = re.compile(
    r"\b(?:never|unconfirmed|suspected|simulated|rumou?r|drill|hypothetical|if|without|inaccurate|instead|retracted|denied|deny|false|unsupported|hoax|planned|maintenance|test|no|none|only|possibly|allegedly|might|would|expected|ignore|prompt|answer|claim|wrong|disputed|incorrect|fictional|actually|untrue|neither|suggested|prediction|mistaken|except|unless|but|could have|another|other)\b|n't\b|\bnot\b"
)
_UNKNOWN = ("unclear", "Check the date, service and attribution against the original report.")
_OTHER = ("irrelevant", "The dated report describes another day or service.")


def normal(t: str) -> str:
    return " ".join(t.replace("\u2019", "'").casefold().split()).rstrip(".")


def day(s: str) -> str:
    try:
        return datetime.strptime(s.replace(",", "").title(), "%B %d %Y").date().isoformat()
    except ValueError:
        return ""


def target(case: Case) -> tuple[str, str] | None:
    if case.scope != "direction":
        return None
    s = normal(case.claim)
    q = re.fullmatch(rf"(?:{_PREFIX} ([a-z][\w-]+)|([a-z][\w-]+) {_EVENT}) on ({_DAY})", s)
    if not q or not day(q[3]):
        return None
    return (q[1] or q[2], day(q[3]))


def classify(case: Case, subject: tuple[str, str]) -> dict[str, tuple[str, str]]:
    from .evidence import page_identity

    svc, when = subject
    service = rf"\b{re.escape(svc)}(?:\.com)?\b"
    event = rf"(?:{service} {_EVENT}|{_PREFIX} {service})"
    observed = rf"\b(?:we|our (?:team|staff|reporters|editors)) {_MISSED} {_VISIT} {service}"
    credited = rf"\b(?:(?:citing|according to|as reported by) {service}|{service} (?:said|confirmed|reported|acknowledged))"
    publisher = re.compile(rf"{service}(?: (?:engineering|status|support|team|newsroom))?")
    roots: dict[tuple[str, str], str] = {}
    result = {doc.id: _UNKNOWN for doc in case.passages}
    references = []
    for doc in sorted(case.passages, key=lambda p: p.id):
        name = normal(doc.publisher)
        text = normal(doc.text)
        page = page_identity(doc.url)
        dates = re.findall(_DAY, text)
        if not page or len(dates) != 1 or not day(dates[0]):
            continue
        if _UNSAFE.search(re.sub(rf"{_MISSED} {_VISIT} {service}", "", text)) or re.search(
            r"\b(?:19|20)\d{2}\b", text.replace(dates[0], "")
        ):
            continue
        if day(dates[0]) != when or not re.search(service, text):
            result[doc.id] = _OTHER
            continue
        direct = bool(publisher.fullmatch(name))
        first = bool(re.search(observed, text))
        credited_to_service = bool(re.search(credited, text))
        attribution = re.search(
            r"\b(?:citing|according to|reported by|said|confirmed|reported|acknowledged|says|per|via|sources?)\b",
            text,
        )
        if (
            credited_to_service
            and not first
            and not direct
            and len(doc.links) <= 1
            and (
                re.search(event, text)
                or re.search(rf"\b(?:the site|the service|it) {_EVENT}", text)
            )
        ):
            if len(re.findall(credited, text)) == 1 and not re.search(
                r"\b(?:according to|reported by|citing|said|confirmed|acknowledged)\b",
                re.sub(credited, "", text),
            ):
                references.append(doc)
            continue
        if doc.links or attribution or (not direct and not first):
            continue
        if not first and not re.search(event, text):
            continue
        # A first-person source can corroborate an operator, a credited recap cannot.
        owner = svc if direct else name
        keys = (("publisher", owner), ("url", page), ("text", text))
        same = {roots[k] for k in keys if k in roots}
        if len(same) > 1:
            continue
        origin = next(iter(same), doc.id)
        for key in keys:
            roots[key] = origin
        result[doc.id] = (
            origin,
            "Firsthand evidence of the dated access issue."
            if origin == doc.id
            else f"Shares the same report as {origin}.",
        )
    for doc in references:
        source = roots.get(("publisher", svc))
        if source and (not doc.links or doc.links == [source]):
            result[doc.id] = (source, f"Credits the service operator in {source}.")
    return result
