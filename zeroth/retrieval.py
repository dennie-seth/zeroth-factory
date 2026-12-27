"""Offline, stdlib-only lexical retrieval comparison helper (Zeroth issue 10).

Document text is treated strictly as inert data. It is tokenized and counted.
It is never evaluated, interpreted, or followed as instructions.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from fractions import Fraction

__all__ = ["search", "search_with_cutoff", "STOPWORDS"]

_MSG = "invalid input"
_TOKEN = re.compile(r"[a-z0-9]+")
_WORD = re.compile(r"[A-Za-z0-9]+")
STOPWORDS = frozenset(
    """a an and are as at be but by can do does for from had has have he her
    his how i if in into is it its me my no not of on or our she so than that
    the their them then there these they this to was we were what when where
    which who why will with you your""".split()
)


def _nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def _validate_documents(documents):
    if not isinstance(documents, (list, tuple)):
        raise ValueError(_MSG)
    seen = set()
    for record in documents:
        if not isinstance(record, (list, tuple)) or len(record) != 5:
            raise ValueError(_MSG)
        if not all(_nonblank(field) for field in record):
            raise ValueError(_MSG)
        if record[0] in seen:
            raise ValueError(_MSG)
        seen.add(record[0])


def _validate_aliases(aliases):
    if aliases is None:
        return {}
    if not isinstance(aliases, dict) or not aliases:
        raise ValueError(_MSG)
    mapping = {}
    for alias, canonical in aliases.items():
        if not (isinstance(alias, str) and isinstance(canonical, str)):
            raise ValueError(_MSG)
        if not (_WORD.fullmatch(alias) and _WORD.fullmatch(canonical)):
            raise ValueError(_MSG)
        a, c = alias.lower(), canonical.lower()
        if a in mapping or a in STOPWORDS or c in STOPWORDS:
            raise ValueError(_MSG)
        mapping[a] = c
    return mapping


def _tokens(text, aliases):
    # Single-step alias mapping only; no transitive chains.
    return [aliases.get(t, t) for t in _TOKEN.findall(text.lower()) if t not in STOPWORDS]


def search(documents, question, *, scope, k, aliases=None):
    """Return up to k ranked document IDs matching question within scope."""
    return search_with_cutoff(documents, question, scope=scope, k=k, aliases=aliases)[0]


def search_with_cutoff(documents, question, *, scope, k, aliases=None):
    """Return (IDs, tied) where tied means an omitted match scored as high as the last result."""
    if not _nonblank(question) or not _nonblank(scope):
        raise ValueError(_MSG)
    if type(k) is not int or not 1 <= k <= 20:
        raise ValueError(_MSG)
    mapping = _validate_aliases(aliases)
    _validate_documents(documents)

    # Filter BEFORE any term statistics so excluded records cannot affect ranking.
    eligible = [
        (r[0], set(_tokens(r[4], mapping)))
        for r in documents
        if r[1] == scope and r[2] == "active" and r[3] == "public"
    ]
    query = sorted(set(_tokens(question, mapping)))
    if not eligible or not query:
        return [], False

    n = len(eligible)
    df = {t: sum(1 for _, tf in eligible if t in tf) for t in query}
    scored = []
    for doc_id, tf in eligible:
        # Compare products exactly. Summing rounded logs can split a tie
        # between different sets of matching terms at the result limit.
        counts = Counter(df[t] for t in query if t in tf)
        if counts:
            score = Fraction(
                math.prod((n + freq) ** count for freq, count in counts.items()),
                math.prod(freq ** count for freq, count in counts.items()),
            )
            scored.append((-score, doc_id))
    scored.sort()
    tied = len(scored) > k and scored[k - 1][0] == scored[k][0]
    return [doc_id for _, doc_id in scored[:k]], tied
