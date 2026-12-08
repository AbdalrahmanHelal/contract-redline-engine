import io
import json

import docx
import pytest
from docx.oxml.ns import qn

from examples.make_bilingual_contract import build
from redline.bilingual import check, main
from redline.report_html import render


@pytest.fixture(scope="module")
def bilingual(tmp_path_factory) -> bytes:
    return build(tmp_path_factory.mktemp("b") / "bilingual.docx").read_bytes()


def test_finds_exactly_the_planted_problems(bilingual):
    _, report = check(bilingual)
    assert report.pairs_checked == 9
    found = {(i.clause, i.type, i.kind) for i in report.issues}
    assert found == {
        ("2. Fees", "words_vs_digits", "money"),
        ("2. Fees", "mismatch", "money"),
        ("3. Payment", "mismatch", "duration"),
        ("6. Term", "mismatch", "duration"),
    }


def test_consistent_clauses_written_differently_pass(bilingual):
    _, report = check(bilingual)
    clean = {c.label for c in report.clauses if not c.issues}
    assert {"4. Late payment", "5. Liability", "7. Delivery", "8. Termination"} <= clean


def test_comments_added_and_text_untouched(bilingual):
    out, report = check(bilingual)
    assert report.text_unchanged
    comments = docx.Document(io.BytesIO(out)).comments
    texts = [c.text for c in comments]
    assert len(texts) == 7                     # 3 mismatches x 2 sides + 1 words-vs-digits on the Arabic side
    assert any("30 days" in t and "90 days" in t for t in texts)
    assert any("30 يوماً" in t and "90 يوماً" in t for t in texts)


def test_arabic_comments_are_right_to_left(bilingual):
    out, _ = check(bilingual)
    for c in docx.Document(io.BytesIO(out)).comments:
        if any("؀" <= ch <= "ۿ" for ch in c.text):
            assert c.paragraphs[0]._p.find(f"{qn('w:pPr')}/{qn('w:bidi')}") is not None


def test_pairs_by_clause_headings_when_there_is_no_table():
    d = docx.Document()
    for line in ["Clause 1 – Payment", "Pay within 30 days.", "Clause 2 – Term", "Term of 1 year.",
                 "البند الأول – السداد", "السداد خلال ستين يوماً.", "البند الثاني – المدة", "مدة العقد سنة واحدة."]:
        d.add_paragraph(line)
    buf = io.BytesIO()
    d.save(buf)
    _, report = check(buf.getvalue())
    assert report.pairs_checked == 2
    assert [(i.clause, i.kind) for i in report.issues] == [("Clause 1 – Payment", "duration")]


def test_html_report_highlights_both_sides(bilingual):
    _, report = check(bilingual)
    html = render(report, "bilingual.docx")
    assert html.count('class="pill bad"') == 3 and html.count('class="pill ok"') == 6
    assert '<mark class="bad">تسعين يوماً</mark>' in html
    assert '<mark class="bad">thirty (30) days</mark>' in html


def test_cli_writes_outputs_and_signals_problems(tmp_path, bilingual):
    src = tmp_path / "c.docx"
    src.write_bytes(bilingual)
    code = main([str(src), "-o", str(tmp_path / "out.docx"), "--report", str(tmp_path / "r.json"),
                 "--html", str(tmp_path / "r.html")])
    assert code == 3
    assert json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))["text_unchanged"] is True
    assert (tmp_path / "out.docx").exists() and (tmp_path / "r.html").exists()
