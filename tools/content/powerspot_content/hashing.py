"""Canonical forms and hashes. Approval is bound to a per-locale hash (ADR-0005 D2)."""

import hashlib
import json
import re
from typing import Any

LOCALE_RE = re.compile(r"^[a-z]{2,3}-[A-Z]{2}$")


def canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def sha256(text: str | bytes) -> str:
    data = text.encode() if isinstance(text, str) else text
    return hashlib.sha256(data).hexdigest()


def is_localized(value: Any) -> bool:
    return isinstance(value, dict) and bool(value) and all(LOCALE_RE.match(k) for k in value)


def map_localized(obj: Any, f) -> Any:
    """Applies f to every LocalizedText map inside obj; returns a new structure."""
    if is_localized(obj):
        return f(obj)
    if isinstance(obj, dict):
        return {k: map_localized(v, f) for k, v in obj.items()}
    if isinstance(obj, list):
        return [map_localized(v, f) for v in obj]
    return obj


def item_hash(item: dict) -> str:
    """Hash of everything but the revision: any change bumps the revision (ADR-0001 D4)."""
    return sha256(canonical({k: v for k, v in item.items() if k != "revision"}))


def locale_hash(item: dict, locale: str) -> str:
    """Hash of the item with every text reduced to one locale: what a translator approves."""
    reduced = map_localized(
        {k: v for k, v in item.items() if k != "revision"},
        lambda m: {locale: m[locale]} if locale in m else {},
    )
    return sha256(canonical(reduced))


def localized_texts(obj: Any, path: str = "$"):
    """Yields (path, map) for every LocalizedText in obj."""
    if is_localized(obj):
        yield path, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from localized_texts(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from localized_texts(v, f"{path}[{i}]")
