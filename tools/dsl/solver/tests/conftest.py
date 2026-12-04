import json
import shutil
import subprocess
from pathlib import Path

import pytest

from fizol_solver.ir import PARSER_CLI

ROOT = Path(__file__).resolve().parents[4]  # repository root
MOTIONS = ROOT / "content" / "motions"


@pytest.fixture(scope="session", autouse=True)
def parser_built():
    if not PARSER_CLI.exists():
        pytest.skip("Fizol parser is not built: npm ci && npm run build in tools/dsl/parser")
    if shutil.which("node") is None:
        pytest.skip("node is not on PATH")


@pytest.fixture
def doc(tmp_path):
    def write(body: str, start: str = "standing", name: str = "t.fizol") -> Path:
        path = tmp_path / name
        path.write_text(f'fizol exercise "T"\n  rig humanoid\n  pose start = {start}\n{body}  repeat 1\n')
        return path

    return write
