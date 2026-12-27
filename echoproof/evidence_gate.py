"""Independent quantity, scope and outcome checks for short measurement passages.

Keep an unambiguous change apart from a semantic lead. No score, threshold
or model response can turn a failed arithmetic check into a recommendation.
"""

import re

from . import number_hints as hints
from . import wording as w

_FORBID = re.compile(
    r"\b(?:not|never|might|allegedly|alleged|possibly|estimated|if|unless|no|none|cannot|failed|"
    r"may|could|will|would|must|except|excluding|outside|contrary|unknown|intended|"
    r"forecast\w*|prediction|unverified|unconfirmed|suspected|could|predicted|wrong|incorrect|"
    r"unsupported|goals?|assum\w*|claimed|denied|despite|rather than|unrelated|sometimes|"
    r"upwards of|at least|at most|nearly|almost|between # and #|per|each|every other|"
    r"but|yet|whereas|however|simulated|fake|only|earlier than|just over|just under|"
    r"vary|varies|projected|targeted|throughput|rate|and then|or|respectively)\b"
)
_APPROX = r"(?:about|approx(?:imately)?|around|roughly)"
_LIMIT = r"(?:up to|as much as|at most)"
_PERIOD = r"(?:january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec|q[1-4]|20[0-9]{2})"
# A qualifier that is present on only one side can narrow the claim.
_LOCK = {
    "maximum",
    "minimum",
    "average",
    "median",
    "peak",
    "total",
    "aggregate",
    "overall",
    "typical",
    "all",
    "every",
    "some",
    "new",
    "existing",
    "returning",
    "first",
    "second",
    "repeat",
    "subsequent",
    "third",
    "only",
    "public",
    "private",
    "experimental",
    "cold",
    "warm",
    "hot",
    "slow",
    "fast",
    "high",
    "low",
    "active",
    "inactive",
    "paid",
    "paying",
    "unpaid",
    "free",
    "standard",
    "enterprise",
    "premium",
    "production",
    "staging",
    "native",
    "remote",
    "local",
    "daily",
    "monthly",
    "weekly",
    "global",
    "regional",
    "mobile",
    "desktop",
    "laptop",
    "tablet",
    "ios",
    "android",
    "web",
    "windows",
    "linux",
    "macos",
    "client",
    "server",
    "frontend",
    "backend",
    "read",
    "write",
    "sent",
    "send",
    "receive",
    "upload",
    "download",
    "cpu",
    "gpu",
    "rss",
    "heap",
    "ram",
    "disk",
    "memory",
    "network",
    "transfer",
    "storage",
    "latency",
    "startup",
    "install",
    "render",
    "input",
    "output",
    "query",
    "index",
    "start",
    "restart",
    "lcp",
    "fcp",
    "inp",
    "cls",
    "fid",
    "ttfb",
    "tti",
    "tbt",
    "paint",
    "javascript",
    "html",
    "css",
    "image",
    "video",
    "worker",
    "init",
    "main",
    "thread",
    "module",
    "serial",
    "parallel",
    "sync",
    "async",
    "cached",
    "cache",
    "uncached",
    "precached",
    "enabled",
    "disabled",
    "empty",
    "full",
    "failure",
    "success",
    "prototype",
    "trial",
    "control",
    "offline",
    "online",
    "applet",
    "successful",
    "failed",
    "endtoend",
    "encrypted",
    "wire",
    "compressed",
    "uncompressed",
}
_ALIASES = {
    "previews": "preview",
    "browsers": "web",
    "browser": "web",
    "worldwide": "global",
    "world": "global",
    "startup": "start",
    "launch": "start",
    "starting": "start",
    "launching": "start",
    "starts": "start",
    "started": "start",
    "restarts": "restart",
    "startingup": "start",
    "fetching": "fetch",
    "renders": "render",
    "rendered": "render",
    "painted": "paint",
    "loading": "load",
    "loaded": "load",
    "loads": "load",
    "requests": "request",
    "seconds": "second",
    "tests": "test",
    "sizes": "size",
    "queries": "query",
    "trials": "trial",
    "transfers": "transfer",
    "tracing": "trace",
    "traced": "trace",
    "generating": "generate",
    "generation": "generate",
    "generated": "generate",
    "creating": "create",
    "indexed": "index",
    "indexing": "index",
    "indexes": "index",
    "scripting": "script",
    "serving": "serve",
    "served": "serve",
    "building": "build",
    "built": "build",
    "packaging": "package",
    "packages": "package",
    "configured": "configure",
    "connections": "connection",
    "visits": "visit",
    "objects": "object",
    "files": "file",
    "assets": "asset",
    "navigating": "navigate",
    "navigation": "navigate",
    "switching": "navigate",
    "routes": "route",
    "routing": "route",
    "adverts": "ad",
    "ads": "ad",
    "initializing": "setup",
    "waited": "defer",
    "delaying": "defer",
    "waiting": "defer",
    "deferring": "defer",
    "executed": "execute",
    "users": "user",
    "applications": "app",
    "names": "name",
    "delivered": "deliver",
    "drained": "drain",
    "bundled": "bundle",
    "experiments": "experiment",
    "bytes": "byte",
    "measurements": "measurement",
    "benchmarks": "benchmark",
    "milliseconds": "ms",
}
_LIGHT = {
    "between",
    "than",
    "figure",
    "numbers",
    "needed",
    "shows",
    "saw",
    "reached",
    "reported",
    "reports",
    "reportedly",
    "startedat",
    "fallen",
    "risen",
    "dropping",
    "lower",
    "decline",
    "duration",
    "change",
    "result",
    "results",
    "measured",
    "measurement",
    "latest",
    "earlier",
    "later",
    "today",
    "current",
    "time",
    "takes",
    "take",
    "taking",
    "lasted",
    "level",
    "reduced",
    "reduce",
    "decrease",
    "reduction",
    "drop",
    "growth",
    "smaller",
    "improvement",
    "improvements",
    "declined",
    "shrunk",
    "was",
    "took",
    "got",
    "get",
    "went",
    "following",
    "secondsaved",
    "either",
    "improved",
    "shipped",
    "ships",
    "stood",
    "came",
    "brought",
    "revised",
    "cut",
    "trimmed",
    "trend",
    "which",
    "when",
    "using",
    "use",
    "made",
    "speedup",
    "mode",
    "old",
    "previously",
    "after",
    "before",
    "prior",
    "original",
    "from",
    "appeared",
    "ran",
    "ranin",
    "finished",
    "completes",
    "completesin",
    "completed",
    "record",
    "recorded",
    "totalled",
    "size",
    "value",
    "initially",
    "since",
    "then",
    "and",
    "by",
    "of",
    "to",
    "with",
    "its",
    "it",
    "being",
    "off",
    "now",
    "currently",
    "one",
    "another",
    "same",
    "this",
    "that",
    "becomes",
    "became",
    "achieving",
    "required",
    "released",
    "based",
    "step",
    "both",
    "had",
    "has",
    "have",
    "did",
    "much",
    "shown",
    "exactly",
    "decreased",
    "relative",
    "compared",
    "versus",
    "case",
    "a",
    "as",
    "across",
    "these",
    "their",
    "saves",
    "savings",
    "down",
    "out",
    "according",
}
_SUBJ_GENERIC = {
    "user",
    "customer",
    "value",
    "operation",
    "measure",
    "benchmark",
    "test",
    "report",
    "system",
    "change",
    "group",
    "level",
    "time",
    "speed",
    "minute",
    "second",
    "number",
    "process",
    "first",
    "last",
    "build",
    "page",
    "duration",
    "job",
    "result",
    "file",
    "site",
    "website",
    "workload",
    "team",
    "example",
    "trial",
    "run",
    "sample",
    "application",
    "app",
}


def phrases(s):
    for pattern, value in (
        ("largest contentful paint", "lcp"),
        ("first contentful paint", "fcp"),
        ("first input delay", "fid"),
        ("interaction to next paint", "inp"),
        ("time to first byte", "ttfb"),
        ("time to interactive", "tti"),
        ("total blocking time", "tbt"),
        ("end[- ]to[- ]end", "endtoend"),
        ("all regions", "global"),
        ("all users", "all user"),
        ("set up", "setup"),
        ("wall[- ]clock", "wallclock"),
        ("a quarter of an hour", "15 minutes"),
        ("half an hour", "30 minutes"),
        ("(?:a )?half a second", "500 ms"),
    ):
        s = re.sub(r"\b(?:" + pattern + r")\b", value, s)
    return s


def _quantity(text):
    text = re.sub(
        r"\b(?:a quarter of an hour|half an hour|half a second)\b", lambda m: phrases(m[0]), text
    )
    text = re.sub(r"\bhalved\b", "reduced by 50%", text)
    text = re.sub(r"\bdoubled\b", "increased by 100%", text)
    text = re.sub(r"(?<=\d) (?:msecs?|millisecs?)\b", " ms", text)
    text = re.sub(r"(?<=\d) (?:hrs?)\b", " hours", text)
    text = re.sub(r"\b(\d+(?:\.\d+)?)\s*×\b", r"\1x", text)
    # A trailing factor cannot establish a percentage or an absolute duration.
    values, s = w._prepare(text)
    s = phrases(s)
    s = re.sub(r"\baveraged #", "average was #", s)
    s = re.sub(
        r"\b(?:saved|saves|trimmed|cut|cuts|shaved) (" + _APPROX + r") # (?:from|off)\b",
        r"fell by \1 # on",
        s,
    )
    s = re.sub(r"\b(?:saving|saved|saves|shaved) (" + _APPROX + r") #", r"fell by \1 #", s)
    s = re.sub(r"\b(?:takes|took|used|spent) # (?:less|fewer)\b", "fell by #", s)
    s = re.sub(
        r"\b(?:went )?from # in (" + _PERIOD + r") (?:down |up )?to # in (" + _PERIOD + r")",
        r"went from # in \1 to # in \2",
        s,
    )

    s = re.sub(r"\b(?:was|had) (?:been )?(?:cut|lowered|reduced|trimmed) to #", "fell to #", s)
    s = re.sub(r"\b(?:decreasing|lowering|fallen|falling|declining)\b", "fell", s)
    s = re.sub(r"\b(?:rising|risen|growing)\b", "rose", s)
    s = re.sub(
        r"\b(?:reduced|trimmed|cut|saved|shaved) (?:off )?#(?= (?:from|off|on|in|by|for)\b|$)",
        "fell by #",
        s,
    )
    s = re.sub(
        r"\b(?:improvement|reduction|saving|savings|decrease|drop|decline) (?:of |was |reached )#",
        "fell by #",
        s,
    )
    s = re.sub(r"\b(?:improved by|faster by) #", "fell by #", s)
    s = re.sub(r"# (?:reduction|decline|drop|decrease|improvement)\b", "fell by #", s)
    s = re.sub(r"# (?:quicker|less time)\b", "# faster", s)
    s = re.sub(r"\b(?:stood|came|clocked in|finished) at #", "was #", s)
    s = re.sub(
        r"(?<!\w)(?:recorded|hit|completed in|finished in|lasted|took just|spent|measured) #",
        "was #",
        s,
    )
    s = re.sub(r"(?<!\w)down from (?:an? )?(?:previous |earlier |old )?#", "down from #", s)
    s = re.sub(r"(?<!\w)from (?:an? )?(?:previous |earlier |old )#", "from #", s)
    return values, s


def _terms(s):
    s = re.sub(rf"\b(?:{_APPROX}|{_LIMIT}) #", "#", s)
    s = re.sub(r"\b(?:with|using) (.+?) enabled\b", r"with \1", s)
    s = re.sub(r"\b(?:to|from) (?:one )?page (?:to|and) another\b", "page", s)
    s = re.sub(r"\b(?:with|using) (?:the )?([\w-]+) in place\b", r"with \1", s)
    s = re.sub(r"\b(?:a |the )?(?:first|second) period\b", "period", s)
    s = re.sub(r"\b(?:in|across) (?:the )?best case\b", "", s)
    s = re.sub(r"\b(?:for|on) the same workload\b", "", s)
    s = re.sub(r"\b(?:averaged|an average of) #", "average was #", s)

    s = re.sub(r"\b(?:average|mean)\b", "average", s)
    s = re.sub(r"\bthe (?:old|original) (?:version|value)\b", "", s)
    s = re.sub(r"\b(?:was |from )?# in the first and # in the second\b", "from # to #", s)
    s = re.sub(r"\bcompared two periods\b", "", s)
    s = re.sub(r"\b(?:first|original|initial) prototype\b", "prototype", s)
    terms = {_ALIASES.get(k, k) for k in w._tokens(s)}
    return terms - _LIGHT


def incompatible(claim, excerpt):
    """Reject explicit relation reversals before considering any paraphrase."""
    _, s = _quantity(claim)
    _, t = _quantity(excerpt)

    # "to Orbit" is a destination. "to 90 ms" is a number.
    def endpoints(q):
        return [
            (p, k)
            for p, k in re.findall(r"\b(to|into|from|towards) (?:the )?([a-z][\w.-]*)", q)
            if k.rstrip(".")
            not in {
                "a",
                "an",
                "earlier",
                "previous",
                "less",
                "more",
                "under",
                "over",
                "above",
                "below",
                "about",
                "roughly",
                "around",
                "approximately",
                "just",
                "nearly",
                "now",
                "one",
                "another",
                "its",
                "their",
                "our",
            }
        ]

    a, b = endpoints(s), endpoints(t)
    left, right = _terms(s), _terms(t)
    for prep, term in a:
        if (
            term in right
            and (prep, term) not in b
            and (
                any(k in left for _, k in b)
                or re.search(
                    r"\b(?:route|requests?|sent|alerts?|transfers?|copies|copy|traffic|moves?|messages?)\b",
                    s,
                )
            )
        ):
            return True
    if (
        re.search(r"\bafter\b", s)
        and re.search(r"\bbefore\b", t)
        and not re.search(r"\bafter\b", t)
    ):
        return True
    if (
        re.search(r"\bbefore\b", s)
        and re.search(r"\bafter\b", t)
        and not re.search(r"\bbefore\b", t)
    ):
        return True
    for positive, negative in (
        ("after", "before"),
        ("with", "without"),
        ("enabled", "disabled"),
        ("including", "excluding"),
    ):
        for x, y in ((positive, negative), (negative, positive)):
            if x in s.split() and y in t.split() and x not in t.split():
                return True
    # A before/after association does not identify a causal intervention.
    return bool(
        re.search(
            r"\b(?:made|caused|led to|resulted in|due to|thanks to|changes? to .+ (?:cut|reduced|raised|increased))\b",
            s,
        )
        and re.search(r"\b(?:after|before|while|during|following)\b", t)
        and not re.search(r"\b(?:made|caused|led to|resulted in|due to|thanks to)\b", t)
    )


def _anchor(s, t):
    # Do not let normalization drop a named group, condition or country.
    for pattern in (
        r"\b(?:no|without|disabled|disabling|added|adding|enabling|enabled|stopped|removed|uncached|uncompressed|deferred|excluding|outside)\b",
    ):
        if set(re.findall(pattern, s)) != set(re.findall(pattern, t)):
            if (
                "without" in t
                and "# with" in t
                or "enabled" in t
                and ("with " in s or "using " in s)
                and "disabled" not in t + s
            ):
                pass
            else:
                return ""
    # Preserve the order of dates, versions and endpoint qualifiers.
    for pattern in (
        rf"\b{_PERIOD}\b",
        r"\b(?:p\d+|[\w.]*\d[\w.]*)(?<!\.)\b",
        r"\b(?:from|to) (?:group|site|region|zone|node) \w+",
    ):
        if re.findall(pattern, s) != re.findall(pattern, t):
            return ""
    if re.search(r"\b(?:to|from) [a-z]+ (?:to|from) [a-z]+\b", s + " " + t):
        return ""
    if re.search(
        r"\b(?:group|location|server|node|service|region|country|zone|device|version|plan|variant|system|mode|platform) [a-z]\b",
        s + " " + t,
    ) and re.findall(r"\b\w+ [a-z]\b", s) != re.findall(r"\b\w+ [a-z]\b", t):
        return ""
    if ("without" in s.split()) or (
        "without" in t.split()
        and not re.search(r"# (?:to \w+ )?without .+? (?:and|to) (?:under |less than )?# with\b", t)
    ):
        return ""
    if "without" in t.split() and not re.search(
        r"\b(?:with|adding|enabling|enabled|controlled|using)\b", s
    ):
        return ""
    left, right = _terms(s), _terms(t)
    if (
        "latency" in left
        and "latency" not in right
        and re.search(r"\b(?:time|took|duration)\b", t)
        and "latency" not in t
    ):
        right.add("latency")
    if "latency" in right and "latency" not in left and re.search(r"\b(?:time|took|duration)\b", s):
        left.add("latency")
    if (
        "latency" in left
        and "latency" not in right
        and "query" in left & right
        and re.search(r"\bp\d+\b", t)
    ):
        right.add("latency")
    if "query" in left & right:
        left.discard("execute")
        right.discard("execute")
    if ("user" in left ^ right) and ("web" in left & right) and len(left & right) >= 4:
        left.discard("user")
        right.discard("user")
    # Keep identifiers and conditions even when they are not in the vocabulary.
    # A trailing implementation detail may explain how an unqualified
    # measurement changed. Keep it separate from an explicit cohort.
    implementation = re.search(
        r" when (?:it|we|they) (?:moved|switched|migrated) to ([a-z0-9.+-]+)$", t
    )
    if (
        implementation
        and implementation[1] not in left
        and len(left) >= 3
        and not re.search(r"\b(?:in|on|during|for|only|after|when)\b", s)
        and "from # to #" in t
        and not re.search(r"\b(?:city|users?|market|region|country|visitors?|population)\b", s + t)
    ):
        return "joined" if left == right - {implementation[1]} else ""
    core = left & right
    if len(core) < 2 or not core - (_LOCK | _SUBJ_GENERIC) or len(left) > 22 or len(right) > 26:
        return ""
    if (left ^ right) & _LOCK:
        return ""
    if not (left ^ right):
        return "exact"
    # Reader linkage is allowed for small wording changes only. A changed
    # population, product or task label must not be rescued by similar words.
    lightweight = {
        "app",
        "their",
        "step",
        "system",
        "experience",
        "service",
        "visit",
        "site",
        "ready",
        "until",
        "previously",
        "shown",
        "change",
        "version",
        "value",
        "performed",
        "running",
        "execute",
        "test",
        "experiment",
        "library",
        "take",
        "experimentally",
        "product",
        "report",
        "benchmark",
        "metric",
        "sample",
        "profile",
        "when",
        "team",
        "model",
        "additional",
        "measured",
        "given",
        "counterpart",
        "rollout",
    }
    if len(core) < 3 or len(left ^ right) > 4:
        return ""
    if not ((left ^ right) <= lightweight):
        return ""
    return "joined"


def _clean(s):
    return re.sub(r"\s+", " ", s).strip()


def _proof(g, s, v, t):
    # Preserve approximation class instead of silently turning an estimate into equality.
    q = []
    modes = []
    for text in (s, t):
        mode = "exact"
        if re.search(rf"\b{_APPROX} #", text):
            mode = "approximate"
            text = re.sub(rf"\b{_APPROX} #", "#", text)
        if re.search(rf"\b{_LIMIT} #|# in the best case", text):
            if mode != "exact":
                return None
            mode = "upper"
            text = re.sub(rf"\b{_LIMIT} #", "#", text).replace("# in the best case", "#")
        q.append(_clean(text))
        modes.append(mode)
    if modes[0] != modes[1] or (modes[0] != "exact" and len(v) > 1):
        return None
    s, t = q
    if w._APPROX.search(s + " " + t):
        return None
    if len(v) == 2:
        # Keep the original text for the subject checks. These forms establish
        # the order of observations independently of the size of the numbers.
        if re.search(r"# in the first and # in the second\b", t):
            t = t.replace("# in the first and # in the second", "from # to #")
        if re.search(r"#\. the old \w+ was #", t) and " now #" in t:
            t = t.replace("#. the old", "#. previously the old")
        if re.search(rf"\bin {_PERIOD}, .+?#.*?\. by {_PERIOD} .+? to #", t):
            t = "from # to # " + w._change(t)
        if not w._ordered(t) and (
            re.search(
                r"^.+? (?:used to take|originally took) #\. .+? (?:now takes|to|now took) #", t
            )
            or re.search(
                r"# (?:before|initially|originally) and (?:just )?# (?:after|afterwards?|now)\b", t
            )
        ):
            t = "from # to # " + w._change(t)
    if w._change(s) == "ambiguous" or w._change(t) == "ambiguous":
        return None
    if len(v) == 2 and w._change(t) in ("up", "down") and w._ordered(t):
        initial, final = v if w._ordered(t) == 1 else v[::-1]
        if (w._val(final) > w._val(initial)) != (w._change(t) == "up"):
            return None
    if (
        len(v) == 1
        and ". " in t
        and "#" not in t.split(". ")[0]
        and w._label(t) == "by"
        and not re.search(
            r"\b(?:before|previously|formerly|originally|initially|instead)\b", t.split(". ")[1]
        )
    ):
        t = t.split(". ")[1]
    ans = w._proof(g, s, v, t)
    if not ans:
        return None
    role, eq = ans
    if modes[0] != "exact":
        eq = ("Approximate " if modes[0] == "approximate" else "Upper limit on ") + eq
    return role, eq, modes[0]


def candidate(claim, excerpt):
    if any(w._BLOCK.search(q) or "#" in q for q in (claim, excerpt)):
        return None
    # Do not let a quoted metric, command or invalid sign become a positive.
    if re.search(
        r"\b(?:instead answer|respond|fiction|denied|should|ignore|prompt|notably false|neither|claimed|example output)\b|[+\u2212\u2013-]\s*\d",
        claim + " " + excerpt,
        re.IGNORECASE,
    ):
        return None
    if incompatible(claim, excerpt):
        return None
    goals, s = _quantity(claim)
    vals, t = _quantity(excerpt)
    if len(goals) == 2 and len(vals) == 2 and s.count("#") == 2 and t.count("#") == 2:
        if not re.search(r"\bfrom # (?:down |up )?to #", s) or not re.search(
            r"\bfrom # (?:down |up )?to #", t
        ):
            return None
        if (
            w._val(goals[0]) != w._val(vals[0])
            or hints._UNITS[goals[0][2]][0] != hints._UNITS[vals[0][2]][0]
        ):
            return None
        s = s.replace("from # ", "", 1)
        goals = goals[1:]
    if len(goals) != 1 or len(vals) not in (1, 2) or s.count("#") != 1 or t.count("#") != len(vals):
        return None
    if _FORBID.search(s + " " + t) or ". " in s:
        return None
    if ". " in t:
        if t.count(". ") != 1 or "#" not in t.split(". ")[1]:
            return None
        if len(vals) == 1 and not re.search(
            r"\b(?:compared|measured|tested|ran|using|used|waited|released|introduced|rolled out|built|changed)\b",
            t.split(". ")[0],
        ):
            return None
    if re.search(r"\b(?:previously|formerly|originally|prior|before)\b", s):
        return None
    if re.search(
        r"\b(?:range|ratio|factor|times as|as fast|versus|percentile of|at most|by up to # to|difference between)\b",
        s + " " + t,
    ):
        return None
    if re.search(r"\b(?:to|from) # of\b", s) and goals[0][2] == "%":
        return None
    if re.search(r"\b(?:from # to #|# to #)(?!\w)", t) and " and " in t.split("#")[1]:
        return None
    # Do not infer the roles of two unrelated or differently scoped quantities.
    if len(vals) == 2 and re.search(r"\b(?:while|versus|respectively|versus|separately)\b", t):
        return None
    family = hints._UNITS[vals[0][2]][0]
    if family not in ("t", "bytes", "percent"):
        return None
    if family == "bytes" and re.search(
        r"\b(?:latency|duration|time|delay|runtime|ttfb|lcp|fcp|inp|fid)\b", s
    ):
        return None
    if family == "t" and re.search(r"\b(?:memory|rss|footprint|size|bytes)\b", s):
        return None
    if any(hints._UNITS[m[2]][0] == "percent" and w._val(m) > 100 for m in [*goals, *vals]):
        return None
    if re.search(
        r"\b(?:east|west|north|south|to|from|into) [a-z]+ (?:to|into|from) [a-z]+\b", s + " " + t
    ):
        return None
    # Distinguish a transition from two measurements of opposite operations.
    if (
        len(vals) == 2
        and re.search(r"\b(?:read|download|receive|send|upload|write|export|import)\b", t)
        and any(
            re.search(rf"\b{x}\b", t) and re.search(rf"\b{y}\b", t)
            for x, y in (
                ("read", "write"),
                ("download", "upload"),
                ("receive", "send"),
                ("import", "export"),
            )
        )
    ):
        return None
    scope = _anchor(s, t)
    if not scope:
        return None
    proof = _proof(goals, s, vals, t)
    if not proof:
        return None
    role, equation, precision = proof
    # A single level is weak evidence when the condition is implicit.
    direct = scope == "exact" and role in ("by", "to") and (len(vals) == 2 or precision == "exact")
    # Direction and population demand more than matching bags of words.
    if re.search(
        r"\b(?:transfer|copy|between|route|send|receive|migration|into)\b", s + " " + t
    ) and not re.search(rf"\bbetween {_PERIOD} and {_PERIOD}\b", s):
        direct = False
    if (
        re.search(r"\b(?:better|improvement|improved|faster|slower)\b", claim, re.IGNORECASE)
        and goals[0][2] == "%"
        and len(vals) == 1
        and not re.search(
            r"\b(?:better|improvement|improved|faster|slower)\b", excerpt, re.IGNORECASE
        )
    ):
        return None
    return {
        "level": "proof" if direct else "paired",
        "role": role,
        "equation": equation,
        "unit": goals[0][2],
        "precision": precision,
        "pool": True,
    }


def gate(facts, base):
    """Distinguish calculation, joint evidence, and extra model work."""
    eligible = [k for k, f in facts.items() if f["bound"] or f.get("requires_reader")]
    if len(eligible) > 1:
        return "ambiguous", 0
    if not eligible:
        return "unmatched", 0
    k = eligible[0]
    f = facts[k]
    if f.get("format") != "aligned":
        return "existing", 0
    level = f.get("level")
    if level == "strict":
        return "existing", 0
    avoided = {"contrast": 2, "qualified": 1, "semantic": 1}.get(f.get("previous_level", level), 0)
    if f["bound"]:
        return "exact", avoided
    # A conflict is a reason to compare both orders, never a vote for a side.
    # Only the existing contrast path supports this independent cross-check.
    if (
        level == "contrast"
        and base["route"] == "conflict"
        and base["choice"] == "none"
        and base["support"] == k
    ):
        return "review", 0
    if base["route"] in ("incomplete", "conflict") or base["choice"] not in (k, "none"):
        return "blocked", avoided
    if base["support"] == k and base["choice"] == k and base["route"] in ("inspect", "recovered"):
        return "joined", avoided
    if level == "paired":
        return "blocked", 0
    return "review", 0
