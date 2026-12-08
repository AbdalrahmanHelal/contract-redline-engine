# contract-redline-engine

**The model proposes. The code decides, writes, and checks the file.**

When a language model reviews a contract, it is good at spotting problems and bad at
reproducing the contract word for word. It straightens quotes, merges spaces, drops an Arabic
diacritic, or quotes a sentence that isn't there at all. Pasting its suggestions into a Word
document by "find and replace" puts edits in the wrong place, or silently drops them.

This repository is the part of my contract-review assistant that makes that safe. It takes a
`.docx` and a list of proposed edits (from a model or from a JSON file), and produces native
Word **tracked changes** that a lawyer can accept or reject one by one. Every edit is either
written exactly where it belongs or refused with a reason. Nothing is guessed.

![Tracked changes written by the engine on the sample contract](docs/redline-example.png)

## What happens to each proposed edit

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

## Try it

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

## Tests

```bash
pip install -r requirements-dev.txt
pytest -q        # 35 tests
```

They cover multi-run matches, normalised and fuzzy matching, Arabic tanween at a match edge,
clause scoping, overlap conflicts, formatting and RTL preservation, repeat runs on an already
redlined file, and a verifier that catches duplicate ids, edits outside tracked changes, a
missing insertion, and a corrupt package.

## What this repository is, and isn't

This is one component, rewritten from scratch for publication, of a contract-review assistant
I built for an in-house legal team. The full system reads incoming
contracts in Arabic and English, reviews them against the company's own playbook, drafts the
redline and a review memo, and routes them to a lawyer for approval.

Not included here: the review playbook and prompts, the risk scoring, document intake and
routing, the memo generation, and all real contracts. The sample contract and both companies
in it are invented.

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
examples/        fictional contract, model-style findings, redlined result
tests/           pytest suite
```

## License

MIT
