"""A read-only view of a .docx as paragraphs of visible text, with clause scoping.

Each paragraph's text is built from its `<w:t>` nodes run by run, so an offset
in the text can be traced back to the exact run (and character inside it) that
holds it. That is what lets the writer split a run precisely when a match
starts or ends in the middle of one, even when the match spans several runs
with different formatting.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import docx
from docx.oxml.ns import qn
from lxml import etree

from .normalize import normalize

# Clause headings as contracts actually write them. Arabic contracts use
# ordinal words ("البند الثالث"), English ones use numbers ("Clause 3").
_AR_ORDINALS = {
    "الاول": 1, "الثاني": 2, "الثالث": 3, "الرابع": 4, "الخامس": 5,
    "السادس": 6, "السابع": 7, "الثامن": 8, "التاسع": 9, "العاشر": 10,
    # feminine forms, used with المادة (already in normalised spelling)
    "الاولي": 1, "الثانية": 2, "الثالثة": 3, "الرابعة": 4, "الخامسة": 5,
    "السادسة": 6, "السابعة": 7, "الثامنة": 8, "التاسعة": 9, "العاشرة": 10,
}
_EN_HEADING = re.compile(r"^\s*(?:clause|article|section)\s+(\d+)\b", re.IGNORECASE)
_AR_HEADING = re.compile(r"^\s*(?:البند|الماده|المادة)\s+(\S+)")


def clause_number_of_heading(text: str) -> int | None:
    m = _EN_HEADING.match(text)
    if m:
        return int(m.group(1))
    m = _AR_HEADING.match(normalize(text))
    if m:
        word = m.group(1)
        if word.isdigit():
            return int(word)
        return _AR_ORDINALS.get(word)
    return None


@dataclass
class Paragraph:
    index: int
    element: etree._Element          # the <w:p>
    text: str                        # visible text (concatenated <w:t>)
    clause: int | None               # clause this paragraph belongs to, if any
    has_revisions: bool = False      # already contains tracked changes
    spans: list[tuple[int, int, etree._Element]] = field(default_factory=list)  # (start, end, <w:r>)


def _direct_runs(p: etree._Element) -> list[etree._Element]:
    return [child for child in p if child.tag == qn("w:r")]


def _run_text(r: etree._Element) -> str:
    return "".join(t.text or "" for t in r.iter(qn("w:t")))


def read_paragraphs(document: docx.document.Document) -> list[Paragraph]:
    """Every body paragraph (including those inside tables), in document order."""
    paragraphs: list[Paragraph] = []
    current_clause: int | None = None
    for i, p in enumerate(document.element.body.iter(qn("w:p"))):
        spans, pos = [], 0
        for r in _direct_runs(p):
            t = _run_text(r)
            spans.append((pos, pos + len(t), r))
            pos += len(t)
        text = "".join(_run_text(r) for _, _, r in spans)
        heading = clause_number_of_heading(text)
        if heading is not None:
            current_clause = heading
        has_rev = any(el.tag in (qn("w:ins"), qn("w:del")) for el in p.iter())
        paragraphs.append(Paragraph(i, p, text, current_clause, has_rev, spans))
    return paragraphs
