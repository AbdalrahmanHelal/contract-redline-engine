"""Regenerate the committed example files and the README screenshot.

    python scripts/render_example.py

Needs LibreOffice (soffice) and poppler (pdftoppm) on PATH for the screenshot.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from examples.make_sample_contract import build  # noqa: E402
from redline.cli import main as redline  # noqa: E402

contract = build(ROOT / "examples" / "sample_contract.docx")
reviewed = ROOT / "examples" / "sample_contract_reviewed.docx"
if redline([str(contract), "--findings", str(ROOT / "examples" / "findings.json"), "-o", str(reviewed)]) != 0:
    sys.exit("redline failed verification")

if not (shutil.which("soffice") and shutil.which("pdftoppm")):
    sys.exit("soffice/pdftoppm not found; skipped the screenshot")

from PIL import Image  # noqa: E402

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(tmp), str(reviewed)],
                   check=True, capture_output=True)
    subprocess.run(["pdftoppm", "-png", "-r", "130", "-f", "1", "-l", "1",
                    str(tmp / "sample_contract_reviewed.pdf"), str(tmp / "page")], check=True)
    page = Image.open(next(tmp.glob("page*.png")))
    w, h = page.size
    out = ROOT / "docs" / "redline-example.png"
    out.parent.mkdir(exist_ok=True)
    page.crop((int(w * 0.12), int(h * 0.29), int(w * 0.88), int(h * 0.84))).save(out, optimize=True)
    print("wrote", out)
