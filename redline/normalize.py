"""Text normalisation that remembers where every character came from.

A model quoting a contract rarely reproduces it byte for byte: it straightens
curly quotes, collapses double spaces, drops an Arabic tatweel or a diacritic.
To find such a quote we compare *normalised* text, but every edit must land on
the *original* characters. `normalize_with_map` therefore returns, for each
character of the normalised string, the index of the original character it
came from.

Only conservative folds are applied, all of which a lawyer would agree do not
change meaning: whitespace, quote and dash styles, Unicode compatibility forms,
and Arabic presentation details (tatweel, diacritics, alef/yaa variants).
"""
from __future__ import annotations

import unicodedata

_QUOTES = {
    "‘": "'", "’": "'", "‚": "'", "‛": "'",
    "“": '"', "”": '"', "„": '"', "‟": '"',
    "«": '"', "»": '"',
}
_DASHES = {"‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-", "−": "-"}
_ARABIC_FOLD = {"أ": "ا", "إ": "ا", "آ": "ا",  # alef variants -> bare alef
                "ى": "ي",                                            # alef maqsura -> yaa
                "ـ": ""}                                                   # tatweel removed
_ARABIC_DIACRITICS = set(chr(c) for c in range(0x064B, 0x0653)) | {"ٰ"}


def _fold_char(ch: str) -> str:
    if ch in _QUOTES:
        return _QUOTES[ch]
    if ch in _DASHES:
        return _DASHES[ch]
    if ch in _ARABIC_FOLD:
        return _ARABIC_FOLD[ch]
    if ch in _ARABIC_DIACRITICS:
        return ""
    if ch.isspace():
        return " "
    return unicodedata.normalize("NFKC", ch).lower()


def normalize_with_map(text: str) -> tuple[str, list[int]]:
    """Return (normalised_text, index_map) where index_map[i] is the position in
    `text` of the character that produced normalised_text[i]. Runs of whitespace
    collapse to one space; leading/trailing whitespace is dropped."""
    out: list[str] = []
    idx: list[int] = []
    for i, ch in enumerate(text):
        folded = _fold_char(ch)
        for f in folded:
            if f == " " and (not out or out[-1] == " "):
                continue
            out.append(f)
            idx.append(i)
    while out and out[-1] == " ":
        out.pop()
        idx.pop()
    return "".join(out), idx


def normalize(text: str) -> str:
    return normalize_with_map(text)[0]


def extend_over_dropped(text: str, end: int) -> int:
    """Move `end` past characters normalisation removed (diacritics, tatweel), so
    an edit ending on "يوما" also takes the tanween in "يوماً" with it."""
    while end < len(text) and _fold_char(text[end]) == "":
        end += 1
    return end
