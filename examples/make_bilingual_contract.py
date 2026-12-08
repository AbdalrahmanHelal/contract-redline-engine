"""Build a fictional bilingual services agreement laid out the usual way:
a two-column table, English on the left and Arabic on the right.

Four problems are planted, the kind that slip through review:
  * the fee in Arabic digits is not the fee in Arabic words
  * the Arabic fee words also disagree with the English fee
  * the payment period is 30 days in English and ninety in Arabic
  * the term is two years in English and three in Arabic
The other clauses agree, written in different ways on purpose (digits, words,
Arabic-Indic digits, "business days" / "أيام عمل").
"""
from __future__ import annotations

import sys
from pathlib import Path

import docx
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

ROWS = [
    ("1. Parties",
     "This Agreement is made between Nile Delta Trading LLC (the “Client”) and Orion Software "
     "Services S.A.E. (the “Supplier”).",
     "١. الأطراف",
     "أُبرم هذا العقد بين شركة دلتا النيل للتجارة (\"العميل\") وشركة أوريون لخدمات البرمجيات (\"المورد\")."),
    ("2. Fees",
     "The Client shall pay the Supplier a fee of USD 150,000 (one hundred fifty thousand US dollars).",
     "٢. الأتعاب",
     "يلتزم العميل بأن يسدد للمورد أتعاباً قدرها 150,000 دولار أمريكي (فقط مائة ألف دولار أمريكي لا غير)."),
    ("3. Payment",
     "Each undisputed invoice shall be paid within thirty (30) days of receipt.",
     "٣. السداد",
     "تُسدد كل فاتورة غير متنازع عليها خلال تسعين يوماً من تاريخ استلامها."),
    ("4. Late payment",
     "Late amounts bear interest at five percent (5%) per annum.",
     "٤. التأخير في السداد",
     "تستحق على المبالغ المتأخرة فائدة بواقع خمسة بالمائة (٥٪) سنوياً."),
    ("5. Liability",
     "The Supplier's total liability shall not exceed one hundred percent (100%) of the fees paid "
     "in the twelve (12) months before the claim.",
     "٥. المسؤولية",
     "لا تتجاوز المسؤولية الإجمالية للمورد مائة بالمائة (100%) من الأتعاب المسددة خلال مدة اثني عشر "
     "شهراً سابقة على المطالبة."),
    ("6. Term",
     "This Agreement has a term of two (2) years from the Effective Date.",
     "٦. المدة",
     "مدة هذا العقد ثلاث سنوات تبدأ من تاريخ السريان."),
    ("7. Delivery",
     "The Supplier shall deliver each release within ten (10) business days of approval.",
     "٧. التسليم",
     "يلتزم المورد بتسليم كل إصدار خلال عشرة (١٠) أيام عمل من تاريخ الاعتماد."),
    ("8. Termination",
     "Either party may terminate this Agreement on sixty (60) days' written notice.",
     "٨. الإنهاء",
     "يجوز لأي من الطرفين إنهاء هذا العقد بموجب إخطار كتابي مدته ستون يوماً."),
    ("9. Governing law",
     "This Agreement is governed by the laws of the Arab Republic of Egypt. The Arabic version "
     "prevails in case of conflict.",
     "٩. القانون الواجب التطبيق",
     "يخضع هذا العقد لقوانين جمهورية مصر العربية، ويُعتد بالنص العربي عند التعارض."),
]


def _rtl_paragraph(p) -> None:
    p._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
    for run in p.runs:
        rpr = run._r.get_or_add_rPr()
        fonts = OxmlElement("w:rFonts")
        fonts.set(qn("w:cs"), "Arial")
        rpr.insert(0, fonts)
        if run.bold:
            rpr.append(OxmlElement("w:bCs"))
        rpr.append(OxmlElement("w:rtl"))


def _fill(cell, heading: str, body: str, rtl: bool) -> None:
    head = cell.paragraphs[0]
    r = head.add_run(heading)
    r.bold = True
    text = cell.add_paragraph()
    text.add_run(body)
    if rtl:
        _rtl_paragraph(head)
        _rtl_paragraph(text)


def build(path: Path) -> Path:
    doc = docx.Document()
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    title = doc.add_paragraph()
    tr = title.add_run("SERVICES AGREEMENT  ·  عقد تقديم خدمات")
    tr.bold = True
    tr.font.size = Pt(15)

    table = doc.add_table(rows=0, cols=2)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for en_head, en_body, ar_head, ar_body in ROWS:
        cells = table.add_row().cells
        _fill(cells[0], en_head, en_body, rtl=False)
        _fill(cells[1], ar_head, ar_body, rtl=True)
        for c in cells:
            c.width = Cm(8.2)

    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)
    return path


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name("bilingual_contract.docx"))
    print("wrote", build(out))
