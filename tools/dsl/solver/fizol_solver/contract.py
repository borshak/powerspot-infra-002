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

# Versions of the stage contracts (spec/FIZOL.md §0). Each is semver; a minor of 0.x may change the shape.
IR_VERSIONS = ("0.2", "0.3", "0.4")  # Fizol language versions (major.minor) whose IR this solver reads: ir.schema.json
FRAMES_VERSION = "0.3.0"  # frames.schema.json: the solver → renderers contract
REPORT_VERSION = "0.3.0"  # report.schema.json: `fizol-build --json` → the author (0.3: an object with a version)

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


__all__ = ["FRAMES_VERSION", "IR_VERSIONS", "REPORT_VERSION", "SCHEMA_DIR", "check", "problems", "validator"]
