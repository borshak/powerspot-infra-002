"""Loading a content directory and resolving slug references into ids (ADR-0005 D1).

Layout of a content directory (any publisher, not only ours):

    bundle.yaml            id, publisher {id, name}, license, locales, dependsOn?,
                           order? {kind: [slug, …]} — the publisher's order (ADR-0005 D5)
    disciplines/*.yaml     one item per file
    equipment/*.yaml       what exercises need besides the body (optional)
    exercises/*.yaml
    sessions/*.yaml
    courses/*.yaml
    media/                 illustration files referenced by exercises
    content.lock.yaml      revisions and hashes, maintained by `psc lock`
    approvals.yaml         per-locale approvals, maintained by `psc approve`
"""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .hashing import is_localized, map_localized, sha256

UUID7_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
KINDS = ("disciplines", "equipment", "exercises", "sessions", "courses")
MEDIA_TYPES = {
    ".gif": "image/gif",
    ".png": "image/png",
    ".apng": "image/apng",
    ".webp": "image/webp",
    ".avif": "image/avif",
    ".svg": "image/svg+xml",
    ".webm": "video/webm",  # schema 1.2.0: the app's media format (WebM/VP9, may carry alpha)
}

# An SVG reaches people through <img> (no scripts run there), but a file opened on its own is a
# document of our origin: it must not carry anything active or reach outside (ADR-0008 CSP).
SVG_FORBIDDEN = [
    (re.compile(rb"<\s*script", re.I), "a <script> element"),
    (re.compile(rb"<\s*foreignObject", re.I), "a <foreignObject> element"),
    (re.compile(rb"\son[a-z]+\s*=", re.I), "an event handler attribute"),
    (re.compile(rb"javascript:", re.I), "a javascript: URL"),
    (re.compile(rb"(?:xlink:)?href\s*=\s*[\"'](?!#)", re.I), "a reference outside the file (href)"),
    (re.compile(rb"url\(\s*[\"']?(?!#)", re.I), "a reference outside the file (url())"),
    (re.compile(rb"<!DOCTYPE|<!ENTITY", re.I), "a DTD or an entity"),
    (re.compile(rb"@import", re.I), "a CSS @import"),
]
SVG_SIZE_RE = re.compile(rb"<svg\b[^>]*?\swidth=\"(\d+)\"[^>]*?\sheight=\"(\d+)\"", re.S)


def svg_problems(data: bytes) -> list[str]:
    if not data.lstrip().startswith(b"<svg"):
        return ["not an SVG document (must start with <svg)"]
    return [f"SVG contains {what}" for rx, what in SVG_FORBIDDEN if rx.search(data)]


def singular(kind: str) -> str:
    return kind if kind == "equipment" else kind[:-1]


class ContentError(Exception):
    pass


@dataclass
class Problem:
    level: str  # "error" | "warning"
    where: str
    message: str

    def __str__(self) -> str:
        return f"{self.level}: {self.where}: {self.message}"


@dataclass
class Media:
    key: str
    path: Path
    content_type: str
    bytes: int
    width: int | None
    height: int | None

    def asset(self) -> dict:
        out: dict[str, Any] = {"key": self.key, "contentType": self.content_type, "bytes": self.bytes}
        if self.width:
            out["width"] = self.width
        if self.height:
            out["height"] = self.height
        return out


@dataclass
class Content:
    root: Path
    manifest: dict
    items: dict[str, list[dict]]  # kind -> resolved items (ids, not slugs), without revision
    files: dict[str, Path]  # item id -> source file
    kinds: dict[str, str]  # item id -> kind
    media: dict[str, Media]  # key -> media
    problems: list[Problem] = field(default_factory=list)

    @property
    def locales(self) -> list[str]:
        return list(self.manifest.get("locales", []))

    def all_items(self):
        for kind in KINDS:
            for item in self.items[kind]:
                yield kind, item


def read_yaml(path: Path) -> Any:
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def image_size(data: bytes, suffix: str) -> tuple[int | None, int | None]:
    if suffix == ".gif" and data[:3] == b"GIF" and len(data) >= 10:
        return struct.unpack("<HH", data[6:10])
    if suffix in (".png", ".apng") and data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return struct.unpack(">II", data[16:24])
    if suffix == ".svg" and (m := SVG_SIZE_RE.search(data)):
        return int(m.group(1)), int(m.group(2))
    if suffix == ".webm":
        return _webm_size(data)
    return None, None


# EBML (Matroska/WebM): Segment → Tracks → TrackEntry → Video → PixelWidth / PixelHeight
_EBML_PATH = (0x18538067, 0x1654AE6B, 0xAE, 0xE0)
_PIXEL_WIDTH, _PIXEL_HEIGHT = 0xB0, 0xBA


def _vint(data: bytes, at: int, keep_marker: bool) -> tuple[int, int]:
    """An EBML variable-length integer at `at`: (value, length). IDs keep their marker bit."""
    first = data[at]
    length = 1
    while length <= 8 and not first & (0x80 >> (length - 1)):
        length += 1
    if length > 8 or at + length > len(data):
        raise ValueError("bad EBML")
    value = first if keep_marker else first & (0xFF >> length)
    for b in data[at + 1:at + length]:
        value = (value << 8) | b
    return value, length


def _webm_size(data: bytes) -> tuple[int | None, int | None]:
    """The first video track's frame size, read from the container (no decoding)."""
    def children(start: int, end: int):
        at = start
        while at < end:
            eid, n = _vint(data, at, True)
            size, m = _vint(data, at + n, False)
            body = at + n + m
            yield eid, body, min(body + size, end)
            at = body + size

    try:
        span = [(0, len(data))]
        for wanted in _EBML_PATH:
            span = [(b, e) for s, t in span for eid, b, e in children(s, t) if eid == wanted]
            if not span:
                return None, None
        found = {eid: int.from_bytes(data[b:e], "big") for eid, b, e in children(*span[0]) if eid in (_PIXEL_WIDTH, _PIXEL_HEIGHT)}
        return found.get(_PIXEL_WIDTH), found.get(_PIXEL_HEIGHT)
    except (ValueError, IndexError):
        return None, None


def _strip_empty_texts(obj: Any) -> Any:
    """Empty strings in a LocalizedText mean "not written yet": they are dropped."""
    return map_localized(obj, lambda m: {k: v for k, v in m.items() if isinstance(v, str) and v.strip()})


def _drop_empty_maps(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _drop_empty_maps(v) for k, v in obj.items() if not (isinstance(v, dict) and not v and k != "extensions")}
    if isinstance(obj, list):
        return [_drop_empty_maps(v) for v in obj]
    return obj


def load(root: Path) -> Content:
    root = Path(root)
    if not (root / "bundle.yaml").is_file():
        raise ContentError(f"{root}: bundle.yaml not found")
    manifest = read_yaml(root / "bundle.yaml") or {}
    problems: list[Problem] = []

    raw: dict[str, list[tuple[Path, dict]]] = {k: [] for k in KINDS}
    for kind in KINDS:
        d = root / kind
        if not d.is_dir():
            continue
        for path in sorted(d.glob("*.yaml")):
            data = read_yaml(path)
            if not isinstance(data, dict):
                problems.append(Problem("error", str(path), "not a mapping"))
                continue
            raw[kind].append((path, data))

    # Identity and slug maps per kind.
    slug_to_id: dict[str, dict[str, str]] = {k: {} for k in KINDS}
    files: dict[str, Path] = {}
    kinds: dict[str, str] = {}
    for kind in KINDS:
        for path, data in raw[kind]:
            iid, slug = data.get("id"), data.get("slug")
            where = str(path.relative_to(root))
            if not isinstance(iid, str) or not UUID7_RE.match(iid):
                problems.append(Problem("error", where, "id must be a lowercase UUIDv7 (use `psc new`)"))
                continue
            if not isinstance(slug, str):
                problems.append(Problem("error", where, "slug is required"))
                continue
            if iid in files:
                problems.append(Problem("error", where, f"duplicate id {iid} (also in {files[iid].relative_to(root)})"))
                continue
            if slug in slug_to_id[kind]:
                problems.append(Problem("error", where, f"duplicate {kind} slug {slug!r}"))
                continue
            if path.stem != slug:
                problems.append(Problem("warning", where, f"file name differs from slug {slug!r}"))
            slug_to_id[kind][slug] = iid
            files[iid] = path
            kinds[iid] = kind

    def ref(kind: str, value: Any, where: str) -> Any:
        if isinstance(value, str) and UUID7_RE.match(value):
            if value not in kinds:
                problems.append(Problem("warning", where, f"{value} is not in this content; it must come from a dependency"))
            return value
        if isinstance(value, str) and value in slug_to_id[kind]:
            return slug_to_id[kind][value]
        problems.append(Problem("error", where, f"unknown {singular(kind)} {value!r}"))
        return value

    media: dict[str, Media] = {}

    def media_ref(m: dict, where: str) -> dict:
        file = m.get("file")
        path = root / "media" / str(file)
        if not file or not path.is_file():
            problems.append(Problem("error", where, f"media file {file!r} not found in media/"))
            return {k: v for k, v in m.items() if k != "file"}
        suffix = path.suffix.lower()
        if suffix not in MEDIA_TYPES:
            problems.append(Problem("error", where, f"unsupported media type {suffix}"))
        data = path.read_bytes()
        if suffix == ".svg":
            for problem in svg_problems(data):
                problems.append(Problem("error", where, f"media {file}: {problem}"))
        key = f"sha256/{sha256(data)}{suffix}"
        w, h = image_size(data, suffix)
        media[key] = Media(key, path, MEDIA_TYPES.get(suffix, "application/octet-stream"), len(data), w, h)
        return {"key": key, **{k: v for k, v in m.items() if k != "file"}}

    items: dict[str, list[dict]] = {k: [] for k in KINDS}
    for kind in KINDS:
        for path, data in raw[kind]:
            iid = data.get("id")
            if files.get(iid) != path:
                continue
            where = str(path.relative_to(root))
            item = _drop_empty_maps(_strip_empty_texts(dict(data)))
            item.setdefault("status", "active")
            item.pop("revision", None)  # revisions live in the lock file
            if kind == "exercises":
                if "discipline" in item:
                    item["discipline"] = ref("disciplines", item["discipline"], f"{where}: discipline")
                for k in ("easierVariant", "harderVariant"):
                    if k in item:
                        item[k] = ref("exercises", item[k], f"{where}: {k}")
                if "equipment" in item:
                    item["equipment"] = [ref("equipment", v, f"{where}: equipment") for v in item["equipment"]]
                if "leadsInto" in item:
                    item["leadsInto"] = [ref("exercises", v, f"{where}: leadsInto") for v in item["leadsInto"]]
                if "media" in item:
                    item["media"] = [media_ref(m, f"{where}: media") for m in item["media"]]
            elif kind == "sessions":
                for i, b in enumerate(item.get("blocks", [])):
                    b["exercise"] = ref("exercises", b.get("exercise"), f"{where}: blocks[{i}]")
            elif kind == "courses":
                item["sessions"] = [ref("sessions", v, f"{where}: sessions") for v in item.get("sessions", [])]
            items[kind].append(item)

    _apply_order(manifest.get("order"), items, problems)

    for key in ("id", "publisher", "license", "locales"):
        if key not in manifest:
            problems.append(Problem("error", "bundle.yaml", f"{key} is required"))

    return Content(root, manifest, items, files, kinds, media, problems)


def _apply_order(order: Any, items: dict[str, list[dict]], problems: list[Problem]) -> None:
    """`order` in bundle.yaml: per kind, the slugs that come first, in this order; the rest follow by
    slug. Clients show and offer items in the bundle's array order (a newcomer's first session)."""
    if order is None:
        return
    if not isinstance(order, dict):
        problems.append(Problem("error", "bundle.yaml", "order must map a kind to a list of slugs"))
        return
    for kind, slugs in order.items():
        if kind not in KINDS or not isinstance(slugs, list):
            problems.append(Problem("error", "bundle.yaml", f"order.{kind}: expected one of {', '.join(KINDS)} with a list of slugs"))
            continue
        known = {i["slug"]: i for i in items[kind]}
        for slug in slugs:
            if slug not in known:
                problems.append(Problem("error", "bundle.yaml", f"order.{kind}: unknown {singular(kind)} {slug!r}"))
        first = [known[s] for s in dict.fromkeys(slugs) if s in known]
        items[kind] = first + [i for i in items[kind] if i["slug"] not in slugs]


def localized_fields(item: dict) -> list[tuple[str, dict]]:
    return [(k, v) for k, v in item.items() if is_localized(v)]
