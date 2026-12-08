"""Model proposes, code decides: safe tracked-change redlines and Arabic/English
consistency checks for .docx contracts."""
from .finder import JsonFinder, OpenAIFinder
from .matcher import Match, MatchStatus, locate
from .verify import VerificationReport, verify
from .writer import Finding, Result, apply_redlines

__all__ = ["Finding", "Result", "apply_redlines", "verify", "VerificationReport", "locate", "Match",
           "MatchStatus", "JsonFinder", "OpenAIFinder", "check_bilingual", "BilingualReport"]


def __getattr__(name: str):
    # Imported lazily so `python -m redline.bilingual` runs without a double import.
    if name in ("check_bilingual", "BilingualReport"):
        from . import bilingual
        return bilingual.check if name == "check_bilingual" else bilingual.BilingualReport
    raise AttributeError(name)
