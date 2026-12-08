"""Learn a negotiation playbook from contracts your lawyers already redlined,
then apply it to a new contract, with a precedent behind every edit.

Writing a review playbook by hand takes weeks, and it already exists: it is in
the tracked changes of every contract the legal team has negotiated. This
module reads those changes and keeps only the positions the team took
consistently:

  * limits     a period, percentage or amount always moved the same way to the
               same value ("payment within 30 days at most", "liability cap at
               least 100%")
  * wording    the same words always replaced the same way ("The Supplier may
               terminate" -> "Either party may terminate")

A position the team took both ways is reported and not learned. Every rule
keeps its precedents (contract, date, clause, exact words before and after),
so each edit it proposes on a new contract is shown to the lawyer with the
past contracts where the same edit was made. Nothing in a rule is invented:
it is all read from tracked changes that exist in the archive.

    python -m redline.playbook learn examples/archive -o playbook.json
    python -m redline.playbook apply playbook.json contract.docx -o reviewed.docx
"""
from __future__ import annotations

import argparse
import io
import json
import sys
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path

import docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from .bilingual import _ar_fact
from .document import clause_number_of_heading, read_paragraphs
from .matcher import MatchStatus, locate
from .normalize import normalize
from .numbers import extract, is_arabic
from .verify import verify
from .writer import Finding, apply_redlines

MIN_CONTRACTS = 2        # a position must show up in at least this many contracts

# Clause topics, recognised from headings in either language (normalised spelling).
# Order matters: the first topic whose keyword appears in a heading wins.
TOPICS = [
    ("governing_law", "governing law", "القانون الواجب", ("governing law", "applicable law", "jurisdiction",
                                                          "القانون", "الاختصاص")),
    ("termination", "termination", "الإنهاء", ("terminat", "الانهاء", "الفسخ")),
    ("payment", "payment period", "مدة السداد", ("payment", "invoice", "السداد", "الدفع")),
    ("liability", "liability cap", "حد المسؤولية", ("liabilit", "المسؤوليه", "المسؤولية", "المسئولية")),
    ("notices", "notice period", "مدة الإخطار", ("notice", "الاخطار")),
    ("term", "contract term", "مدة العقد", ("term", "duration", "المده", "المدة")),
    ("fees", "fees", "الأتعاب", ("fee", "price", "الاتعاب", "المقابل")),
]
TOPIC_EN = {key: en for key, en, _, _ in TOPICS}
TOPIC_AR = {key: ar for key, _, ar, _ in TOPICS}


def topic_of(heading: str) -> str | None:
    text = normalize(heading)
    for key, _, _, keywords in TOPICS:
        if any(k in text for k in keywords):
            return key
    return None


# --------------------------------------------------------------- reading ----

@dataclass
class Precedent:
    contract: str
    date: str
    clause: str
    topic: str | None
    deleted: str
    inserted: str
    author: str

    @property
    def language(self) -> str:
        return "ar" if is_arabic(self.deleted + self.inserted) else "en"

    def cite(self) -> str:
        return f"{self.contract} ({self.date}), {self.clause}: “{self.deleted}” → “{self.inserted}”"


def _text(el, tags) -> str:
    return "".join(t.text or "" for t in el.iter(*[qn(t) for t in tags]))


def read_precedents(path: Path) -> list[Precedent]:
    """Every tracked replacement in one negotiated contract, with the clause it sits in."""
    document = docx.Document(str(path))
    title = document.core_properties.title or path.stem
    found: list[Precedent] = []
    heading = ""
    for p in document.element.body.iter(qn("w:p")):
        original = "".join(t.text or "" for t in p.iter(qn("w:t"), qn("w:delText"))
                           if not (t.tag == qn("w:t") and any(a.tag == qn("w:ins") for a in t.iterancestors())))
        if clause_number_of_heading(original) is not None:
            heading = original.strip()
            continue
        for child in p:
            if child.tag != qn("w:del"):
                continue
            nxt = child.getnext()
            inserted = _text(nxt, ["w:t"]) if nxt is not None and nxt.tag == qn("w:ins") else ""
            found.append(Precedent(title, (child.get(qn("w:date")) or "")[:10], heading, topic_of(heading),
                                   _text(child, ["w:delText"]), inserted, child.get(qn("w:author")) or ""))
    return found


# -------------------------------------------------------------- learning ----

@dataclass
class Rule:
    id: str
    topic: str
    type: str                                   # limit | wording
    statement: str                              # one line a lawyer can read
    statement_ar: str
    replacements: dict[str, str]                # language -> words to write
    precedents: list[Precedent]
    kind: str | None = None                     # limit rules
    unit: str | None = None
    direction: str | None = None                # max | min
    target: float | None = None
    replace_from: list[str] = field(default_factory=list)   # wording rules

    @property
    def contracts(self) -> int:
        return len({p.contract for p in self.precedents})


@dataclass
class Playbook:
    rules: list[Rule]
    not_learned: list[dict]
    contracts_read: int
    changes_read: int


def _most_common_by_language(precedents: list[Precedent]) -> dict[str, str]:
    out = {}
    for lang in ("en", "ar"):
        texts = [p.inserted for p in precedents if p.language == lang and p.inserted]
        if texts:
            out[lang] = Counter(texts).most_common(1)[0][0]
    return out


def learn(paths: list[Path]) -> Playbook:
    precedents = [p for path in sorted(paths) for p in read_precedents(path)]
    limits: dict[tuple, list[tuple[float, float, Precedent]]] = defaultdict(list)
    wordings: dict[tuple, list[Precedent]] = defaultdict(list)

    for p in precedents:
        if not p.topic:
            continue
        before, after = extract(p.deleted), extract(p.inserted)
        before_keys = {(f.kind, f.unit) for f in before}
        after_keys = {(f.kind, f.unit) for f in after}
        common = before_keys & after_keys
        if len(common) == 1:
            kind, unit = common.pop()
            b = {f.value for f in before if (f.kind, f.unit) == (kind, unit)}
            a = {f.value for f in after if (f.kind, f.unit) == (kind, unit)}
            if len(b) == 1 and len(a) == 1:
                limits[(p.topic, kind, unit)].append((b.pop(), a.pop(), p))
                continue
        if not before and p.inserted:
            wordings[(p.topic, normalize(p.inserted))].append(p)

    rules: list[Rule] = []
    not_learned: list[dict] = []
    for (topic, kind, unit), moves in sorted(limits.items()):
        contracts = {m[2].contract for m in moves}
        targets = {a for _, a, _ in moves}
        directions = {"max" if b > a else "min" for b, a, _ in moves}
        moves_text = ", ".join(f"{b:g}→{a:g}" for b, a, _ in moves)
        if len(contracts) < MIN_CONTRACTS:
            not_learned.append({"topic": topic, "reason": f"seen in only {len(contracts)} contract", "moves": moves_text})
            continue
        if len(targets) != 1 or len(directions) != 1:
            not_learned.append({"topic": topic, "reason": "the team moved it both ways", "moves": moves_text})
            continue
        target, direction = targets.pop(), directions.pop()
        sample = next(f for f in extract(moves[0][2].inserted) if (f.kind, f.unit) == (kind, unit))
        bound_en, bound_ar = ("at most", "بحد أقصى") if direction == "max" else ("at least", "بحد أدنى")
        rules.append(Rule(
            id=f"R{len(rules) + 1}", topic=topic, type="limit",
            statement=f"{TOPIC_EN[topic].capitalize()}: {bound_en} {sample}",
            statement_ar=f"{TOPIC_AR[topic]}: {bound_ar} {_ar_fact(sample)}",
            replacements=_most_common_by_language([m[2] for m in moves]),
            precedents=[m[2] for m in moves], kind=kind, unit=unit, direction=direction, target=target))

    for (topic, _), group in sorted(wordings.items(), key=lambda kv: kv[0]):
        contracts = {p.contract for p in group}
        if len(contracts) < MIN_CONTRACTS:
            not_learned.append({"topic": topic, "reason": f"seen in only {len(contracts)} contract",
                                "moves": f"“{group[0].deleted}” → “{group[0].inserted}”"})
            continue
        replacement = group[0].inserted
        rules.append(Rule(
            id=f"R{len(rules) + 1}", topic=topic, type="wording",
            statement=f"{TOPIC_EN[topic].capitalize()}: write “{replacement}”",
            statement_ar=f"{TOPIC_AR[topic]}: «{replacement}»",
            replacements=_most_common_by_language(group), precedents=group,
            replace_from=sorted({p.deleted for p in group})))
    return Playbook(rules, not_learned, len({p.contract for p in precedents} or set(map(str, paths))),
                    len(precedents))


# -------------------------------------------------------------- applying ----

@dataclass
class Proposal:
    finding: Finding
    rule: Rule
    clause: int
    language: str


def _clauses(document) -> dict[int, tuple[str, list]]:
    """clause number -> (heading text, body paragraphs)."""
    out: dict[int, tuple[str, list]] = {}
    for p in read_paragraphs(document):
        if clause_number_of_heading(p.text) is not None and p.clause is not None:
            out[p.clause] = (p.text, [])
        elif p.clause in out and p.text.strip():
            out[p.clause][1].append(p)
    return out


def propose(playbook: Playbook, source: bytes) -> list[Proposal]:
    document = docx.Document(io.BytesIO(source))
    paragraphs = read_paragraphs(document)
    proposals: list[Proposal] = []
    for number, (heading, body) in sorted(_clauses(document).items()):
        topic = topic_of(heading)
        for rule in (r for r in playbook.rules if r.topic == topic):
            for p in body:
                lang = "ar" if is_arabic(p.text) else "en"
                replacement = rule.replacements.get(lang)
                if replacement is None:
                    continue
                if rule.type == "limit":
                    seen = set()
                    for f in extract(p.text):
                        if (f.kind, f.unit) != (rule.kind, rule.unit) or f.span in seen:
                            continue
                        seen.add(f.span)
                        too_far = f.value > rule.target if rule.direction == "max" else f.value < rule.target
                        if too_far:
                            quote = p.text[f.span[0]:f.span[1]]
                            proposals.append(Proposal(Finding(f"P{len(proposals) + 1}", quote, replacement,
                                                              rule.statement, number), rule, number, lang))
                else:
                    for variant in rule.replace_from:
                        if is_arabic(variant) != (lang == "ar") or variant not in p.text:
                            continue
                        if locate(variant, paragraphs, number).status is MatchStatus.FOUND:
                            proposals.append(Proposal(Finding(f"P{len(proposals) + 1}", variant, replacement,
                                                              rule.statement, number), rule, number, lang))
    return proposals


def _comment_text(rule: Rule, lang: str) -> str:
    """Short enough to read in Word's margin: the position, how often, and the latest precedent."""
    same_lang = [p for p in rule.precedents if p.language == lang] or rule.precedents
    latest = max(same_lang, key=lambda p: p.date)
    if lang == "ar":
        return (f"{rule.id} · {rule.statement_ar}. نفس التعديل في {rule.contracts} عقود سابقة، "
                f"آخرها: {latest.contract} ({latest.date})، {latest.clause}.")
    return (f"{rule.id} · {rule.statement}. Same edit in {rule.contracts} past contracts; "
            f"latest: {latest.contract} ({latest.date}), {latest.clause}.")


def apply(playbook: Playbook, source: bytes, author: str = "Contract Review Assistant"):
    """Propose edits from the playbook, write them through the safe redline engine,
    verify the file, then add one comment per edit citing its precedents."""
    proposals = propose(playbook, source)
    output, results = apply_redlines(source, [p.finding for p in proposals], author=author)
    report = verify(source, output, results)
    if not report.ok:
        return None, proposals, results, report

    document = docx.Document(io.BytesIO(output))
    heading_paras = {}                         # (clause, is_arabic) -> heading paragraph, where comments go
    for para in document.paragraphs:
        n = clause_number_of_heading(para.text)
        if n is not None:
            heading_paras.setdefault((n, is_arabic(para.text)), para)
    done = set()
    for prop, res in zip(proposals, results):
        key = (prop.clause, prop.language == "ar", prop.rule.id)
        para = heading_paras.get(key[:2])
        if res.status != "applied" or para is None or key in done or not para.runs:
            continue
        done.add(key)
        comment = document.add_comment(para.runs, text=_comment_text(prop.rule, prop.language),
                                       author=author, initials="CR")
        if prop.language == "ar":
            for cp in comment.paragraphs:
                cp._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
    out = io.BytesIO()
    document.save(out)
    final = out.getvalue()
    return final, proposals, results, verify(source, final, results)


# ------------------------------------------------------------------- I/O ----

def save(playbook: Playbook, path: Path) -> None:
    path.write_text(json.dumps(asdict(playbook), ensure_ascii=False, indent=2), encoding="utf-8")


def load(path: Path) -> Playbook:
    data = json.loads(path.read_text(encoding="utf-8"))
    rules = [Rule(**{**r, "precedents": [Precedent(**p) for p in r["precedents"]]}) for r in data["rules"]]
    return Playbook(rules, data["not_learned"], data["contracts_read"], data["changes_read"])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="redline.playbook", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    lp = sub.add_parser("learn", help="build a playbook from a folder of negotiated .docx contracts")
    lp.add_argument("archive", type=Path)
    lp.add_argument("-o", "--output", type=Path, required=True)
    pp = sub.add_parser("apply", help="redline a new contract from a playbook")
    pp.add_argument("playbook", type=Path)
    pp.add_argument("contract", type=Path)
    pp.add_argument("-o", "--output", type=Path, required=True)
    pp.add_argument("--report", type=Path)
    args = ap.parse_args(argv)

    if args.cmd == "learn":
        book = learn(sorted(args.archive.glob("*.docx")))
        print(f"Read {book.changes_read} tracked changes in {book.contracts_read} contracts.\n")
        for r in book.rules:
            print(f" ✔ {r.id}  {r.statement:<58} {r.contracts} contracts")
        for n in book.not_learned:
            print(f" ✘ --  {TOPIC_EN.get(n['topic'], n['topic']).capitalize()}: not learned, {n['reason']} ({n['moves']})")
        save(book, args.output)
        print(f"\nWrote {args.output}")
        return 0

    book = load(args.playbook)
    final, proposals, results, report = apply(book, args.contract.read_bytes())
    for prop, res in zip(proposals, results):
        lang = "AR" if prop.language == "ar" else "EN"
        mark = "✔" if res.status == "applied" else "✘"
        print(f" {mark} clause {prop.clause} {lang}  {prop.rule.id}  “{prop.finding.quote}” → “{prop.finding.replacement}”"
              f"   ({prop.rule.contracts} precedents)")
    print(f"\n{sum(r.status == 'applied' for r in results)}/{len(results)} edits written; "
          f"verification {'passed' if report.ok else 'FAILED'}")
    if args.report:
        args.report.write_text(json.dumps({"verified": report.ok, "edits": [
            {"clause": p.clause, "rule": p.rule.id, "statement": p.rule.statement, "quote": p.finding.quote,
             "replacement": p.finding.replacement, "status": r.status,
             "precedents": [x.cite() for x in p.rule.precedents]} for p, r in zip(proposals, results)]},
            ensure_ascii=False, indent=2), encoding="utf-8")
    if not report.ok or final is None:
        print("Verification failed; nothing written.", *report.problems, sep="\n  ", file=sys.stderr)
        return 1
    args.output.write_bytes(final)
    print(f"Wrote {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
