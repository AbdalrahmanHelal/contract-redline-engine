"""A self-contained HTML page showing both versions side by side, with every
number the checker read highlighted: green where the two versions agree, red
where they do not."""
from __future__ import annotations

from html import escape

from .numbers import Fact, words_vs_digits

_CSS = """
:root { --ink:#1d2433; --muted:#667085; --line:#e4e7ec; --ok:#e3f4ea; --ok-ink:#17663a;
        --bad:#fde4e1; --bad-ink:#b42318; --head:#f7f8fa; }
* { box-sizing: border-box; }
body { margin: 0; padding: 28px; font: 14px/1.55 "Segoe UI", system-ui, -apple-system, sans-serif;
       color: var(--ink); background: #fff; }
h1 { font-size: 20px; margin: 0 0 4px; }
.sub { color: var(--muted); margin-bottom: 18px; }
.stats { display: flex; gap: 10px; margin-bottom: 18px; flex-wrap: wrap; }
.stat { border: 1px solid var(--line); border-radius: 10px; padding: 8px 14px; }
.stat b { font-size: 18px; display: block; }
.stat.bad b { color: var(--bad-ink); }
table { width: 100%; border-collapse: collapse; table-layout: fixed; }
th { background: var(--head); text-align: left; font-weight: 600; font-size: 12px; text-transform: uppercase;
     letter-spacing: .04em; color: var(--muted); }
th, td { border-bottom: 1px solid var(--line); padding: 10px 12px; vertical-align: top; }
td.label { width: 120px; font-weight: 600; }
td.status { width: 92px; }
td.ar { direction: rtl; text-align: right; font-family: "Noto Naskh Arabic", "Segoe UI", Arial, sans-serif;
        font-size: 15px; }
mark { border-radius: 4px; padding: 0 3px; }
mark.ok { background: var(--ok); color: var(--ok-ink); }
mark.bad { background: var(--bad); color: var(--bad-ink); font-weight: 600; }
.pill { display: inline-block; border-radius: 999px; padding: 2px 10px; font-size: 12px; font-weight: 600; }
.pill.ok { background: var(--ok); color: var(--ok-ink); }
.pill.bad { background: var(--bad); color: var(--bad-ink); }
tr.note td { border-bottom: 1px solid var(--line); padding-top: 0; color: var(--bad-ink); font-size: 13px; }
tr.has-note td { border-bottom: none; }
.foot { color: var(--muted); font-size: 12px; margin-top: 14px; }
"""


def _highlight(text: str, facts: list[Fact], bad: set[int]) -> str:
    """Wrap each fact's span; `bad` holds indexes into `facts`. A first line that is
    only the clause heading is left out, since the Clause column already shows it."""
    first, _, rest = text.partition("\n")
    start = len(first) + 1 if rest and len(first) < 60 and not any(f.span[0] < len(first) for f in facts) else 0
    spans: dict[tuple[int, int], bool] = {}
    for i, f in enumerate(facts):
        spans[f.span] = spans.get(f.span, False) or i in bad
    out, pos = [], start
    for (a, b), is_bad in sorted(spans.items()):
        if a < pos or a == b:
            continue
        out.append(escape(text[pos:a]))
        out.append(f'<mark class="{"bad" if is_bad else "ok"}">{escape(text[a:b])}</mark>')
        pos = b
    out.append(escape(text[pos:]))
    return "".join(out).replace("\n", "<br>")


def _bad_indexes(mine: list[Fact], theirs: list[Fact]) -> set[int]:
    other = {f.key for f in theirs}
    bad = {i for i, f in enumerate(mine) if f.key not in other}
    for a, b in words_vs_digits(mine):
        bad |= {i for i, f in enumerate(mine) if f is a or f is b}
    return bad


def render(report, title: str = "Contract") -> str:
    clauses = report.clauses
    flagged = sum(1 for c in clauses if c.issues)
    rows = []
    for c in clauses:
        en = _highlight(c.english_text, c.english_facts, _bad_indexes(c.english_facts, c.arabic_facts))
        ar = _highlight(c.arabic_text, c.arabic_facts, _bad_indexes(c.arabic_facts, c.english_facts))
        status = '<span class="pill bad">mismatch</span>' if c.issues else '<span class="pill ok">consistent</span>'
        cls = ' class="has-note"' if c.issues else ""
        rows.append(f"<tr{cls}><td class='label'>{escape(c.label)}</td><td>{en}</td>"
                    f"<td class='ar' lang='ar'>{ar}</td><td class='status'>{status}</td></tr>")
        if c.issues:
            notes = "<br>".join(escape(i.message_en()) for i in c.issues)
            rows.append(f"<tr class='note'><td></td><td colspan='3'>{notes}</td></tr>")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Bilingual check · {escape(title)}</title>
<meta name="viewport" content="width=device-width, initial-scale=1"><style>{_CSS}</style></head>
<body>
<h1>Arabic / English consistency check</h1>
<div class="sub">{escape(title)}</div>
<div class="stats">
  <div class="stat"><b>{report.pairs_checked}</b>clauses compared</div>
  <div class="stat {'bad' if flagged else ''}"><b>{flagged}</b>clauses disagree</div>
  <div class="stat {'bad' if report.issues else ''}"><b>{len(report.issues)}</b>problems</div>
  <div class="stat"><b>{'yes' if report.text_unchanged else 'NO'}</b>contract text untouched</div>
</div>
<table>
<thead><tr><th>Clause</th><th>English</th><th style="text-align:right">العربية</th><th>Status</th></tr></thead>
<tbody>
{chr(10).join(rows)}
</tbody></table>
<div class="foot">Every duration, percentage and amount was read from both versions, in digits or in words.
Green: the other version says the same. Red: it does not.</div>
</body></html>
"""
