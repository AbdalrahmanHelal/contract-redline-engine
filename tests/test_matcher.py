import io

import docx
import pytest

from redline.document import clause_number_of_heading, read_paragraphs
from redline.matcher import MatchStatus, locate


@pytest.fixture
def paragraphs(contract_bytes):
    return read_paragraphs(docx.Document(io.BytesIO(contract_bytes)))


def test_exact_match_across_runs(paragraphs):
    m = locate("ninety (90) days", paragraphs, clause=3)
    assert m.status is MatchStatus.FOUND and m.method == "exact"
    assert m.matched_text == "ninety (90) days"


def test_normalized_match_maps_back_to_original_text(paragraphs):
    m = locate("Supplier's total liability", paragraphs)
    assert m.status is MatchStatus.FOUND and m.method == "normalized"
    assert m.matched_text == "Supplier’s total liability"


def test_repeated_phrase_is_ambiguous_without_clause(paragraphs):
    m = locate("thirty (30) days", paragraphs)
    assert m.status is MatchStatus.AMBIGUOUS


def test_clause_hint_disambiguates(paragraphs):
    m = locate("thirty (30) days", paragraphs, clause=6)
    assert m.status is MatchStatus.FOUND
    assert "respond" in m.paragraph.text


def test_fuzzy_needs_high_similarity(paragraphs):
    m = locate("This Agreement is governed by the law of England & Wales.", paragraphs)
    assert m.status is MatchStatus.FOUND and m.method == "fuzzy" and m.score >= 0.9
    assert m.matched_text == "This Agreement is governed by the laws of England and Wales."


def test_invented_text_is_not_found(paragraphs):
    m = locate("The Client waives all rights to audit the Supplier.", paragraphs)
    assert m.status is MatchStatus.NOT_FOUND


def test_unknown_clause_is_not_found(paragraphs):
    assert locate("anything", paragraphs, clause=42).status is MatchStatus.NOT_FOUND


def test_arabic_match_includes_trailing_tanween(paragraphs):
    m = locate("خلال تسعين يوما", paragraphs, clause=7)
    assert m.status is MatchStatus.FOUND
    assert m.matched_text.endswith("ـاً")


@pytest.mark.parametrize("text,number", [
    ("Clause 3 – Payment", 3), ("ARTICLE 12. Notices", 12), ("Section 2", 2),
    ("البند الخامس", 5), ("المادة الثالثة", 3), ("المادة الأولى", 1), ("البند 9 – أحكام عامة", 9), ("Payment", None),
])
def test_clause_headings(text, number):
    assert clause_number_of_heading(text) == number
