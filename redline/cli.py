"""Command line: contract in, tracked-changes contract and a report out.

    python -m redline contract.docx --findings findings.json -o reviewed.docx
    python -m redline contract.docx --llm --client "Acme Ltd" -o reviewed.docx

Exit code is 0 when the output passed verification, 1 when it did not (in which
case no output file is written), 2 for bad arguments.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from .finder import JsonFinder, OpenAIFinder
from .verify import verify
from .writer import apply_redlines

_ICONS = {"applied": "✔", "not_found": "✘", "ambiguous": "?", "conflict": "⚠", "unsupported": "–"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="redline", description=__doc__.splitlines()[0])
    ap.add_argument("contract", type=Path)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--findings", type=Path, help="JSON file of proposed edits")
    src.add_argument("--llm", action="store_true", help="ask an OpenAI model for findings (needs OPENAI_API_KEY)")
    ap.add_argument("--client", default="the client", help="party the review is written for (with --llm)")
    ap.add_argument("-o", "--output", type=Path, required=True)
    ap.add_argument("--report", type=Path, help="write the per-finding report as JSON")
    ap.add_argument("--author", default="Contract Review Assistant")
    args = ap.parse_args(argv)

    source = args.contract.read_bytes()
    finder = JsonFinder(args.findings) if args.findings else OpenAIFinder(args.client)
    findings = finder.find(source)
    output, results = apply_redlines(source, findings, author=args.author)
    report = verify(source, output, results)

    for r in results:
        line = f" {_ICONS.get(r.status, ' ')} {r.id:<5} {r.status:<11}"
        if r.method:
            line += f" via {r.method}"
        if r.score is not None:
            line += f" ({r.score:.2f})"
        if r.note:
            line += f"  — {r.note}"
        print(line)
    applied = sum(r.status == "applied" for r in results)
    print(f"\n{applied}/{len(results)} edits written.")
    for name, passed in report.checks.items():
        print(f"   {'pass' if passed else 'FAIL'}  {name}")

    if args.report:
        args.report.write_text(json.dumps({"verified": report.ok, "checks": report.checks,
                                           "problems": report.problems,
                                           "results": [asdict(r) for r in results]},
                                          ensure_ascii=False, indent=2), encoding="utf-8")
    if not report.ok:
        print("\nVerification failed; no output written:", *report.problems, sep="\n  ", file=sys.stderr)
        return 1
    args.output.write_bytes(output)
    print(f"\nWrote {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
