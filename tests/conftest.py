import io
import sys
from pathlib import Path

import docx
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from examples.make_sample_contract import build  # noqa: E402


@pytest.fixture(scope="session")
def contract_bytes(tmp_path_factory) -> bytes:
    return build(tmp_path_factory.mktemp("c") / "contract.docx").read_bytes()


@pytest.fixture
def findings_path() -> Path:
    return ROOT / "examples" / "findings.json"


def make_docx(*paragraphs) -> bytes:
    """paragraphs: list of runs; each run is a str or (str, {"bold": True})."""
    d = docx.Document()
    for runs in paragraphs:
        p = d.add_paragraph()
        for run in runs:
            text, style = (run, {}) if isinstance(run, str) else run
            r = p.add_run(text)
            r.bold = style.get("bold")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()
