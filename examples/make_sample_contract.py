"""Build a small bilingual supply agreement between two invented companies.

Everything here is fictional. The file is shaped to exercise the hard cases:
formatting that splits a phrase across runs, curly quotes, a phrase that
appears in two clauses, and Arabic text with diacritics and tatweel.
"""
from __future__ import annotations

import sys
from pathlib import Path

import docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt


def _rtl(paragraph) -> None:
    ppr = paragraph._p.get_or_add_pPr()
    ppr.append(OxmlElement("w:bidi"))
    for run in paragraph.runs:
        rpr = run._r.get_or_add_rPr()
        if run.bold:
            rpr.append(OxmlElement("w:bCs"))   # bold for complex scripts
        rpr.append(OxmlElement("w:rtl"))
        fonts = OxmlElement("w:rFonts")
        fonts.set(qn("w:cs"), "Arial")
        rpr.insert(0, fonts)


def heading(doc, text, rtl=False):
    p = doc.add_paragraph()
    r = p.add_run(text)
    r.bold = True
    r.font.size = Pt(12)
    if rtl:
        _rtl(p)
    return p


def para(doc, *parts, rtl=False):
    """parts: plain strings, or (text, {"bold": True, ...}) tuples, one run each."""
    p = doc.add_paragraph()
    for part in parts:
        text, style = (part, {}) if isinstance(part, str) else part
        run = p.add_run(text)
        run.bold = style.get("bold")
        run.italic = style.get("italic")
    if rtl:
        _rtl(p)
    return p


def build(path: Path) -> Path:
    doc = docx.Document()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)

    t = doc.add_paragraph()
    r = t.add_run("SOFTWARE SUPPLY AGREEMENT")
    r.bold = True
    r.font.size = Pt(16)

    heading(doc, "Clause 1 – Parties")
    para(doc, "This Agreement is made between ", ("Nile Delta Trading LLC", {"bold": True}),
         " (the “Client”) and ", ("Orion Software Services S.A.E.", {"bold": True}), " (the “Supplier”).")

    heading(doc, "Clause 2 – Services")
    para(doc, "The Supplier shall provide the inventory management platform described in Schedule A, "
              "including hosting, support and quarterly updates.")

    heading(doc, "Clause 3 – Payment")
    para(doc, "The Client shall pay each undisputed invoice within ", ("ninety (90)", {"bold": True}),
         " days of receipt.")
    para(doc, "All amounts are exclusive of value added tax.")

    heading(doc, "Clause 4 – Liability")
    para(doc, "The Supplier’s total liability under this Agreement shall not exceed ",
         ("ten percent (10%)", {"italic": True}), " of the fees paid in the preceding twelve months.")

    heading(doc, "Clause 5 – Termination")
    para(doc, "The Supplier may terminate this Agreement for convenience on thirty (30) days’ written notice.")

    heading(doc, "Clause 6 – Notices and Governing Law")
    para(doc, "Each party shall respond to a written notice within thirty (30) days.")
    para(doc, "This Agreement is governed by the laws of England and Wales.")

    heading(doc, "البند السابع – السداد", rtl=True)
    para(doc, "يلتزم العميل بسداد قيمة كل فاتورة غير متنازع عليها خلال تسعين يومـاً من تاريخ استلامها.", rtl=True)

    heading(doc, "البند الثامن – الاختصاص", rtl=True)
    para(doc, "تَختصُّ المحاكمُ الاقتصاديةُ بالقاهرة بنظر أي نزاع ينشأ عن هذا العقد.", rtl=True)

    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)
    return path


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name("sample_contract.docx"))
    print("wrote", build(out))
