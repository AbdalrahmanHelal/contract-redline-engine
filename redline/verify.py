"""Check the finished file, not the plan that produced it.

"The write call did not raise" is not evidence that a redline is right. After
writing, we reopen the output bytes and prove four things:

  1. it is a valid .docx      the ZIP opens and every part parses as XML
  2. revision ids are unique   duplicate w:id values corrupt Word's review pane
  3. reject-all == source      rejecting every change gives back the original
                               text exactly, so nothing outside the edits moved
  4. accept-all == intended    accepting every change gives exactly the source
                               with each applied replacement, and nothing else

Checks 3 and 4 compare whole paragraphs, so a stray character, a lost space or
an edit landing in the wrong place fails loudly.
"""
from __future__ import annotations

import io
import zipfile
from collections import Counter
from dataclasses import dataclass, field

import docx
from docx.oxml.ns import qn
from lxml import etree

from .writer import Result


@dataclass
class VerificationReport:
    ok: bool
    checks: dict[str, bool] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)


def _inside(el, tag) -> bool:
    parent = el.getparent()
    while parent is not None:
        if parent.tag == tag:
            return True
        parent = parent.getparent()
    return False


def _views(body) -> tuple[list[str], list[str]]:
    """(accepted_texts, rejected_texts), one entry per <w:p> in document order."""
    accepted, rejected = [], []
    for p in body.iter(qn("w:p")):
        acc, rej = [], []
        for el in p.iter(qn("w:t"), qn("w:delText")):
            if el.tag == qn("w:delText"):
                rej.append(el.text or "")
            elif _inside(el, qn("w:ins")):
                acc.append(el.text or "")
            else:
                acc.append(el.text or "")
                rej.append(el.text or "")
        accepted.append("".join(acc))
        rejected.append("".join(rej))
    return accepted, rejected


def verify(source: bytes, output: bytes, results: list[Result]) -> VerificationReport:
    report = VerificationReport(ok=True)

    def check(name: str, passed: bool, problem: str = "") -> None:
        report.checks[name] = passed
        if not passed:
            report.ok = False
            report.problems.append(problem or name)

    # 1. valid package
    try:
        with zipfile.ZipFile(io.BytesIO(output)) as z:
            bad = z.testzip()
            for name in z.namelist():
                if name.endswith(".xml") or name.endswith(".rels"):
                    etree.fromstring(z.read(name))
        out_doc = docx.Document(io.BytesIO(output))
        check("valid_docx", bad is None, f"corrupt ZIP member: {bad}")
    except Exception as exc:  # noqa: BLE001 — any failure here means the file is unusable
        check("valid_docx", False, f"output is not a valid .docx: {exc}")
        return report

    src_doc = docx.Document(io.BytesIO(source))
    out_body, src_body = out_doc.element.body, src_doc.element.body

    # 2. unique revision ids
    ids = [el.get(qn("w:id")) for el in out_body.iter(qn("w:ins"), qn("w:del"))]
    dupes = [i for i, n in Counter(ids).items() if n > 1]
    check("unique_revision_ids", not dupes, f"duplicate revision ids: {dupes}")

    src_accepted, _ = _views(src_body)
    out_accepted, out_rejected = _views(out_body)
    if len(src_accepted) != len(out_accepted):
        check("paragraph_count", False, f"paragraph count changed {len(src_accepted)} -> {len(out_accepted)}")
        return report

    # 3. rejecting every change restores the source exactly
    moved = [i for i, (a, b) in enumerate(zip(src_accepted, out_rejected)) if a != b]
    check("reject_all_equals_source", not moved, f"paragraphs changed outside tracked edits: {moved}")

    # 4. accepting every change gives exactly the intended text
    expected = list(src_accepted)
    applied = sorted((r for r in results if r.status == "applied"), key=lambda r: (r.paragraph, -r.start))
    for r in applied:
        i, pos = r.paragraph, r.start
        if expected[i][pos:pos + len(r.matched_text)] != r.matched_text:
            check("offsets_consistent", False, f"finding {r.id}: reported match not at its offset")
            continue
        expected[i] = expected[i][:pos] + r.replacement + expected[i][pos + len(r.matched_text):]
    wrong = [i for i, (a, b) in enumerate(zip(expected, out_accepted)) if a != b]
    check("accept_all_equals_intended", not wrong, f"accepted text differs from intended in paragraphs {wrong}")

    # every applied edit must have left markup behind
    n_applied = len(applied)
    n_del = sum(1 for _ in out_body.iter(qn("w:del"))) - sum(1 for _ in src_body.iter(qn("w:del")))
    check("markup_present", n_del == n_applied, f"{n_applied} edits applied but {n_del} deletions written")
    return report
