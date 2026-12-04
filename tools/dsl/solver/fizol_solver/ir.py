"""Parser stage: `.fizol` → IR via the Fizol parser CLI (`fizol ir <file>`), ADR-0009 D5."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

PARSER_CLI = Path(__file__).resolve().parents[2] / "parser" / "dist" / "cli.js"


class ParserUnavailable(RuntimeError):
    pass


def parse_file(path: Path) -> dict:
    """Returns `{ir, warnings, errors}` exactly as the parser prints it."""
    node = shutil.which("node")
    if node is None:
        raise ParserUnavailable("node is not on PATH")
    if not PARSER_CLI.exists():
        raise ParserUnavailable(f"{PARSER_CLI} is missing: run `npm ci && npm run build` in tools/dsl/parser")
    proc = subprocess.run([node, str(PARSER_CLI), "ir", str(path)], capture_output=True, text=True)
    if proc.returncode not in (0, 1):
        raise ParserUnavailable(proc.stderr.strip() or f"parser exited with {proc.returncode}")
    return json.loads(proc.stdout)
