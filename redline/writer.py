"""Write located edits into the .docx as native Word tracked changes.

No model is involved here. Each edit becomes a `<w:del>` around the original
runs (their text moved to `<w:delText>`) followed by a `<w:ins>` holding the
replacement, so the lawyer sees a normal redline and can accept or reject each
change in Word.

  * Formatting survives: the runs being deleted keep their own `<w:rPr>`, and
    the inserted run copies the `<w:rPr>` of the first deleted run (bold,
    font, size, and right-to-left for Arabic).
  * A match that starts or ends mid-run splits that run; nothing outside the
    matched characters is touched.
  * Edits in one paragraph are applied right to left, so earlier offsets stay
    valid; overlapping edits are refused as conflicts, not merged.
  * Revision ids continue after the highest id already in the document.
"""
from __future__ import annotations

import copy
import io
from dataclasses import dataclass
from datetime import datetime, timezone

import docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from .document import Paragraph, read_paragraphs, _direct_runs, _run_text
from .matcher import Match, MatchStatus, locate

XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_TEXT_ONLY_CHILDREN = {qn("w:rPr"), qn("w:t")}


@dataclass
class Finding:
    """One proposed edit. Typically produced by a model, never trusted as-is."""
    id: str
    quote: str                   # text the model says is in the contract
    replacement: str             # what it should become ("" deletes it)
    reason: str = ""
    clause: int | None = None    # optional scope hint


@dataclass
class Result:
    id: str
    status: str                  # applied | not_found | ambiguous | conflict | unsupported
    method: str | None = None
    paragraph: int | None = None
    start: int | None = None     # offset of the match in the paragraph's original text
    matched_text: str = ""
    replacement: str = ""
    score: float | None = None
    note: str = ""


class _Ids:
    def __init__(self, body):
        used = [int(el.get(qn("w:id"))) for el in body.iter(qn("w:ins"), qn("w:del"))
                if el.get(qn("w:id"), "").isdigit()]
        self.next = max(used, default=0) + 1

    def take(self) -> str:
        value, self.next = self.next, self.next + 1
        return str(value)


def _split_run(run, offset: int):
    """Split a text-only run at `offset`; returns (left, right). Both keep the rPr."""
    text = _run_text(run)
    right = copy.deepcopy(run)
    for r, part in ((run, text[:offset]), (right, text[offset:])):
        for t in list(r.iter(qn("w:t"))):
            r.remove(t)
        t = OxmlElement("w:t")
        t.set(XML_SPACE, "preserve")
        t.text = part
        r.append(t)
    run.addnext(right)
    return run, right


def _revision(tag: str, ids: _Ids, author: str, stamp: str):
    el = OxmlElement(tag)
    el.set(qn("w:id"), ids.take())
    el.set(qn("w:author"), author)
    el.set(qn("w:date"), stamp)
    return el


def _apply_one(p: Paragraph, start: int, end: int, replacement: str,
               ids: _Ids, author: str, stamp: str) -> str | None:
    """Apply one edit to paragraph `p`. Returns an error note, or None on success."""
    runs, spans, pos = _direct_runs(p.element), [], 0
    for r in runs:
        t = _run_text(r)
        spans.append((pos, pos + len(t), r))
        pos += len(t)
    covered = [(s, e, r) for s, e, r in spans if e > start and s < end]
    if not covered:
        return "matched text is not inside plain runs"
    if any(child.tag not in _TEXT_ONLY_CHILDREN for _, _, r in covered for child in r):
        return "matched text spans a field, tab, break or drawing; left for manual edit"

    # Split the boundary runs so the covered range is exactly a list of whole runs.
    first_s, _, first_r = covered[0]
    if start > first_s:
        _, first_r = _split_run(first_r, start - first_s)
        covered[0] = (start, covered[0][1], first_r)
    last_s, last_e, last_r = covered[-1]
    if end < last_e:
        last_r, _ = _split_run(last_r, end - last_s)
        covered[-1] = (last_s, end, last_r)
    if len(covered) == 1:
        covered[0] = (start, end, last_r)
    # Collect the runs between the two boundaries (bookmarks and proofing marks stay put).
    run_elems = []
    node = covered[0][2]
    while node is not None:
        if node.tag == qn("w:r"):
            run_elems.append(node)
        if node is covered[-1][2]:
            break
        node = node.getnext()

    template_rpr = run_elems[0].find(qn("w:rPr"))
    deletion = _revision("w:del", ids, author, stamp)
    run_elems[0].addprevious(deletion)
    for r in run_elems:
        for t in r.findall(qn("w:t")):
            t.tag = qn("w:delText")
            t.set(XML_SPACE, "preserve")
        deletion.append(r)

    if replacement:
        insertion = _revision("w:ins", ids, author, stamp)
        new_run = OxmlElement("w:r")
        if template_rpr is not None:
            new_run.append(copy.deepcopy(template_rpr))
        t = OxmlElement("w:t")
        t.set(XML_SPACE, "preserve")
        t.text = replacement
        new_run.append(t)
        insertion.append(new_run)
        deletion.addnext(insertion)
    return None


def apply_redlines(source: bytes, findings: list[Finding], author: str = "Contract Review Assistant",
                   date: str | None = None) -> tuple[bytes, list[Result]]:
    """Locate every finding, write the ones that are safe, return (docx bytes, per-finding results).
    `date` (ISO 8601) stamps the revisions; it defaults to now."""
    document = docx.Document(io.BytesIO(source))
    paragraphs = read_paragraphs(document)
    stamp = date or datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    ids = _Ids(document.element.body)

    results: dict[str, Result] = {}
    located: list[tuple[Finding, Match]] = []
    for f in findings:
        m = locate(f.quote, paragraphs, f.clause)
        if m.status is MatchStatus.FOUND:
            located.append((f, m))
        else:
            results[f.id] = Result(f.id, m.status.value, m.method, note=m.note, replacement=f.replacement)

    # Refuse overlapping edits rather than merging them: the finding listed first keeps its place.
    accepted: list[tuple[Finding, Match]] = []
    for f, m in located:
        clash = next((g for g, n in accepted if n.paragraph.index == m.paragraph.index
                      and m.start < n.end and n.start < m.end), None)
        if clash:
            results[f.id] = Result(f.id, "conflict", m.method, m.paragraph.index, m.start, m.matched_text,
                                   f.replacement, note=f"overlaps finding {clash.id}")
            continue
        accepted.append((f, m))

    # Right to left within each paragraph keeps the remaining offsets valid.
    for f, m in sorted(accepted, key=lambda fm: (fm[1].paragraph.index, -fm[1].start)):
        error = _apply_one(m.paragraph, m.start, m.end, f.replacement, ids, author, stamp)
        status = "unsupported" if error else "applied"
        results[f.id] = Result(f.id, status, m.method, m.paragraph.index, m.start, m.matched_text,
                               f.replacement, m.score if m.method == "fuzzy" else None, error or "")

    out = io.BytesIO()
    document.save(out)
    return out.getvalue(), [results[f.id] for f in findings]
