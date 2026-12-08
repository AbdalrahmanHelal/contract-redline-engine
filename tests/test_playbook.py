import io

import docx
import pytest

from examples.make_archive import build as build_archive
from redline.playbook import apply, learn, load, propose, read_precedents, save, topic_of


@pytest.fixture(scope="module")
def archive(tmp_path_factory):
    return build_archive(tmp_path_factory.mktemp("archive"))


@pytest.fixture(scope="module")
def book(archive):
    return learn(archive)


def test_reads_every_tracked_change_with_its_clause(archive):
    changes = read_precedents(archive[0])
    assert {c.topic for c in changes} == {"payment", "liability", "termination", "notices", "governing_law"}
    pay = next(c for c in changes if c.topic == "payment" and c.language == "en")
    assert (pay.deleted, pay.inserted, pay.date) == ("sixty (60) days", "thirty (30) days", "2024-03-12")
    assert pay.contract == "Software Supply Agreement – Cedar Logistics Systems"


def test_learns_only_the_consistent_positions(book):
    by_topic = {r.topic: r for r in book.rules}
    assert set(by_topic) == {"payment", "liability", "governing_law", "termination"}
    pay, cap = by_topic["payment"], by_topic["liability"]
    assert (pay.direction, pay.target, pay.unit) == ("max", 30, "day")
    assert (cap.direction, cap.target, cap.unit) == ("min", 100, "%")
    assert pay.replacements == {"en": "thirty (30) days", "ar": "ثلاثين يوماً"}
    assert by_topic["termination"].contracts == 4


def test_mixed_positions_are_reported_not_learned(book):
    assert [n["topic"] for n in book.not_learned] == ["notices"]
    assert "both ways" in book.not_learned[0]["reason"]


def test_every_rule_points_at_real_changes(book, archive):
    real = {(p.contract, p.deleted, p.inserted) for path in archive for p in read_precedents(path)}
    for rule in book.rules:
        assert rule.precedents
        assert all((p.contract, p.deleted, p.inserted) in real for p in rule.precedents)


def test_applies_to_a_new_contract_in_both_languages(book, contract_bytes):
    proposals = propose(book, contract_bytes)
    got = {(p.clause, p.finding.quote, p.finding.replacement) for p in proposals}
    assert got == {
        (3, "ninety (90) days", "thirty (30) days"),
        (4, "ten percent (10%)", "one hundred percent (100%)"),
        (5, "The Supplier may terminate", "Either party may terminate"),
        (6, "laws of England and Wales", "laws of the Arab Republic of Egypt"),
        (7, "تسعين يومـاً", "ثلاثين يوماً"),
    }


def test_compliant_values_are_left_alone(book):
    d = docx.Document()
    for line in ["Clause 1 – Payment", "Pay within fifteen (15) days.", "Clause 2 – Liability",
                 "Liability is capped at two hundred percent (200%) of the fees."]:
        d.add_paragraph(line)
    buf = io.BytesIO()
    d.save(buf)
    assert propose(book, buf.getvalue()) == []


def test_output_is_verified_and_commented(book, contract_bytes):
    final, proposals, results, report = apply(book, contract_bytes)
    assert report.ok and all(r.status == "applied" for r in results)
    comments = [c.text for c in docx.Document(io.BytesIO(final)).comments]
    assert len(comments) == 5
    assert any("past contracts" in c and "Pyramid Grid Solutions" in c for c in comments)
    assert any("عقود سابقة" in c for c in comments)


def test_playbook_round_trips_through_json(book, tmp_path):
    save(book, tmp_path / "p.json")
    again = load(tmp_path / "p.json")
    assert [r.statement for r in again.rules] == [r.statement for r in book.rules]
    assert again.rules[0].precedents[0].contract == book.rules[0].precedents[0].contract


@pytest.mark.parametrize("heading,topic", [
    ("Clause 3 – Payment", "payment"), ("Clause 6 – Notices and Governing Law", "governing_law"),
    ("البند السابع – السداد", "payment"), ("المادة الخامسة – الإنهاء", "termination"), ("Clause 1 – Parties", None),
])
def test_topics_from_headings(heading, topic):
    assert topic_of(heading) == topic
