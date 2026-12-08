# contract-redline-engine

**The model proposes. The code decides, writes, and checks the file.**

When a language model reviews a contract, it is good at spotting problems and bad at
reproducing the contract word for word. It straightens quotes, merges spaces, drops an Arabic
diacritic, or quotes a sentence that isn't there at all. Pasting its suggestions into a Word
document by "find and replace" puts edits in the wrong place, or silently drops them.

This repository holds three pieces of my contract-review assistant, all built on that rule:

1. **[Safe redlines](#1-safe-redlines).** Take a `.docx` and a list of proposed edits (from a
   model or a JSON file) and write them as native Word **tracked changes** that a lawyer can
   accept or reject one by one. Every edit is either written exactly where it belongs or refused
   with a reason. Nothing is guessed.
2. **[Arabic / English consistency check](#2-arabic--english-consistency-check).** In a
   bilingual contract, find every clause where the two versions disagree on a period, a
   percentage or an amount, including an amount whose digits and words disagree.
3. **[A playbook learned from past contracts](#3-a-playbook-learned-from-past-contracts).**
   Read the tracked changes in contracts the legal team already negotiated, keep the positions
   it took every time, and redline a new contract from them, citing the past contracts behind
   every edit.

## 1. Safe redlines

![Tracked changes written by the engine on the sample contract](docs/redline-example.png)

### What happens to each proposed edit

```mermaid
flowchart LR
    F["Finding<br/>quote + replacement<br/>(+ optional clause)"] --> L{Locate}
    L -->|exact| W[Write as<br/>w:del + w:ins]
    L -->|normalized| W
    L -->|fuzzy, clear winner| W
    L -->|appears twice| A[ambiguous]
    L -->|not in document| N[not_found]
    W --> O{Overlaps an<br/>earlier edit?}
    O -->|yes| C[conflict]
    O -->|no| D[(redlined .docx)]
    D --> V{Verify the<br/>output file}
    V -->|all checks pass| OK[save]
    V -->|any check fails| X[refuse to save]
```

**1. Locate** ([`matcher.py`](redline/matcher.py)). Three tiers, each stricter than the last:

| Tier | Accepts | Example |
|---|---|---|
| exact | literal substring of exactly one paragraph, even across formatting runs | `ninety (90) days` where *ninety (90)* is bold |
| normalized | equal after folding quotes, dashes, whitespace, Arabic tatweel / diacritics / alef forms; offsets mapped back to the original characters | model wrote `Supplier's` and a double space; contract has `Supplier’s` |
| fuzzy | similarity ≥ 0.90 **and** at least 0.05 ahead of the runner-up | `law of England & Wales` vs `laws of England and Wales` |

A phrase that appears more than once is refused as **ambiguous** unless the finding names its
clause. Clause headings are recognised in English (`Clause 3`, `Article 12`) and Arabic
(`البند الخامس`, `المادة الثالثة`).

**2. Write** ([`writer.py`](redline/writer.py)). Runs are split at the exact match boundaries,
wrapped in `<w:del>`, and followed by a `<w:ins>` that copies the first run's formatting
(bold, font, right-to-left). Edits in one paragraph are applied right to left so offsets stay
valid; overlapping edits are reported as conflicts; revision ids continue after any already in
the file. Matches that cross a field, tab or drawing are left for a human.

**3. Verify** ([`verify.py`](redline/verify.py)). The output bytes are reopened and must pass:

- `valid_docx`: the package opens and every XML part parses
- `unique_revision_ids`: duplicate ids break Word's review pane
- `reject_all_equals_source`: rejecting every change gives back the original text exactly
- `accept_all_equals_intended`: accepting every change gives the source plus exactly the applied edits
- `markup_present`: one deletion per applied edit

If any check fails, the CLI writes nothing.

### Try it

```bash
pip install -r requirements.txt
python examples/make_sample_contract.py          # fictional bilingual contract
python -m redline examples/sample_contract.docx \
    --findings examples/findings.json -o reviewed.docx --report report.json
```

```
 ✔ F1    applied     via exact
 ✔ F2    applied     via normalized
 ? F3    ambiguous   via exact  — quote appears 2 times (paragraphs [11, 13]); add a clause hint
 ✔ F4    applied     via exact
 ✔ F5    applied     via exact
 ✔ F6    applied     via fuzzy (0.96)
 ✘ F7    not_found    — no paragraph contains this text (best similarity 0.54)
 ✔ F8    applied     via normalized
 ⚠ F9    conflict    via exact  — overlaps finding F1

6/9 edits written.
   pass  valid_docx
   pass  unique_revision_ids
   pass  reject_all_equals_source
   pass  accept_all_equals_intended
   pass  markup_present
```

[`examples/findings.json`](examples/findings.json) is written the way a model actually answers:
some quotes are perfect, one is misquoted, one is ambiguous, one is invented, and two overlap.
The redlined result is committed as
[`examples/sample_contract_reviewed.docx`](examples/sample_contract_reviewed.docx); open it in
Word to accept or reject the changes.

With an OpenAI key you can let a model produce the findings (a short generic checklist is
built in):

```bash
export OPENAI_API_KEY=...
python -m redline examples/sample_contract.docx --llm --client "Nile Delta Trading LLC" -o reviewed.docx
```

Or from Python:

```python
from redline import Finding, apply_redlines, verify

src = open("contract.docx", "rb").read()
out, results = apply_redlines(src, [Finding("F1", "ninety (90) days", "thirty (30) days", clause=3)])
assert verify(src, out, results).ok
```

## 2. Arabic / English consistency check

Contracts in Egypt and the Gulf are often signed in both languages, and the two versions drift
apart: the English says 30 days and the Arabic says ninety, the fee in digits is not the fee in
words. One version usually prevails in a dispute, so a mismatch nobody noticed can decide it.

![Side-by-side report: matching values in green, mismatches in red](docs/bilingual-check.png)

For each clause that exists in both languages, the checker reads every **period, percentage
and amount of money** from both sides and compares them. It reads them however they are written:

| | English | Arabic |
|---|---|---|
| digits | `30 days`, `USD 150,000`, `5%` | `30 يوماً`, `١٠ أيام عمل`, `٥٪` |
| words | `thirty days`, `one hundred percent` | `تسعين يوماً`, `مائة وخمسون ألف جنيه`, `خمسة في المائة` |
| both | `thirty (30) days` | `150,000 دولار (فقط مائة ألف دولار لا غير)` |
| duals and units | `business days`, `per cent` | `سنتين`, `شهرين`, `سنة واحدة`, `أيام عمل` |

Then it adds a **Word comment** on each problem, in English on the English clause and in
Arabic on the Arabic one, and confirms the contract text itself was not changed. Clauses are
paired by the rows of a two-column table, or by matching clause headings (`Clause 3` and
`البند الثالث`).

```bash
python examples/make_bilingual_contract.py
python -m redline.bilingual examples/bilingual_contract.docx \
    -o checked.docx --html report.html --report report.json
```

```
9 clauses compared, 4 problems found

 ✘ 2. Fees            amount    Arabic digits say 150,000 USD, words say 100,000 USD
 ✘ 2. Fees            amount    English: 150,000 USD    Arabic: 100,000 USD, 150,000 USD
 ✘ 3. Payment         period    English: 30 days        Arabic: 90 days
 ✘ 6. Term            period    English: 2 years        Arabic: 3 years
```

The five clauses that agree are written differently on each side on purpose (words against
digits, Arabic-Indic digits, `business days` against `أيام عمل`) and all pass. The outputs are
committed: [`bilingual_contract_checked.docx`](examples/bilingual_contract_checked.docx) (open
it in Word to see the comments) and [`bilingual_report.html`](examples/bilingual_report.html).
Exit code is 3 when problems are found, so it can gate a pipeline.

Comparing numbers is done in plain code ([`numbers.py`](redline/numbers.py)), never by a model.

## 3. A playbook learned from past contracts

Review tools need a playbook: the company's position on each kind of clause. Writing one by
hand takes weeks, yet it already exists in the archive, in the tracked changes of every
contract the legal team has negotiated. This reads them and keeps only what the team did
**consistently**:

- **limits**: a period, percentage or amount always moved in the same direction to the same
  value ("payment within 30 days at most", "liability cap of at least 100%")
- **wording**: the same words always replaced the same way ("The Supplier may terminate" →
  "Either party may terminate")

A point the team argued both ways is reported and left out, rather than guessed.

```bash
python examples/make_archive.py                      # six fictional negotiated contracts
python -m redline.playbook learn examples/archive -o playbook.json
```

```
Read 26 tracked changes in 6 contracts.

 ✔ R1  Liability cap: at least 100%                               5 contracts
 ✔ R2  Payment period: at most 30 days                            5 contracts
 ✔ R3  Governing law: write “laws of the Arab Republic of Egypt”  5 contracts
 ✔ R4  Termination: write “Either party may terminate”            4 contracts
 ✘ --  Notice period: not learned, the team moved it both ways (30→60, 60→30, 30→60)
```

Then a new contract is redlined from the playbook. Each edit goes through the same locate →
write → verify engine as section 1, and gets a Word comment naming the rule and the past
contracts where the same edit was made. The Arabic clause is fixed with the Arabic wording the
team used before.

```bash
python -m redline.playbook apply playbook.json examples/sample_contract.docx -o reviewed.docx
```

```
 ✔ clause 3 EN  R2  “ninety (90) days” → “thirty (30) days”   (5 precedents)
 ✔ clause 4 EN  R1  “ten percent (10%)” → “one hundred percent (100%)”   (5 precedents)
 ✔ clause 5 EN  R4  “The Supplier may terminate” → “Either party may terminate”   (4 precedents)
 ✔ clause 6 EN  R3  “laws of England and Wales” → “laws of the Arab Republic of Egypt”   (5 precedents)
 ✔ clause 7 AR  R2  “تسعين يومـاً” → “ثلاثين يوماً”   (5 precedents)

5/5 edits written; verification passed
```

![A new contract redlined from the learned playbook, each edit citing its precedents](docs/playbook-example.png)

Every rule keeps its precedents (contract, date, clause, the exact words before and after), so
a lawyer is never asked to trust "the AI thinks so": the reason for each edit is a contract
they signed off themselves. Nothing in a rule is generated; it is all read from tracked changes
that exist in the archive, and a test checks exactly that. The learned
[`playbook.json`](examples/playbook.json), the [archive](examples/archive) and the
[redlined result](examples/playbook_reviewed.docx) are committed.

## Tests

```bash
pip install -r requirements-dev.txt
pytest -q        # 82 tests
```

They cover multi-run matches, normalised and fuzzy matching, Arabic tanween at a match edge,
clause scoping, overlap conflicts, formatting and RTL preservation, repeat runs on an already
redlined file, a verifier that catches duplicate ids, edits outside tracked changes, a missing
insertion and a corrupt package, number reading in both languages (Arabic number words,
duals, Arabic-Indic digits, digits that disagree with words), and a playbook that learns only
consistent positions, cites only changes that exist, and leaves compliant clauses alone.

## What this repository is, and isn't

This is one component, rewritten from scratch for publication, of a contract-review assistant
I built for an in-house legal team. The full system reads incoming
contracts in Arabic and English, reviews them against the company's own playbook, drafts the
redline and a review memo, and routes them to a lawyer for approval.

Not included here: the company's real playbook and prompts, the risk scoring, document intake and
routing, the memo generation, and all real contracts. The sample contracts and the companies
in them are invented.

## Layout

```
redline/
  normalize.py   folding with an index map back to the original text
  document.py    paragraphs, runs and clause headings of a .docx
  matcher.py     exact -> normalized -> fuzzy, with typed refusals
  writer.py      w:del / w:ins with formatting kept, conflicts refused
  verify.py      checks on the output file itself
  finder.py      findings from JSON or from an OpenAI model
  cli.py         python -m redline ...
  numbers.py     periods, percentages and amounts in English and Arabic, digits or words
  bilingual.py   pair clauses, compare both versions, comment in Word
  report_html.py side-by-side HTML report
  playbook.py    learn positions from negotiated contracts, apply them with precedents
examples/        fictional contracts and archive, model-style findings, generated outputs
scripts/         regenerate the examples and screenshots (run by CI)
tests/           pytest suite
```

## License

MIT
