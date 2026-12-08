"""Locate a model-proposed quote in the document, or refuse to.

The model proposes; this module decides whether its quote really exists, and
where. Three tiers, tried in order, each stricter about what it accepts:

  1. exact        the quote is a literal substring of exactly one paragraph
  2. normalized   equal after conservative folding (quotes, spaces, Arabic
                  presentation forms); offsets mapped back to the original
  3. fuzzy        a near match (similarity >= FUZZY_THRESHOLD) that is also a
                  clear winner: the runner-up must be at least FUZZY_MARGIN worse

Anything ambiguous (the quote appears twice, or two fuzzy candidates are close)
is a typed refusal, never a guess. A clause hint narrows the search to that
clause's paragraphs, which is how a repeated phrase becomes unambiguous.
"""
from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from enum import Enum

from .document import Paragraph
from .normalize import extend_over_dropped, normalize, normalize_with_map

FUZZY_THRESHOLD = 0.90
FUZZY_MARGIN = 0.05


class MatchStatus(str, Enum):
    FOUND = "found"
    NOT_FOUND = "not_found"
    AMBIGUOUS = "ambiguous"


@dataclass
class Match:
    status: MatchStatus
    method: str | None = None           # exact | normalized | fuzzy
    paragraph: Paragraph | None = None
    start: int = 0                      # offsets into paragraph.text
    end: int = 0
    score: float = 1.0
    note: str = ""

    @property
    def matched_text(self) -> str:
        return self.paragraph.text[self.start:self.end] if self.paragraph else ""


def _scope(paragraphs: list[Paragraph], clause: int | None) -> list[Paragraph]:
    if clause is None:
        return paragraphs
    return [p for p in paragraphs if p.clause == clause]


def _exact(quote: str, paras: list[Paragraph]) -> list[tuple[Paragraph, int, int]]:
    hits = []
    for p in paras:
        start = p.text.find(quote)
        while start != -1:
            hits.append((p, start, start + len(quote)))
            start = p.text.find(quote, start + 1)
    return hits


def _normalized(quote: str, paras: list[Paragraph]) -> list[tuple[Paragraph, int, int]]:
    nq = normalize(quote)
    hits = []
    if not nq:
        return hits
    for p in paras:
        np_, idx = normalize_with_map(p.text)
        start = np_.find(nq)
        while start != -1:
            end = start + len(nq) - 1
            hits.append((p, idx[start], extend_over_dropped(p.text, idx[end] + 1)))
            start = np_.find(nq, start + 1)
    return hits


def _fuzzy(quote: str, paras: list[Paragraph]) -> list[tuple[float, Paragraph, int, int]]:
    """Best-scoring window per paragraph, comparing on word boundaries."""
    nq = normalize(quote)
    q_words = nq.split(" ")
    n = len(q_words)
    scored = []
    for p in paras:
        np_, idx = normalize_with_map(p.text)
        words, starts, pos = np_.split(" "), [], 0
        for w in words:
            starts.append(pos)
            pos += len(w) + 1
        best = None
        for size in {max(1, n - 1), n, n + 1}:
            for i in range(0, max(1, len(words) - size + 1)):
                window = " ".join(words[i:i + size])
                score = SequenceMatcher(None, nq, window).ratio()
                if best is None or score > best[0]:
                    s = starts[i]
                    e = s + len(window) - 1
                    if window:
                        best = (score, p, idx[s], extend_over_dropped(p.text, idx[e] + 1))
        if best:
            scored.append(best)
    return sorted(scored, key=lambda t: t[0], reverse=True)


def locate(quote: str, paragraphs: list[Paragraph], clause: int | None = None) -> Match:
    paras = [p for p in _scope(paragraphs, clause) if not p.has_revisions]
    if not quote.strip():
        return Match(MatchStatus.NOT_FOUND, note="empty quote")
    if clause is not None and not paras:
        return Match(MatchStatus.NOT_FOUND, note=f"clause {clause} not found in document")

    for method, finder in (("exact", _exact), ("normalized", _normalized)):
        hits = finder(quote, paras)
        if len(hits) == 1:
            p, s, e = hits[0]
            return Match(MatchStatus.FOUND, method, p, s, e)
        if len(hits) > 1:
            where = sorted({h[0].index for h in hits})
            return Match(MatchStatus.AMBIGUOUS, method,
                         note=f"quote appears {len(hits)} times (paragraphs {where}); add a clause hint")

    ranked = _fuzzy(quote, paras)
    if not ranked or ranked[0][0] < FUZZY_THRESHOLD:
        best = ranked[0][0] if ranked else 0.0
        return Match(MatchStatus.NOT_FOUND, note=f"no paragraph contains this text (best similarity {best:.2f})")
    if len(ranked) > 1 and ranked[0][0] - ranked[1][0] < FUZZY_MARGIN:
        return Match(MatchStatus.AMBIGUOUS, "fuzzy",
                     note=f"two near matches ({ranked[0][0]:.2f} vs {ranked[1][0]:.2f})")
    score, p, s, e = ranked[0]
    return Match(MatchStatus.FOUND, "fuzzy", p, s, e, score=round(score, 3))
