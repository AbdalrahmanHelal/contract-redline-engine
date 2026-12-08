"""Pull the facts a contract's two language versions must agree on.

From a clause in English or Arabic this extracts every duration, percentage
and amount of money, whether it is written in digits ("90 days", "٩٠ يوماً"),
in words ("ninety days", "تسعين يوماً"), or both ("ninety (90) days",
"150,000 دولار (فقط مائة وخمسون ألف دولار لا غير)").

This is plain code on purpose: whether two numbers are equal is not a question
for a language model.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .normalize import extend_over_dropped, normalize_with_map


@dataclass(frozen=True)
class Fact:
    kind: str                                   # duration | percent | money
    value: float
    unit: str                                   # day | business_day | week | month | year | % | USD | EGP | EUR | SAR
    text: str = field(compare=False)            # the words it was read from
    form: str = field(default="digits", compare=False)   # digits | words
    pos: int = field(default=0, compare=False)  # character offset, for pairing digits with words
    span: tuple[int, int] = field(default=(0, 0), compare=False)  # where `text` sits in the original string

    @property
    def key(self) -> tuple[str, float, str]:
        return (self.kind, self.value, self.unit)

    def __str__(self) -> str:
        v = int(self.value) if self.value == int(self.value) else self.value
        if self.kind == "money":
            return f"{v:,} {self.unit}"
        if self.kind == "percent":
            return f"{v}%"
        name = self.unit.replace("_", " ")
        return f"{v} {name}{'s' if v != 1 else ''}"


_INDIC = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬", "0123456789.,")


def _to_float(digits: str) -> float:
    return float(digits.translate(_INDIC).replace(",", "").rstrip("."))


def _is_digits(tok: str) -> bool:
    return tok[0] in "0123456789٠١٢٣٤٥٦٧٨٩"


# ---------------------------------------------------------------- English ----

_EN_UNITS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90,
}
_EN_SCALES = {"hundred": 100, "thousand": 1_000, "million": 1_000_000}
_EN_UNIT_PATTERNS = [
    (r"business\s+days?|working\s+days?", "duration", "business_day"),
    (r"days?", "duration", "day"),
    (r"weeks?", "duration", "week"),
    (r"months?", "duration", "month"),
    (r"years?", "duration", "year"),
    (r"%|percent|per\s+cent", "percent", "%"),
    (r"(?:us\s+)?dollars?|usd", "money", "USD"),
    (r"(?:egyptian\s+)?pounds?|egp", "money", "EGP"),
    (r"euros?|eur", "money", "EUR"),
    (r"(?:saudi\s+)?riyals?|sar", "money", "SAR"),
]
_EN_CURRENCY_BEFORE = {"usd": "USD", "$": "USD", "egp": "EGP", "eur": "EUR", "€": "EUR", "sar": "SAR"}
_EN_TOKEN = re.compile(r"\d[\d,]*(?:\.\d+)?|[a-z]+(?:-[a-z]+)*|[%$€()]")


def _en_is_number_word(tok: str) -> bool:
    return all(p in _EN_UNITS or p in _EN_SCALES for p in tok.split("-"))


def _en_words_value(words: list[str]) -> float | None:
    total, current, seen = 0, 0, False
    for w in words:
        for part in w.split("-"):
            if part in _EN_UNITS:
                current += _EN_UNITS[part]
            elif part == "hundred":
                current = (current or 1) * 100
            elif part in ("thousand", "million"):
                total += (current or 1) * _EN_SCALES[part]
                current = 0
            elif part == "and":
                continue
            else:
                return None
            seen = True
    return float(total + current) if seen else None


def _en_unit_after(rest: str) -> tuple[str, str, int] | None:
    for pattern, kind, unit in _EN_UNIT_PATTERNS:
        m = re.match(rf"\s*(?:{pattern})(?![a-z])", rest)
        if m:
            return kind, unit, m.end()
    return None


def extract_english(text: str) -> list[Fact]:
    low = text.lower().replace("’", "'")
    toks = [(m.group(), m.start(), m.end()) for m in _EN_TOKEN.finditer(low)]
    facts: list[Fact] = []
    i = 0
    while i < len(toks):
        tok, start = toks[i][0], toks[i][1]
        found: list[tuple[float, str, int]] = []           # (value, form, pos)
        if _is_digits(tok):
            found.append((_to_float(tok), "digits", start))
            j = i + 1
        elif _en_is_number_word(tok):
            j, words = i, []
            while j < len(toks) and (_en_is_number_word(toks[j][0]) or (toks[j][0] == "and" and words)):
                words.append(toks[j][0])
                j += 1
            while words and words[-1] == "and":
                words.pop()
                j -= 1
            value = _en_words_value(words)
            if value is None:
                i += 1
                continue
            found.append((value, "words", start))
            # "ninety (90) days": the digits in brackets restate the words
            if j + 2 < len(toks) and toks[j][0] == "(" \
                    and _is_digits(toks[j + 1][0]) and toks[j + 2][0] == ")":
                found.append((_to_float(toks[j + 1][0]), "digits", toks[j + 1][1]))
                j += 3
        else:
            i += 1
            continue

        end = toks[j - 1][2]
        before = toks[i - 1][0] if i > 0 else ""
        if before in _EN_CURRENCY_BEFORE and found[0][1] == "digits":
            kind, unit, snippet_start = "money", _EN_CURRENCY_BEFORE[before], toks[i - 1][1]
        else:
            after = _en_unit_after(low[end:])
            if not after:
                i = j
                continue
            kind, unit, n = after
            end += n
            snippet_start = start
            # "ten percent (10%)", "thirty days (30)": digits restating the words after the unit
            m = re.match(r"\s*\((\d[\d,]*(?:\.\d+)?)\s*(%?)\)", low[end:])
            if m and found[-1][1] == "words" and (m.group(2) == "%") == (unit == "%"):
                found.append((_to_float(m.group(1)), "digits", end + m.start(1)))
                end += m.end()
                while j < len(toks) and toks[j][1] < end:
                    j += 1
        for value, form, pos in found:
            facts.append(Fact(kind, value, unit, text[snippet_start:end].strip(), form, pos, (snippet_start, end)))
        i = j
    return facts


# ----------------------------------------------------------------- Arabic ----
# Words are matched after normalize(): no diacritics or tatweel, bare alef, ى -> ي.

_AR_ONES = {
    "واحد": 1, "واحده": 1, "واحدة": 1, "احد": 1, "اثنان": 2, "اثنين": 2, "اثنا": 2, "اثني": 2,
    "اثنتان": 2, "اثنتين": 2, "ثلاث": 3, "ثلاثه": 3, "ثلاثة": 3, "اربع": 4, "اربعه": 4, "اربعة": 4,
    "خمس": 5, "خمسه": 5, "خمسة": 5, "ست": 6, "سته": 6, "ستة": 6, "سبع": 7, "سبعه": 7, "سبعة": 7,
    "ثمان": 8, "ثماني": 8, "ثمانيه": 8, "ثمانية": 8, "تسع": 9, "تسعه": 9, "تسعة": 9,
    "عشر": 10, "عشره": 10, "عشرة": 10,
}
_AR_TENS = {
    "عشرون": 20, "عشرين": 20, "ثلاثون": 30, "ثلاثين": 30, "اربعون": 40, "اربعين": 40,
    "خمسون": 50, "خمسين": 50, "ستون": 60, "ستين": 60, "سبعون": 70, "سبعين": 70,
    "ثمانون": 80, "ثمانين": 80, "تسعون": 90, "تسعين": 90,
}
_HUNDRED_WORDS = ("مائه", "مائة", "مئه", "مئة")
_AR_HUNDREDS = {w: 100 for w in _HUNDRED_WORDS} | {
    "مائتان": 200, "مائتين": 200, "مئتان": 200, "مئتين": 200}
for _word, _v in list(_AR_ONES.items()):
    if 3 <= _v <= 9:
        for _h in _HUNDRED_WORDS:
            _AR_HUNDREDS[_word.rstrip("هة") + _h] = _v * 100         # ثلاثمائة, خمسمائة ...
_AR_THOUSANDS = {"الف": 1_000, "الاف": 1_000, "الفا": 1_000, "مليون": 1_000_000,
                 "ملايين": 1_000_000, "مليونا": 1_000_000}
_AR_DUALS = {"الفان": 2_000, "الفين": 2_000, "مليونان": 2_000_000, "مليونين": 2_000_000}

_D, _P, _M = "duration", "percent", "money"
_AR_UNITS = {
    **dict.fromkeys(("يوم", "يوما", "ايام"), (_D, "day")),
    **dict.fromkeys(("اسبوع", "اسبوعا", "اسابيع"), (_D, "week")),
    **dict.fromkeys(("شهر", "شهرا", "اشهر", "شهور"), (_D, "month")),
    **dict.fromkeys(("سنه", "سنة", "سنوات", "سنين", "عام", "عاما", "اعوام"), (_D, "year")),
    **dict.fromkeys(("%", "٪", "بالمائه", "بالمائة", "بالمئه", "بالمئة"), (_P, "%")),
    **dict.fromkeys(("دولار", "دولارا", "دولارات"), (_M, "USD")),
    **dict.fromkeys(("جنيه", "جنيها", "جنيهات"), (_M, "EGP")),
    **dict.fromkeys(("يورو",), (_M, "EUR")),
    **dict.fromkeys(("ريال", "ريالا", "ريالات"), (_M, "SAR")),
}
# a dual noun is a count on its own: "يومين" = 2 days
_AR_DUAL_UNITS = {
    **dict.fromkeys(("يومان", "يومين"), (_D, "day")),
    **dict.fromkeys(("اسبوعان", "اسبوعين"), (_D, "week")),
    **dict.fromkeys(("شهران", "شهرين"), (_D, "month")),
    **dict.fromkeys(("سنتان", "سنتين", "عامان", "عامين"), (_D, "year")),
}
# letters only, so punctuation such as the Arabic comma never sticks to a word
_AR_TOKEN = re.compile(r"[0-9\u0660-\u0669][0-9\u0660-\u0669,\u066b\u066c.]*|[%\u066a]|[\u0621-\u063a\u0641-\u064a\u066e-\u06d3]+")


def _ar_number_word(tok: str) -> tuple[str, int] | None:
    candidates = [tok]
    if tok.startswith("و") and len(tok) > 2:                    # "وخمسون" = "and fifty"
        candidates.append(tok[1:])
    for word in candidates:
        for table, kind in ((_AR_ONES, "add"), (_AR_TENS, "add"), (_AR_HUNDREDS, "add"),
                            (_AR_THOUSANDS, "scale"), (_AR_DUALS, "dual")):
            if word in table:
                return kind, table[word]
    return None


def _ar_unit_at(toks, j) -> tuple[str, str, int] | None:
    if j >= len(toks):
        return None
    tok = toks[j][0]
    if tok in _AR_UNITS:
        kind, unit = _AR_UNITS[tok]
        if unit == "day" and j + 1 < len(toks) and toks[j + 1][0] == "عمل":
            return kind, "business_day", j + 2
        return kind, unit, j + 1
    if tok == "في" and j + 1 < len(toks) and toks[j + 1][0] in ("المائه", "المائة", "المئه", "المئة"):
        return _P, "%", j + 2
    return None


def extract_arabic(text: str) -> list[Fact]:
    norm, idx = normalize_with_map(text)

    def original(a: int, b: int) -> tuple[int, int]:      # normalised offsets -> offsets in `text`
        return idx[a], extend_over_dropped(text, idx[b - 1] + 1)
    toks = [(m.group(), m.start(), m.end()) for m in _AR_TOKEN.finditer(norm)]
    facts: list[Fact] = []
    i = 0
    while i < len(toks):
        tok, start = toks[i][0], toks[i][1]
        found: list[tuple[float, str, int]] = []
        j = i
        if _is_digits(tok):
            found.append((_to_float(tok), "digits", start))
            j = i + 1
        else:
            total, current = 0, 0
            while j < len(toks):
                hit = _ar_number_word(toks[j][0])
                if not hit:
                    break
                kind, v = hit
                if kind == "scale":
                    total += (current or 1) * v
                    current = 0
                elif kind == "dual":
                    total += v
                else:
                    current += v
                j += 1
            if j > i:
                found.append((float(total + current), "words", start))
                if j < len(toks) and _is_digits(toks[j][0]):          # "تسعين (90) يوما"
                    found.append((_to_float(toks[j][0]), "digits", toks[j][1]))
                    j += 1
            elif tok in _AR_UNITS and j + 1 < len(toks) and toks[j + 1][0] in ("واحد", "واحده", "واحدة"):
                kind, unit = _AR_UNITS[tok]                     # "سنة واحدة" = one year
                a, b = original(start, toks[j + 1][2])
                facts.append(Fact(kind, 1.0, unit, text[a:b], "words", a, (a, b)))
                i += 2
                continue
            elif tok in _AR_DUAL_UNITS:
                kind, unit = _AR_DUAL_UNITS[tok]
                a, b = original(start, toks[i][2])
                facts.append(Fact(kind, 2.0, unit, text[a:b], "words", a, (a, b)))
                i += 1
                continue
            else:
                i += 1
                continue
        unit = _ar_unit_at(toks, j)
        if unit:
            kind, name, j = unit
            # "مائة بالمائة (100%)": digits restating the words right after the unit
            if found[-1][1] == "words" and j < len(toks) and _is_digits(toks[j][0]):
                again = _ar_unit_at(toks, j + 1)
                if again and again[:2] == (kind, name):
                    found.append((_to_float(toks[j][0]), "digits", toks[j][1]))
                    j = again[2]
            a, b = original(start, toks[j - 1][2])
            if "(" in text[a:b] and text[b:b + 1] == ")":
                b += 1                                       # keep the closing bracket of "(100%)"
            for value, form, pos in found:
                facts.append(Fact(kind, value, name, text[a:b], form, idx[pos], (a, b)))
        i = max(j, i + 1)
    return facts


# ------------------------------------------------------------------ public ----

def is_arabic(text: str) -> bool:
    arabic = sum("؀" <= c <= "ۿ" for c in text)
    latin = sum(c.isascii() and c.isalpha() for c in text)
    return arabic > latin


def extract(text: str) -> list[Fact]:
    return extract_arabic(text) if is_arabic(text) else extract_english(text)


def words_vs_digits(facts: list[Fact], window: int = 60) -> list[tuple[Fact, Fact]]:
    """Amounts written twice in one sentence, once in digits and once in words,
    that disagree: "150,000 دولار (فقط مائة ألف دولار لا غير)"."""
    pairs = []
    ordered = sorted(facts, key=lambda f: f.pos)
    for a, b in zip(ordered, ordered[1:]):
        if (a.kind, a.unit) == (b.kind, b.unit) and {a.form, b.form} == {"digits", "words"} \
                and b.pos - a.pos <= window and a.value != b.value:
            pairs.append((a, b))
    return pairs
