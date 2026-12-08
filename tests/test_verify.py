import io
import zipfile

from redline.verify import verify
from redline.writer import Finding, apply_redlines

from conftest import make_docx

SRC = make_docx(["Pay within ninety days."], ["Governed by the laws of England."])


def _redlined():
    return apply_redlines(SRC, [Finding("A", "ninety", "thirty")])


def _rewrite_document_xml(data: bytes, edit) -> bytes:
    src, out = zipfile.ZipFile(io.BytesIO(data)), io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for item in src.infolist():
            content = src.read(item.filename)
            if item.filename == "word/document.xml":
                content = edit(content.decode("utf-8")).encode("utf-8")
            z.writestr(item, content)
    return out.getvalue()


def test_clean_output_passes():
    out, res = _redlined()
    assert verify(SRC, out, res).ok


def test_catches_duplicate_revision_ids():
    out, res = _redlined()
    bad = _rewrite_document_xml(out, lambda x: x.replace('w:id="2"', 'w:id="1"'))
    report = verify(SRC, bad, res)
    assert not report.checks["unique_revision_ids"]


def test_catches_text_changed_outside_tracked_edits():
    out, res = _redlined()
    bad = _rewrite_document_xml(out, lambda x: x.replace("England", "Englnd"))
    report = verify(SRC, bad, res)
    assert not report.checks["reject_all_equals_source"]
    assert not report.checks["accept_all_equals_intended"]


def test_catches_missing_insertion():
    out, res = _redlined()
    bad = _rewrite_document_xml(out, lambda x: x.replace(">thirty<", "><"))
    assert not verify(SRC, bad, res).checks["accept_all_equals_intended"]


def test_catches_corrupt_package():
    _, res = _redlined()
    report = verify(SRC, b"PK\x03\x04 not really a docx", res)
    assert not report.ok and not report.checks["valid_docx"]
