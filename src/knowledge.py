"""Answers from the business's own FAQ, found in code (features 4.4, 11.14, 15.1).

The model never searches for itself and never answers a business question from memory: it calls
`answer_question`, and this module either returns an entry the business wrote, or says there is none.
Matching is plain word overlap, on purpose: it is predictable, needs no keys, and a miss ends in a
person or a message, never a guess. Real retrieval (embeddings, ingestion with human review) is feature 18.44.
"""
from __future__ import annotations

import re

_STOP = frozenset(
    "a an the is are was were be do does did can could would should will you your yours i me my we our us it its "
    "of to for in on at by with and or but if so as this that these those there here what whats how when where who "
    "which why please tell about any have has had get got just like want need know ask asking question".split()
)


def _stem(word: str) -> str:
    for suffix in ("ing", "es", "s"):
        if len(word) > len(suffix) + 2 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9']+", str(text or "").lower().replace("'", ""))
    return {_stem(w) for w in words if w not in _STOP and len(w) > 1}


def search(faqs, question: str):
    """(best entry, outcome). outcome is "match", "unclear" (two entries fit equally well) or "none"."""
    wanted = tokens(question)
    if not wanted or not faqs:
        return None, "none"
    scored = []
    for faq in faqs:
        strong = tokens(" ".join(faq.keywords))  # words the business chose to stand for this answer
        overlap = len(wanted & (tokens(faq.question) | strong))
        score = overlap / len(wanted)
        hit = bool(wanted & strong)  # a word the business chose is a deliberate match, however long the question
        if overlap >= 2 or (overlap == 1 and len(wanted) == 1) or hit:
            scored.append((max(score, 0.5) if hit else score, overlap, faq))
    if not scored:
        return None, "none"
    scored.sort(key=lambda s: (s[0], s[1]), reverse=True)
    best = scored[0]
    if best[0] < 0.5:
        return None, "none"
    if len(scored) > 1 and scored[1][0] >= best[0] - 0.05 and scored[1][2].answer != best[2].answer:
        return best[2], "unclear"
    return best[2], "match"
