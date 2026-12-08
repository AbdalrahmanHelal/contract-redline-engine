"""Build a fictional archive of contracts the client's lawyers already negotiated.

Each contract is drafted by a (made-up) supplier and then redlined by the
client's legal team, through the same engine as everything else, with the
revision dated when it happened. The team's habits are consistent on some
points and not on others, on purpose:

  consistent   payment within 30 days at most; liability cap at least 100%;
               Egyptian law; termination for convenience for either party;
               the Arabic payment clause is fixed the same way as the English
  mixed        the notice period went 30 -> 60 twice and 60 -> 30 once, so a
               playbook must not claim a position on it
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

import docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from redline.writer import Finding, apply_redlines  # noqa: E402

CLIENT = "Nile Delta Trading LLC"
LEGAL = "Nile Delta Legal"

#  date, agreement, supplier, payment, liability, law, one-sided termination, notice (before, after), Arabic payment
ARCHIVE = [
    ("2024-03-12", "Software Supply Agreement", "Cedar Logistics Systems", "sixty (60) days", "ten percent (10%)",
     "laws of England and Wales", True, ("thirty (30) days", "sixty (60) days"), "ستين يوماً"),
    ("2024-07-02", "Maintenance Agreement", "Blue Harbor Technologies", "ninety (90) days", "twenty-five percent (25%)",
     "laws of the State of New York", True, None, None),
    ("2024-11-19", "Hosting Services Agreement", "Atlas Cloud Partners", "forty-five (45) days", "fifty percent (50%)",
     "laws of England and Wales", False, ("sixty (60) days", "thirty (30) days"), "خمسة وأربعين يوماً"),
    ("2025-02-08", "Software Supply Agreement", "Meridian Data Works", "ninety (90) days", "ten percent (10%)",
     "laws of Singapore", True, None, "تسعين يوماً"),
    ("2025-06-23", "Implementation Agreement", "Sahara Code House", "thirty (30) days", "twenty percent (20%)",
     "laws of the Arab Republic of Egypt", True, ("thirty (30) days", "sixty (60) days"), None),
    ("2025-10-14", "Support Services Agreement", "Pyramid Grid Solutions", "sixty (60) days", "one hundred percent (100%)",
     "laws of the State of New York", False, None, "ستين يوماً"),
]


def _rtl(p) -> None:
    p._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
    for run in p.runs:
        run._r.get_or_add_rPr().append(OxmlElement("w:rtl"))


def _draft(date, agreement, supplier, payment, liability, law, one_sided, notice, ar_payment) -> bytes:
    doc = docx.Document()
    doc.styles["Normal"].font.size = Pt(11)
    doc.core_properties.title = f"{agreement} – {supplier}"
    t = doc.add_paragraph().add_run(agreement.upper())
    t.bold = True

    def clause(n, title, text):
        doc.add_paragraph().add_run(f"Clause {n} – {title}").bold = True
        doc.add_paragraph(text)

    clause(1, "Parties", f"This Agreement is made between {CLIENT} (the “Client”) and {supplier} (the “Supplier”).")
    clause(2, "Payment", f"The Client shall pay each undisputed invoice within {payment} of receipt.")
    clause(3, "Liability", f"The Supplier’s total liability under this Agreement shall not exceed {liability} "
                           "of the fees paid in the preceding twelve months.")
    who = "The Supplier may terminate" if one_sided else "Either party may terminate"
    clause(4, "Termination", f"{who} this Agreement for convenience on written notice.")
    clause(5, "Notices", f"Each party shall respond to a written notice within {notice[0] if notice else 'thirty (30) days'}.")
    clause(6, "Governing Law", f"This Agreement is governed by the {law}.")
    if ar_payment:
        h = doc.add_paragraph()
        h.add_run("البند السابع – السداد").bold = True
        _rtl(h)
        _rtl(doc.add_paragraph(f"يلتزم العميل بسداد قيمة كل فاتورة غير متنازع عليها خلال {ar_payment} من تاريخ استلامها."))
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _redline(date, agreement, supplier, payment, liability, law, one_sided, notice, ar_payment) -> list[Finding]:
    edits = []
    if payment != "thirty (30) days":
        edits.append(Finding("pay", payment, "thirty (30) days", clause=2))
    if liability != "one hundred percent (100%)":
        edits.append(Finding("cap", liability, "one hundred percent (100%)", clause=3))
    if one_sided:
        edits.append(Finding("term", "The Supplier may terminate", "Either party may terminate", clause=4))
    if notice:
        edits.append(Finding("notice", notice[0], notice[1], clause=5))
    if law != "laws of the Arab Republic of Egypt":
        edits.append(Finding("law", law, "laws of the Arab Republic of Egypt", clause=6))
    if ar_payment:
        edits.append(Finding("pay_ar", ar_payment, "ثلاثين يوماً", clause=7))
    return edits


def build(folder: Path) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for row in ARCHIVE:
        draft = _draft(*row)
        redlined, results = apply_redlines(draft, _redline(*row), author=LEGAL, date=f"{row[0]}T10:00:00Z")
        assert all(r.status == "applied" for r in results), results
        path = folder / f"{row[0]} {row[1]} - {row[2]}.docx"
        path.write_bytes(redlined)
        paths.append(path)
    return paths


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name("archive"))
    for p in build(out):
        print("wrote", p)
