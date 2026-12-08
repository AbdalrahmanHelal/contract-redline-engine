"""Regenerate the committed example files and the README screenshots.

    python scripts/render_example.py

Needs LibreOffice (soffice) and poppler (pdftoppm) for the redline screenshot,
and Chrome or Chromium for the bilingual report screenshot. Missing tools only
skip their screenshot.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from examples.make_bilingual_contract import build as build_bilingual  # noqa: E402
from examples.make_sample_contract import build  # noqa: E402
from redline.bilingual import check  # noqa: E402
from redline.cli import main as redline  # noqa: E402
from redline.report_html import render  # noqa: E402

EXAMPLES, DOCS = ROOT / "examples", ROOT / "docs"
DOCS.mkdir(exist_ok=True)


def redline_example() -> None:
    contract = build(EXAMPLES / "sample_contract.docx")
    reviewed = EXAMPLES / "sample_contract_reviewed.docx"
    if redline([str(contract), "--findings", str(EXAMPLES / "findings.json"), "-o", str(reviewed)]) != 0:
        sys.exit("redline failed verification")
    if not (shutil.which("soffice") and shutil.which("pdftoppm")):
        print("soffice/pdftoppm not found; skipped the redline screenshot")
        return
    from PIL import Image

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(tmp), str(reviewed)],
                       check=True, capture_output=True)
        subprocess.run(["pdftoppm", "-png", "-r", "130", "-f", "1", "-l", "1",
                        str(tmp / "sample_contract_reviewed.pdf"), str(tmp / "page")], check=True)
        page = Image.open(next(tmp.glob("page*.png")))
        w, h = page.size
        page.crop((int(w * 0.12), int(h * 0.29), int(w * 0.88), int(h * 0.84))).save(
            DOCS / "redline-example.png", optimize=True)
    print("wrote", DOCS / "redline-example.png")


def bilingual_example() -> None:
    contract = build_bilingual(EXAMPLES / "bilingual_contract.docx")
    data, report = check(contract.read_bytes())
    (EXAMPLES / "bilingual_contract_checked.docx").write_bytes(data)
    html = EXAMPLES / "bilingual_report.html"
    html.write_text(render(report, title=contract.name), encoding="utf-8")
    print(f"bilingual check: {len(report.issues)} problems in {report.pairs_checked} clauses")

    chrome = next((shutil.which(c) for c in ("google-chrome", "chromium", "chromium-browser") if shutil.which(c)), None)
    if not chrome:
        print("chrome not found; skipped the bilingual screenshot")
        return
    from PIL import Image, ImageChops

    with tempfile.TemporaryDirectory() as tmp:
        shot = Path(tmp) / "shot.png"
        subprocess.run([chrome, "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
                        "--force-device-scale-factor=1", "--window-size=1200,1700",
                        f"--screenshot={shot}", html.as_uri()], check=True, capture_output=True)
        image = Image.open(shot).convert("RGB")
        box = ImageChops.difference(image, Image.new("RGB", image.size, "white")).getbbox()
        image.crop((0, 0, image.width, min(image.height, box[3] + 28))).save(
            DOCS / "bilingual-check.png", optimize=True)
    print("wrote", DOCS / "bilingual-check.png")


if __name__ == "__main__":
    redline_example()
    bilingual_example()
