"""Where findings come from. The model is only ever a proposer.

`JsonFinder` reads findings from a file, which is how the examples and tests run
with no API key. `OpenAIFinder` asks a chat model to review the contract
against a short checklist and return quotes plus replacements as JSON.

Whatever the source, every finding goes through the same locate -> write ->
verify path, so a model that misquotes, paraphrases or invents a clause cannot
put a wrong edit into the file: the matcher refuses it and the report says why.

The prompt here is deliberately generic. A production reviewer would carry a
real playbook (company positions, fallback wording, risk scoring); that is not
part of this demo.
"""
from __future__ import annotations

import io
import json
import os
from pathlib import Path

import docx

from .document import read_paragraphs
from .writer import Finding

DEMO_CHECKLIST = """\
- Payment terms longer than 30 days
- Liability caps below 100% of contract value, or uncapped liability for one side only
- Termination for convenience available to one party only
- Governing law or venue outside the client's home jurisdiction
- Auto-renewal without a notice window"""

_SYSTEM = (
    "You review commercial contracts for the client named by the user. For each problem "
    "you find, quote the exact words from the contract that must change and give the "
    "replacement wording. Quote only text that appears in the contract; never paraphrase "
    "the quote. Keep each quote as short as possible while still unique. Reply with JSON: "
    '{"findings": [{"id": "F1", "clause": <number or null>, "quote": "...", '
    '"replacement": "...", "reason": "..."}]}'
)


def _findings_from(data: dict | list) -> list[Finding]:
    items = data["findings"] if isinstance(data, dict) else data
    return [Finding(id=str(it.get("id", f"F{i + 1}")), quote=it["quote"],
                    replacement=it.get("replacement", ""), reason=it.get("reason", ""),
                    clause=it.get("clause"))
            for i, it in enumerate(items)]


class JsonFinder:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def find(self, source: bytes) -> list[Finding]:
        return _findings_from(json.loads(self.path.read_text(encoding="utf-8")))


class OpenAIFinder:
    def __init__(self, client_name: str, checklist: str = DEMO_CHECKLIST, model: str | None = None):
        self.client_name = client_name
        self.checklist = checklist
        self.model = model or os.getenv("REDLINE_MODEL", "gpt-4o-mini")

    def find(self, source: bytes) -> list[Finding]:
        from openai import OpenAI  # optional dependency

        paragraphs = read_paragraphs(docx.Document(io.BytesIO(source)))
        contract = "\n".join(p.text for p in paragraphs if p.text.strip())
        response = OpenAI().chat.completions.create(
            model=self.model,
            temperature=0,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": _SYSTEM},
                {"role": "user", "content": f"Client: {self.client_name}\n\nChecklist:\n{self.checklist}"
                                            f"\n\nContract:\n{contract}"},
            ],
        )
        return _findings_from(json.loads(response.choices[0].message.content))
