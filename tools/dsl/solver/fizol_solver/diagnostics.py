"""Diagnostics shared by every solver stage: machine-readable for the LLM loop, readable for people."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field


@dataclass
class Diagnostic:
    level: str  # error | warning | info
    where: str  # key / phase name
    code: str  # e.g. balance.fall, contact.gap, floor.penetration
    message: str
    data: dict = field(default_factory=dict)


class Diagnostics:
    def __init__(self) -> None:
        self.items: list[Diagnostic] = []

    def add(self, level: str, where: str, code: str, message: str, **data) -> None:
        self.items.append(Diagnostic(level, where, code, message, data))

    def error(self, where: str, code: str, message: str, **data) -> None:
        self.add("error", where, code, message, **data)

    def warning(self, where: str, code: str, message: str, **data) -> None:
        self.add("warning", where, code, message, **data)

    def info(self, where: str, code: str, message: str, **data) -> None:
        self.add("info", where, code, message, **data)

    @property
    def errors(self) -> list[Diagnostic]:
        return [d for d in self.items if d.level == "error"]

    def as_json(self) -> list[dict]:
        """schema/report.schema.json `diagnostic`: plain JSON, no infinities (a pose without support)."""
        return [{**asdict(d), "data": {k: _plain(v) for k, v in d.data.items()}} for d in self.items]

    def render(self) -> str:
        return "\n".join(f"{d.level}: [{d.where}] {d.code}: {d.message}" for d in self.items)


def _plain(value):
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if hasattr(value, "tolist"):  # numpy scalars and arrays
        return _plain(value.tolist())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value
