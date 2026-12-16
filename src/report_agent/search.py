"""Keyword search over the passages (BM25). Enough for three short reports."""

import re

from rank_bm25 import BM25Plus

from shipsafe.adapter import Passage

# Words too common to say anything about which passage is wanted.
STOPWORDS = frozenset(
    "a an and are as at by did do does each for from had has have how in is it its many much "
    "of on or that the their to was were what when where which who why will with you your".split()
)


def words(text: str) -> list[str]:
    """Lowercase words without common ones, plural endings or possessives."""
    found = re.findall(r"[a-z0-9]+(?:[.,][0-9]+)*", re.sub(r"['’]s\b", "", text.lower()))
    return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in found if w not in STOPWORDS]


def search(question: str, passages: list[Passage], top_k: int) -> list[Passage]:
    """The `top_k` passages that best match the question, best first."""
    if top_k < 1 or not passages:
        return []
    scores = BM25Plus([words(p.text) for p in passages]).get_scores(words(question))
    ranked = sorted(zip(scores, passages), key=lambda pair: -pair[0])
    return [passage for _, passage in ranked[:top_k]]
