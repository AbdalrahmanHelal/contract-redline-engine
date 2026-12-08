"""Model proposes, code decides: safe tracked-change redlines for .docx contracts."""
from .finder import JsonFinder, OpenAIFinder
from .matcher import Match, MatchStatus, locate
from .verify import VerificationReport, verify
from .writer import Finding, Result, apply_redlines

__all__ = ["Finding", "Result", "apply_redlines", "verify", "VerificationReport",
           "locate", "Match", "MatchStatus", "JsonFinder", "OpenAIFinder"]
