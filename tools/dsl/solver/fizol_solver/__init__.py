"""Fizol solver: IR → solved key poses → frames, with diagnostics (ADR-0009 D4, D5)."""

from .pipeline import Result, solve_document, solve_ir

__all__ = ["Result", "solve_document", "solve_ir"]
