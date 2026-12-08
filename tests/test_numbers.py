import pytest

from redline.numbers import extract, extract_arabic, extract_english, words_vs_digits


def values(facts):
    return sorted(str(f) for f in facts)


@pytest.mark.parametrize("text,expected", [
    ("within thirty (30) days of receipt", ["30 days"]),
    ("a fee of USD 150,000 (one hundred fifty thousand US dollars)", ["150,000 USD"]),
    ("capped at one hundred percent (100%) of fees", ["100%"]),
    ("late interest of 0.5% per week", ["0.5%"]),
    ("a term of two (2) years, renewing for 12 months", ["12 months", "2 years"]),
    ("delivery within ten (10) business days", ["10 business days"]),
    ("forty-five days", ["45 days"]),
    ("Clause 3 and Article 12", []),
])
def test_english(text, expected):
    assert sorted(set(values(extract_english(text)))) == expected


@pytest.mark.parametrize("text,expected", [
    ("خلال تسعين يوماً من تاريخ الاستلام", ["90 days"]),
    ("خلال ثلاثين (30) يوماً", ["30 days"]),
    ("خلال ١٠ أيام عمل", ["10 business days"]),
    ("غرامة ٥٪ سنوياً", ["5%"]),
    ("بنسبة خمسة في المائة", ["5%"]),
    ("مائة بالمائة (100%)", ["100%"]),
    ("مدة اثني عشر شهراً", ["12 months"]),
    ("مدة العقد سنتين", ["2 years"]),
    ("مدة العقد سنة واحدة", ["1 year"]),
    ("مبلغ مائة وخمسون ألف جنيه مصري", ["150,000 EGP"]),
    ("ثلاثمائة وخمسة وعشرون دولاراً", ["325 USD"]),
    ("ألفين وخمسمائة دولار", ["2,500 USD"]),
    ("١٥٠٬٠٠٠ جنيه", ["150,000 EGP"]),
    ("يلتزم أحد الطرفين بإخطار الطرف الآخر", []),
    ("البند الخامس", []),
])
def test_arabic(text, expected):
    assert sorted(set(values(extract_arabic(text)))) == expected


def test_comma_after_unit_does_not_hide_it():
    assert values(extract("إخطار مدته ستون يوماً، والتسليم خلال يومين.")) == ["2 days", "60 days"]


def test_spans_point_at_the_original_text_including_tanween():
    text = "تُسدد خلال تسعين يوماً من تاريخها"
    (fact,) = extract(text)
    assert text[fact.span[0]:fact.span[1]] == "تسعين يوماً"


def test_words_vs_digits_catches_disagreeing_amount():
    facts = extract("150,000 دولار أمريكي (فقط مائة ألف دولار أمريكي لا غير)")
    (pair,) = words_vs_digits(facts)
    assert {pair[0].value, pair[1].value} == {150_000, 100_000}


def test_words_vs_digits_quiet_when_they_agree():
    assert not words_vs_digits(extract("USD 150,000 (one hundred fifty thousand US dollars)"))
    assert not words_vs_digits(extract("مبلغ ١٥٠٬٠٠٠ جنيه (فقط مائة وخمسون ألف جنيه لا غير)"))
