"""Narrow checks for small-object read times and exported storage footprints.

Keep the denominator and the workload with their measurements. Unsupported
wording stays open for review. Published results are not rerun here.
"""

import re
from decimal import Decimal

from .schema import Case, Passage

Disposition = tuple[str, str]
_NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_FILES = r"(?:(?:individual|separate) files?|file per blob)"
_BYTES = {"KB": 1000, "KiB": 1024, "bytes": 1}
_OBJECT_SIZE = re.compile(
    rf"\b(?:blobs? of )?({_NUMBER})(?: to ({_NUMBER}))? (KB|KiB|bytes) (?:blobs?|column)\b"
    rf"|\bblobs? of ({_NUMBER})(?: to ({_NUMBER}))? (KB|KiB|bytes)\b"
)
_RATIO = re.compile(rf"reading (?:the )?{_FILES} [^.]*?took ({_NUMBER}) times as long\b")
_RANGE = rf"({_NUMBER}) to ({_NUMBER}) (seconds|milliseconds)"
_DIR = re.compile(rf"\b({_NUMBER}) bytes for the directory\b")
_DB = re.compile(rf"\bdatabase (?:at|used|occupied) ({_NUMBER}) bytes\b")
_READ = re.compile(r"\b(?:reads?|reading)\b")
_UNBOUND = "unclear", "The quantities cannot be bound to this comparison."
_SMALL_READ = r"(?P<engine>[\w-]+) reads? (?:the )?small blobs "
_VERSUS_FILES = rf"(?P<direction>faster|slower) than (?:direct )?reads (?:of|from) {_FILES}"
_DIRECT_CLAIM = re.compile(
    _SMALL_READ
    + _VERSUS_FILES
    + r"(?: (?:in|with) (?:the |a )?(?:warm|cold)[ -]cache(?: (?:test|benchmark))?)?"
    + r"(?: on (?P<target>[\w-]+(?: [\w-]+){0,3}))?\.?"
)
_DIRECT_RESULT = re.compile(
    r"(?:in (?:the |this )?(?:sql |read )?(?:test|benchmark), )?"
    + _SMALL_READ
    + rf"(?:(?:about|roughly|approximately) )?(?P<percent>{_NUMBER})% "
    + _VERSUS_FILES
    + r"\.?",
    re.IGNORECASE,
)


def _value(n: str) -> Decimal:
    return Decimal(n.replace(",", ""))


def _workload(text: str, target: Decimal) -> bool:
    # Only an explicitly approximate claim permits the decimal/binary gap.
    # An interval qualifies if it brackets the target and stays within ±25%.
    matches = _OBJECT_SIZE.findall(text)
    if len(matches) != 1:
        return False
    a, b, unit, c, d, other = matches[0]
    lo, hi = _value(a or c), _value(b or d or a or c)
    multiplier = _BYTES[unit or other]
    lo, hi = lo * multiplier, hi * multiplier
    if lo == hi:
        return abs(lo - target) <= target * Decimal("0.025")
    return target * 3 / 4 <= lo <= target <= hi <= target * 5 / 4


def storage_claim(claim: str) -> bool:
    return bool(
        re.search(r"\bblobs?\b", claim, re.IGNORECASE)
        and re.search(r"\bfiles?\b", claim, re.IGNORECASE)
    )


def _direct_read(doc: Passage) -> re.Match[str] | None:
    """Bind the primary read method, sized corpus and result in adjacent sentences."""
    setup, sep, result = doc.text.partition(". ")
    if not sep or doc.links:
        return None
    owner = re.escape(doc.publisher)
    method = re.fullmatch(
        rf"(?:we|(?:the )?{owner}) (?:ran|timed|performed|measured) repeated "
        r"(?:(?:random|sequential) )?reads"
        r"(?: with (?:a )?(?:warm|cold)[ -]cache)?"
        r"(?: on (?:an? )?[\w-]+(?: [\w-]+){0,3})?"
        r",? (?:using|of|from) (?:a (?:database|dataset) of )?"
        rf"(?P<count>\d{{1,3}}(?:,\d{{3}})+|\d+) blobs (?:averaging|of) "
        rf"(?P<size>{_NUMBER}) (?-i:KB|KiB|bytes)",
        setup,
        re.IGNORECASE,
    )
    if not method or _value(method["count"]) < 2 or _value(method["size"]) <= 0:
        return None
    outcome = _DIRECT_RESULT.fullmatch(result)
    if not outcome or _value(outcome["percent"]) <= 0:
        return None
    return outcome


def documented_storage(doc: Passage) -> bool:
    """Require an identified primary project or an explicit repeated experiment."""
    text = doc.text.lower()
    if re.search(r"\b(?:reprinted|borrowed|adapted|copied|summari[sz]ed)\b", text):
        return False
    if _direct_read(doc):
        return True
    actor = re.escape(doc.publisher.lower().split()[-1])
    if re.search(rf"^(?:we|{actor}) (?:shuffled|sampled|timed)\b", text) and re.search(
        r"\b(?:across|over) \w+ (?:[\w-]+ )?runs\b", text
    ):
        return "blobs" in text and "seconds" in text
    owner = re.escape(doc.publisher.lower())
    if not re.search(rf"\b{owner}(?: project)?['’]s\b", text):
        return False
    return bool(
        (_RATIO.search(text) and "page size" in text and "random order" in text)
        or (_DB.search(text) and _DIR.search(text) and "export" in text)
        or (
            re.search(r"\b(?:benchmark|comparison|study) reported\b", text)
            and re.search(rf"\b{_NUMBER} blobs of\b", text)
            and _OBJECT_SIZE.search(doc.text)
        )
    )


def _footprint(claim: str, text: str) -> Disposition | None:
    if not re.search(r"\b(?:disk )?space\b", text):
        return "irrelevant", "This is not a storage footprint measurement."
    platform = re.search(r"\b(\w+) desktop\b", claim)
    if platform and not re.search(rf"\b{re.escape(platform[1])} desktop\b", text):
        return "irrelevant", "This example does not identify the requested platform."
    db, directory = _DB.findall(text), _DIR.findall(text)
    quantity = re.search(
        rf"{_FILES} (?:occupied|used) (about |roughly |approximately )?({_NUMBER})% "
        r"(more|less) (?:disk )?space than the database\b",
        claim,
    )
    if not quantity or len(db) != 1 or len(directory) != 1:
        return _UNBOUND
    base, total = _value(db[0]), _value(directory[0])
    if min(base, total) <= 0 or base == total:
        return _UNBOUND
    more = total > base
    stated = re.findall(
        rf"({_NUMBER})% (more|less) (?:disk )?space(?: than the database)?[.]?$", text
    )
    if len(stated) != 1 or (stated[0][1] == "more") != more:
        return _UNBOUND
    if more != (quantity[3] == "more"):
        return "opposes", "The direction is reversed with the database as denominator."
    # Use the precision in the claim. An exact percent gets no rounding allowance.
    for n, approximate in ((quantity[2], bool(quantity[1])), (stated[0][0], True)):
        tolerance = Decimal(1).scaleb(-len(n.partition(".")[2])) / 2 if approximate else Decimal(0)
        if abs(abs(total - base) * 100 - base * _value(n)) > base * tolerance:
            return "unclear", "The byte totals do not establish this percentage of database size."
    return None


def _elapsed(engine: str, text: str) -> Disposition | None:
    # Comparing file time / database time. A ratio above one favors the database.
    ratio = _RATIO.findall(text)
    if len(ratio) == 1 and not re.search(_RANGE, text):
        factor = _value(ratio[0])
        favored = re.findall(r"\bfavou?rs the (database|files)\b", text)
        if factor <= 0 or factor == 1 or favored != ["database" if factor > 1 else "files"]:
            return _UNBOUND
        faster = factor > 1
    else:
        pair = re.search(
            rf"reading (?:the )?{engine} table took {_RANGE}, (slower|faster) than "
            rf"(?:the )?{_RANGE} for {_FILES}\b",
            text,
        )
        if not pair or len(re.findall(_RANGE, text)) != 2 or ratio or pair[3] != pair[7]:
            return _UNBOUND
        lo, hi, other_lo, other_hi = map(_value, (pair[1], pair[2], pair[5], pair[6]))
        if not (0 < lo <= hi and 0 < other_lo <= other_hi):
            return _UNBOUND
        if not (hi < other_lo or other_hi < lo):
            return "unclear", "Overlapping time ranges do not establish a direction."
        faster = hi < other_lo
        if faster != (pair[4] == "faster"):
            return "unclear", "The written direction conflicts with the elapsed times."
    if not faster:
        return "opposes", "Under these conditions the file reads took less time than the database."
    return None


def storage_check(case: Case, doc: Passage) -> Disposition | None:
    claim, text = case.claim.lower(), doc.text.lower()
    if re.search(r"\b(?:not|never|no|neither|didn't|didn’t)\b", text + " " + claim):
        return _UNBOUND
    if case.scope == "exact" and re.search(r"\d\s*(?:[kmg]i?b|bytes?)\b", claim):
        return "unclear", "This claim requires an exact per-object size."
    # The caller binds platform and cache qualifiers before comparing direction.
    # This phrasing does not warrant transferring a percentage or an exact size.
    if case.scope == "direction" and (wanted := _DIRECT_CLAIM.fullmatch(claim)):
        observed = _direct_read(doc)
        if not observed:
            return _UNBOUND
        if wanted["engine"] != observed["engine"].lower():
            return "irrelevant", "The measured database differs from the requested engine."
        # Also keep unfamiliar hardware names tied to the setup.
        if (target := wanted["target"]) and not re.search(
            rf"\bon (?:an? )?{re.escape(target)}\b", text.partition(". ")[0]
        ):
            return "irrelevant", "The read setup does not name this target."
        if wanted["direction"] != observed["direction"].lower():
            return "opposes", "The measured blob reads went in the opposite direction."
        return None
    owner = re.search(r"\b([\w-]+)['’]s\b", claim)
    direction = re.search(rf"\bfavou?red ([\w-]+) over {_FILES}\b", claim)
    match = direction or owner
    if not match:
        return _UNBOUND
    engine = re.escape(match[1])
    if not re.search(rf"\b{engine}\b", text) or not re.search(rf"\b{_FILES}\b", text):
        return "irrelevant", "The named engine and separate files are not both identified."
    if "space" in claim:
        return _footprint(claim, text)
    if not _READ.search(claim):
        return _UNBOUND
    if not _READ.search(text):
        return "irrelevant", "This passage does not report read performance."
    if direction and case.scope == "direction":
        size = re.search(rf"\baround ({_NUMBER}) (Ki?B)\b", case.claim)
        if not size or not _workload(doc.text, _value(size[1]) * _BYTES[size[2]]):
            return "unclear", "The per-object size does not establish this approximate workload."
        if "took" in text:
            return _elapsed(engine, text)
    elif case.scope != "exact" or not re.search(r"\bfaster reads\b", claim):
        return _UNBOUND
    # A linked credit may repeat the number, but cannot supply an original method.
    speed = re.search(
        rf"({_NUMBER})% (?:faster reads(?: and writes)? [^.]*?than (?:with )?|"
        r"speed advantage on (?:both )?reads(?: and writes)? [^.]*?over (?:a )?)"
        rf"{_FILES}\b",
        text,
    )
    if not speed or "slower" in text:
        return _UNBOUND
    prefix = text[: speed.start()]
    # Keep a quoted title with its credit. A result in a different sentence
    # or a number belonging to a second project cannot inherit the first name.
    reported = (
        rf"\b{engine}(?: project)?['’]s (?:\d{{4}} )?(?:comparison|study|benchmark) reported "
    )
    credited = rf"\bcredits? {engine}['’]s (?:article|report) [^.;]+? for an? "
    approx = r"(?:roughly|approximately|about) "
    if not re.search(rf"(?:{reported}|{credited})(?:{approx})?$", prefix):
        return _UNBOUND
    if case.scope == "exact" and re.search(approx + "$", prefix) and not re.search(approx, claim):
        return "unclear", "The source gives an approximate percentage only."
    if case.scope == "exact" and re.findall(rf"({_NUMBER})%", claim) != [speed[1]]:
        return "irrelevant", "The read percentage differs from the requested value."
    return None
