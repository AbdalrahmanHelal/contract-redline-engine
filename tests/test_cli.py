import json

from redline.cli import main

EXPECTED = {"F1": "applied", "F2": "applied", "F3": "ambiguous", "F4": "applied", "F5": "applied",
            "F6": "applied", "F7": "not_found", "F8": "applied", "F9": "conflict"}


def test_example_end_to_end(tmp_path, contract_bytes, findings_path):
    contract = tmp_path / "contract.docx"
    contract.write_bytes(contract_bytes)
    out, report = tmp_path / "reviewed.docx", tmp_path / "report.json"
    code = main([str(contract), "--findings", str(findings_path), "-o", str(out), "--report", str(report)])
    assert code == 0 and out.exists()
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["verified"] is True
    assert {r["id"]: r["status"] for r in data["results"]} == EXPECTED
