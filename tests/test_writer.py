import io

import docx
from docx.oxml.ns import qn

from redline.verify import verify
from redline.writer import Finding, apply_redlines

from conftest import make_docx

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _body(data: bytes):
    return docx.Document(io.BytesIO(data)).element.body


def _ok(src, out, results):
    report = verify(src, out, results)
    assert report.ok, report.problems
    return report


def test_mid_run_edit_only_touches_matched_characters():
    src = make_docx(["Pay within ninety days of receipt."])
    out, res = apply_redlines(src, [Finding("A", "ninety", "thirty")])
    assert res[0].status == "applied"
    _ok(src, out, res)
    body = _body(out)
    assert [t.text for t in body.iter(qn("w:delText"))] == ["ninety"]
    assert [t.text for ins in body.iter(qn("w:ins")) for t in ins.iter(qn("w:t"))] == ["thirty"]


def test_edit_spanning_bold_and_plain_runs_keeps_formatting():
    src = make_docx(["Pay within ", ("ninety (90)", {"bold": True}), " days of receipt."])
    out, res = apply_redlines(src, [Finding("A", "ninety (90) days", "thirty (30) days")])
    _ok(src, out, res)
    body = _body(out)
    deleted = [r for d in body.iter(qn("w:del")) for r in d.iter(qn("w:r"))]
    assert len(deleted) == 2                                  # bold part + plain part
    assert deleted[0].find(f"{W}rPr/{W}b") is not None
    inserted = next(body.iter(qn("w:ins"))).find(qn("w:r"))
    assert inserted.find(f"{W}rPr/{W}b") is not None          # copies the first deleted run


def test_arabic_insertion_keeps_right_to_left(contract_bytes):
    out, res = apply_redlines(contract_bytes, [Finding("A", "خلال تسعين يوما", "خلال ثلاثين يوماً", clause=7)])
    _ok(contract_bytes, out, res)
    inserted = next(_body(out).iter(qn("w:ins"))).find(qn("w:r"))
    assert inserted.find(f"{W}rPr/{W}rtl") is not None


def test_pure_deletion_writes_no_insertion():
    src = make_docx(["Keep this. Remove this sentence. Keep that."])
    out, res = apply_redlines(src, [Finding("A", " Remove this sentence.", "")])
    _ok(src, out, res)
    body = _body(out)
    assert len(list(body.iter(qn("w:del")))) == 1 and not list(body.iter(qn("w:ins")))


def test_two_edits_in_one_paragraph_and_unique_ids():
    src = make_docx(["Net 90, liability 10%, law of England."])
    out, res = apply_redlines(src, [Finding("A", "90", "30"), Finding("B", "10%", "100%"),
                                    Finding("C", "England", "Egypt")])
    assert [r.status for r in res] == ["applied"] * 3
    _ok(src, out, res)
    ids = [el.get(qn("w:id")) for el in _body(out).iter(qn("w:ins"), qn("w:del"))]
    assert len(ids) == 6 and len(set(ids)) == 6


def test_overlap_is_a_conflict_and_first_finding_wins():
    src = make_docx(["Pay within ninety days of receipt."])
    out, res = apply_redlines(src, [Finding("A", "ninety days", "thirty days"),
                                    Finding("B", "within ninety", "inside ninety")])
    assert [r.status for r in res] == ["applied", "conflict"]
    _ok(src, out, res)


def test_revision_ids_continue_after_existing_ones():
    src = make_docx(["First paragraph."], ["Second paragraph."])
    once, res1 = apply_redlines(src, [Finding("A", "First", "Opening")])
    twice, res2 = apply_redlines(once, [Finding("B", "Second", "Closing")])
    ids = [el.get(qn("w:id")) for el in _body(twice).iter(qn("w:ins"), qn("w:del"))]
    assert len(set(ids)) == len(ids) == 4


def test_paragraph_with_existing_revisions_is_left_alone():
    src = make_docx(["Already reviewed text."])
    once, _ = apply_redlines(src, [Finding("A", "reviewed", "checked")])
    _, res = apply_redlines(once, [Finding("B", "Already", "Previously")])
    assert res[0].status == "not_found"


def test_run_with_a_tab_is_not_edited_automatically():
    d = docx.Document()
    run = d.add_paragraph().add_run("Fee:")
    run.add_tab()
    run.add_text("1000")
    buf = io.BytesIO()
    d.save(buf)
    out, res = apply_redlines(buf.getvalue(), [Finding("A", "Fee:", "Price:")])
    assert res[0].status == "unsupported"
    assert not list(_body(out).iter(qn("w:del")))
