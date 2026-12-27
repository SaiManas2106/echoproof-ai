"""Local source-selection comparator using stemmed BM25 and character n-grams."""

import math
import re
from collections import Counter

from .reading import STOP, UNKNOWN, Packet, anchor

# Calibrated on reading-a through reading-f. Scores are not probabilities.
MIN_SCORE = 0.35
MIN_LEAD = 0.15


def _words(text: str) -> list[str]:
    return [t for t in re.findall(r"[^\W_]+", text.casefold()) if len(t) > 1 and t not in STOP]


def _stem(word: str) -> str:
    """Light English inflection stripping. Character features keep the original spelling."""
    if len(word) >= 5 and word.endswith(("ies", "ied")):
        return word[:-3] + "y"
    if word.endswith(("ches", "shes", "sses", "xes", "zes")):
        word = word[:-2]
    elif len(word) >= 4 and word.endswith("s") and not word.endswith(("ss", "is", "us")):
        word = word[:-1]
    for suffix in ("ing", "ed"):
        if len(word) >= len(suffix) + 3 and word.endswith(suffix):
            root = word.removesuffix(suffix)
            if root[-1] == root[-2] and root[-1] in "bdgmnprt":
                root = root[:-1]
            return root
    return word.removesuffix("e") if len(word) >= 4 and not word.endswith("ee") else word


def _grams(words: list[str]) -> Counter[str]:
    grams: Counter[str] = Counter()
    for term in words:
        padded = f" {term} "
        for size in (3, 4, 5):
            grams.update(padded[i : i + size] for i in range(len(padded) - size + 1))
    return grams


def _cosine(query: Counter[str], doc: Counter[str]) -> float:
    product = sum(n * doc[t] for t, n in query.items())
    denominator = math.sqrt(sum(n * n for n in query.values()) * sum(n * n for n in doc.values()))
    return product / denominator if denominator else 0.0


def retrieve(packet: Packet, reverse: bool) -> str:
    """Return a canonical ID or abstain, preserving explicit anchor vetoes."""
    choice = anchor(packet, reverse)
    if choice is not None:
        return choice

    papers = packet.presented(reverse)
    report = _words(packet.report)
    query = Counter(map(_stem, report))
    if len(query) < 2:
        return UNKNOWN
    query_grams = _grams(report)
    words = [_words(paper.text) for paper in papers]
    docs = [Counter(map(_stem, tokens)) for tokens in words]
    avg_length = sum(doc.total() for doc in docs) / len(docs) or 1
    df = Counter(term for doc in docs for term in doc)
    # Give unmatched report terms the weight of a singleton in the normalizer.
    # Otherwise one rare match could look like full coverage of a long report.
    idf = {t: math.log((len(docs) + 1) / (max(1, df[t]) + 0.5)) for t in query}
    normalizer = sum(idf.values())

    def bm25(doc: Counter[str]) -> float:
        k1, b = 1.2, 0.75
        scale = k1 * (1 - b + b * doc.total() / avg_length)
        total = sum(idf[t] * doc[t] * (1 + k1) / (doc[t] + scale) for t in query if t in doc)
        return total / normalizer

    ranked = []
    for paper, tokens, doc in zip(papers, words, docs, strict=True):
        score = (bm25(doc) + _cosine(query_grams, _grams(tokens))) / 2
        ranked.append((score, len(query.keys() & doc.keys()), paper.id))
    (best, overlap, pid), (second, _, _), _ = sorted(ranked, reverse=True)
    if overlap < 2 or best < MIN_SCORE or best - second < MIN_LEAD:
        return UNKNOWN
    return pid
