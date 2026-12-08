"""Check that the Arabic and English versions of a contract say the same thing.

Bilingual contracts are common in Egypt and the Gulf, and the two versions
drift: the English says 30 days and the Arabic says ninety, the fee in digits
is not the fee in words. Usually one language prevails in a dispute, so a
mismatch nobody noticed can decide the case.

For every clause that exists in both languages, this extracts each duration,
percentage and amount of money from both sides (see `numbers.py`) and compares
them. It also checks each side against itself, where an amount is written in
digits and again in words. Every problem becomes a Word comment on the clause,
in the language of the side it sits on, and the contract text is left exactly
as it was.

Clauses are paired deterministically: rows of a two-column table (English in
one cell, Arabic in the other), or else clause headings with the same number
("Clause 3" and "البند الثالث").

    python -m redline.bilingual contract.docx -o checked.docx --report report.json
"""
from __future__ import annotations

import argparse
import io
import json
import sys
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path

import docx
from docx.document import Document
from docx.oxml import OxmlElement
from docx.text.paragraph import Paragraph as DocxParagraph

from .document import clause_number_of_heading
from .numbers import Fact, extract, is_arabic, words_vs_digits

KIND_EN = {"duration": "period", "percent": "percentage", "money": "amount"}
KIND_AR = {"duration": "المدة", "percent": "النسبة", "money": "المبلغ"}
UNIT_AR = {"day": "يوم", "business_day": "يوم عمل", "week": "أسبوع", "month": "شهر", "year": "سنة",
           "%": "%", "USD": "دولار", "EGP": "جنيه", "EUR": "يورو", "SAR": "ريال"}


@dataclass
class ClausePair:
    label: str
    english: list[DocxParagraph]
    arabic: list[DocxParagraph]

    @property
    def english_text(self) -> str:
        return "\n".join(p.text for p in self.english)

    @property
    def arabic_text(self) -> str:
        return "\n".join(p.text for p in self.arabic)


@dataclass
class Issue:
    clause: str
    type: str                       # mismatch | words_vs_digits
    kind: str                       # duration | percent | money
    english: list[str] = field(default_factory=list)   # values in the English text
    arabic: list[str] = field(default_factory=list)    # values in the Arabic text
    side: str = "both"              # for words_vs_digits: english | arabic
    english_ar: list[str] = field(default_factory=list, repr=False)  # same values, written for the Arabic comment
    arabic_en: list[str] = field(default_factory=list, repr=False)   # same values, written for the English comment

    def message_en(self) -> str:
        if self.type == "words_vs_digits":
            values = self.english if self.side == "english" else self.arabic_en
            return (f"The {KIND_EN[self.kind]} in digits and the {KIND_EN[self.kind]} in words disagree "
                    f"in the {self.side.title()} text: {' vs '.join(values)}.")
        return (f"The {KIND_EN[self.kind]} differs between the two versions. English: "
                f"{', '.join(self.english) or 'none'}. Arabic: {', '.join(self.arabic_en) or 'none'}.")

    def message_ar(self) -> str:
        if self.type == "words_vs_digits":
            values = self.arabic if self.side == "arabic" else self.english_ar
            return f"{KIND_AR[self.kind]} بالأرقام لا يطابق {KIND_AR[self.kind]} بالحروف: {' مقابل '.join(values)}."
        return (f"{KIND_AR[self.kind]} مختلفة بين النسختين. النص الإنجليزي: {'، '.join(self.english_ar) or 'لا يوجد'}. "
                f"النص العربي: {'، '.join(self.arabic) or 'لا يوجد'}.")


@dataclass
class ClauseResult:
    label: str
    english_text: str
    arabic_text: str
    english_facts: list[Fact]
    arabic_facts: list[Fact]
    issues: list[Issue]


@dataclass
class BilingualReport:
    pairs_checked: int
    issues: list[Issue]
    text_unchanged: bool = True
    clauses: list[ClauseResult] = field(default_factory=list, repr=False)

    @property
    def ok(self) -> bool:
        return not self.issues


_AR_PLURAL = {"day": ("أيام", "يوماً"), "business_day": ("أيام عمل", "يوم عمل"), "week": ("أسابيع", "أسبوعاً"),
              "month": ("أشهر", "شهراً"), "year": ("سنوات", "سنة")}
_AR_DUAL = {"day": "يومان", "week": "أسبوعان", "month": "شهران", "year": "سنتان"}


def _ar_fact(f: Fact) -> str:
    v = int(f.value) if f.value == int(f.value) else f.value
    if f.kind == "money":
        return f"{v:,} {UNIT_AR[f.unit]}"
    if f.kind == "percent":
        return f"{v}%"
    if v == 2 and f.unit in _AR_DUAL:
        return _AR_DUAL[f.unit]
    plural, accusative = _AR_PLURAL[f.unit]
    noun = plural if isinstance(v, int) and 3 <= v <= 10 else accusative if isinstance(v, int) and v > 10 \
        else UNIT_AR[f.unit]
    return f"{v} {noun}"


# ------------------------------------------------------------------ pairing --

def pair_clauses(document: Document) -> list[ClausePair]:
    pairs: list[ClausePair] = []
    for table in document.tables:
        for row in table.rows:
            cells = []
            for cell in row.cells:
                if cell._tc not in [c._tc for c in cells]:       # merged cells repeat
                    cells.append(cell)
            en = [c for c in cells if c.text.strip() and not is_arabic(c.text)]
            ar = [c for c in cells if c.text.strip() and is_arabic(c.text)]
            if len(en) == 1 and len(ar) == 1:
                label = en[0].text.strip().splitlines()[0][:60]
                pairs.append(ClausePair(label, list(en[0].paragraphs), list(ar[0].paragraphs)))
    if pairs:
        return pairs

    by_clause: dict[tuple[bool, int], list[DocxParagraph]] = defaultdict(list)
    current = {True: None, False: None}
    labels: dict[int, str] = {}
    for p in document.paragraphs:
        if not p.text.strip():
            continue
        arabic = is_arabic(p.text)
        number = clause_number_of_heading(p.text)
        if number is not None:
            current[arabic] = number
            if not arabic:
                labels[number] = p.text.strip()[:60]
        if current[arabic] is not None:
            by_clause[(arabic, current[arabic])].append(p)
    numbers = sorted({n for (_, n) in by_clause})
    return [ClausePair(labels.get(n, f"Clause {n}"), by_clause[(False, n)], by_clause[(True, n)])
            for n in numbers if (False, n) in by_clause and (True, n) in by_clause]


# ---------------------------------------------------------------- comparing --

def compare_pair(pair: ClausePair) -> list[Issue]:
    en_facts, ar_facts = extract(pair.english_text), extract(pair.arabic_text)
    issues: list[Issue] = []
    for side, facts in (("english", en_facts), ("arabic", ar_facts)):
        for a, b in words_vs_digits(facts):
            en, ar = [str(a), str(b)], [_ar_fact(a), _ar_fact(b)]
            issues.append(Issue(pair.label, "words_vs_digits", a.kind, side=side,
                                english=en if side == "english" else [], arabic=ar if side == "arabic" else [],
                                english_ar=ar if side == "english" else [], arabic_en=en if side == "arabic" else []))
    for kind in ("duration", "percent", "money"):
        en = dict(sorted((f.key, f) for f in en_facts if f.kind == kind))
        ar = dict(sorted((f.key, f) for f in ar_facts if f.kind == kind))
        if set(en) != set(ar):
            issues.append(Issue(pair.label, "mismatch", kind,
                                english=[str(f) for f in en.values()], arabic=[_ar_fact(f) for f in ar.values()],
                                english_ar=[_ar_fact(f) for f in en.values()],
                                arabic_en=[str(f) for f in ar.values()]))
    return issues


def _visible_text(document: Document) -> list[str]:
    from docx.oxml.ns import qn
    return ["".join(t.text or "" for t in p.iter(qn("w:t"))) for p in document.element.body.iter(qn("w:p"))]


def _comment(document: Document, paragraphs: list[DocxParagraph], text: str, author: str,
             rtl: bool = False) -> None:
    runs = [r for p in paragraphs for r in p.runs if r.text]
    if not runs:
        return
    # A comment must start and end in the same paragraph's run sequence; anchor on the
    # paragraph that holds most of the clause.
    para = max(paragraphs, key=lambda p: len(p.text))
    anchor = [r for r in para.runs if r.text] or runs
    comment = document.add_comment(anchor, text=text, author=author, initials="CR")
    if rtl:
        for p in comment.paragraphs:
            p._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
            for r in p.runs:
                r._r.get_or_add_rPr().append(OxmlElement("w:rtl"))


def check(source: bytes, author: str = "Contract Review Assistant") -> tuple[bytes, BilingualReport]:
    document = docx.Document(io.BytesIO(source))
    before = _visible_text(document)
    pairs = pair_clauses(document)
    issues: list[Issue] = []
    clauses: list[ClauseResult] = []
    for pair in pairs:
        found = compare_pair(pair)
        issues.extend(found)
        clauses.append(ClauseResult(pair.label, pair.english_text, pair.arabic_text,
                                    extract(pair.english_text), extract(pair.arabic_text), found))
        for issue in found:
            if issue.type == "mismatch" or issue.side == "english":
                _comment(document, pair.english, issue.message_en(), author)
            if issue.type == "mismatch" or issue.side == "arabic":
                _comment(document, pair.arabic, issue.message_ar(), author, rtl=True)
    out = io.BytesIO()
    document.save(out)
    data = out.getvalue()
    unchanged = _visible_text(docx.Document(io.BytesIO(data))) == before
    return data, BilingualReport(len(pairs), issues, unchanged, clauses)


# --------------------------------------------------------------------- CLI --

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="redline.bilingual",
                                 description="Find where the Arabic and English versions of a contract disagree.")
    ap.add_argument("contract", type=Path)
    ap.add_argument("-o", "--output", type=Path, help="write a copy with a Word comment on every problem")
    ap.add_argument("--report", type=Path, help="write the findings as JSON")
    ap.add_argument("--html", type=Path, help="write a side-by-side HTML report")
    args = ap.parse_args(argv)

    data, report = check(args.contract.read_bytes())
    print(f"{report.pairs_checked} clauses compared, {len(report.issues)} problems found\n")
    for i in report.issues:
        if i.type == "mismatch":
            print(f" ✘ {i.clause:<18} {KIND_EN[i.kind]:<9} English: {', '.join(i.english) or '-':<14} "
                  f"Arabic: {', '.join(i.arabic_en) or '-'}")
        else:
            values = i.english if i.side == "english" else i.arabic_en
            print(f" ✘ {i.clause:<18} {KIND_EN[i.kind]:<9} {i.side.title()} digits say {values[0]}, words say {values[1]}")
    if args.report:
        args.report.write_text(json.dumps({"pairs_checked": report.pairs_checked,
                                           "text_unchanged": report.text_unchanged,
                                           "issues": [asdict(i) for i in report.issues]},
                                          ensure_ascii=False, indent=2), encoding="utf-8")
    if args.html:
        from .report_html import render
        args.html.write_text(render(report, title=args.contract.name), encoding="utf-8")
        print(f"Wrote {args.html}")
    if not report.text_unchanged:
        print("\nContract text changed while adding comments; nothing written.", file=sys.stderr)
        return 1
    if args.output:
        args.output.write_bytes(data)
        print(f"\nWrote {args.output}")
    return 0 if report.ok else 3


if __name__ == "__main__":
    sys.exit(main())
