"""The stage contracts (ADR-0009 D5) as the solver sees them: tools/dsl/schema/*.schema.json.

The solver checks what it receives (the parser's output) and what it hands on (frames). A rewrite of
any stage is checked against the same schemas and the golden fixtures in tools/dsl/golden.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "schema"

FRAMES_VERSION = "0.1.0"  # frames.schema.json: the solver → renderers contract

CONTRACTS = ("ir", "frames", "report")


@cache
def validator(contract: str) -> Draft202012Validator:
    if contract not in CONTRACTS:
        raise ValueError(f"unknown contract {contract!r}; known: {', '.join(CONTRACTS)}")
    schema = json.loads((SCHEMA_DIR / f"{contract}.schema.json").read_text())
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def problems(contract: str, doc) -> list[str]:
    """Readable violations, each with the JSON path where it happened; empty when the document fits."""
    errors = sorted(validator(contract).iter_errors(doc), key=lambda e: list(e.absolute_path))
    return [f"{'/'.join(str(p) for p in e.absolute_path) or '(root)'}: {e.message}" for e in errors]


def check(contract: str, doc) -> None:
    found = problems(contract, doc)
    if found:
        raise ValueError(f"{contract} contract violated: " + "; ".join(found[:5]))


__all__ = ["FRAMES_VERSION", "SCHEMA_DIR", "check", "problems", "validator"]
