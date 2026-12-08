"""Pipeline phases: lock (revisions) → validate → approve (per locale) → build (ADR-0005)."""

from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

from .hashing import item_hash, locale_hash, localized_texts, map_localized
from .markdown_subset import disallowed
from .model import KINDS, Content, Problem, load, read_yaml, singular

SCHEMA_VERSION = "1.2.0"
DEFAULT_SCHEMA = Path(__file__).resolve().parents[3] / "contracts" / "content" / "content.schema.json"
REQUIRED_TEXT = {"disciplines": ["title"], "equipment": ["title"], "exercises": ["title", "summary"], "sessions": ["title"], "courses": ["title"]}
DESCRIPTION_FIELDS = ("description",)


# ---------- lock: revisions are maintained by the tool, never by hand ----------

def read_lock(root: Path) -> dict:
    p = root / "content.lock.yaml"
    data = read_yaml(p) if p.is_file() else None
    return data if isinstance(data, dict) and isinstance(data.get("items"), dict) else {"items": {}}


def write_yaml(path: Path, data: Any) -> None:
    class Dumper(yaml.SafeDumper):
        pass

    def str_rep(d, s):
        style = "|" if "\n" in s else None
        return d.represent_scalar("tag:yaml.org,2002:str", s, style=style)

    Dumper.add_representer(str, str_rep)
    with path.open("w", encoding="utf-8") as f:
        yaml.dump(data, f, Dumper=Dumper, allow_unicode=True, sort_keys=False, width=1000)


def lock(content: Content) -> list[str]:
    """Bumps revisions of changed items. Returns human-readable changes."""
    current = read_lock(content.root)["items"]
    out: dict[str, dict] = {}
    changes: list[str] = []
    for kind, item in content.all_items():
        h = item_hash(item)
        prev = current.get(item["id"])
        if prev is None:
            out[item["id"]] = {"kind": kind, "slug": item["slug"], "revision": 1, "hash": h}
            changes.append(f"new {singular(kind)} {item['slug']} r1")
        elif prev.get("hash") != h:
            rev = int(prev.get("revision", 0)) + 1
            out[item["id"]] = {"kind": kind, "slug": item["slug"], "revision": rev, "hash": h}
            changes.append(f"changed {singular(kind)} {item['slug']} r{rev}")
        else:
            out[item["id"]] = {**prev, "slug": item["slug"], "kind": kind}
    for gone in set(current) - set(out):
        changes.append(f"removed {current[gone].get('slug')} (use status: retired instead of deleting)")
    write_yaml(content.root / "content.lock.yaml", {"items": dict(sorted(out.items()))})
    return changes


def revisions(content: Content) -> tuple[dict[str, int], list[Problem]]:
    locked = read_lock(content.root)["items"]
    revs: dict[str, int] = {}
    problems: list[Problem] = []
    for _, item in content.all_items():
        entry = locked.get(item["id"])
        if entry is None or entry.get("hash") != item_hash(item):
            problems.append(Problem("error", str(content.files[item["id"]].relative_to(content.root)), "changed since the last `psc lock`"))
            revs[item["id"]] = int(entry.get("revision", 0)) + 1 if entry else 1
        else:
            revs[item["id"]] = int(entry["revision"])
    return revs, problems


# ---------- approvals: per locale, bound to the hash ----------

def read_approvals(root: Path) -> list[dict]:
    p = root / "approvals.yaml"
    data = read_yaml(p) if p.is_file() else None
    return list(data.get("approvals", [])) if isinstance(data, dict) else []


@dataclass(frozen=True)
class LocaleStatus:
    status: str  # approved | stale | draft | missing


def locale_status(content: Content, kind: str, item: dict, locale: str, approvals: list[dict]) -> str:
    if any(locale not in (item.get(f) or {}) for f in REQUIRED_TEXT[kind]):
        return "missing"
    mine = [a for a in approvals if a.get("id") == item["id"] and a.get("locale") == locale]
    if not mine:
        return "draft"
    h = locale_hash(item, locale)
    return "approved" if any(a.get("hash") == h for a in mine) else "stale"


def status(content: Content) -> list[dict]:
    approvals = read_approvals(content.root)
    return [
        {
            "kind": kind,
            "slug": item["slug"],
            "id": item["id"],
            "locales": {l: locale_status(content, kind, item, l, approvals) for l in content.locales},
        }
        for kind, item in content.all_items()
    ]


def approve(content: Content, targets: list[str], locales: list[str], by: str, now: dt.datetime | None = None) -> list[str]:
    """Records approvals for the current text of the given items (slugs or ids; 'all') and locales."""
    known = {key for _, item in content.all_items() for key in (item["slug"], item["id"])}
    unknown = [t for t in targets if t != "all" and t not in known]
    if unknown:  # a typo or a list passed as one word must not approve nothing and say nothing
        raise ValueError(f"unknown items: {', '.join(unknown)}")
    approvals = read_approvals(content.root)
    at = (now or dt.datetime.now(dt.UTC)).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    done: list[str] = []
    for kind, item in content.all_items():
        if "all" not in targets and item["slug"] not in targets and item["id"] not in targets:
            continue
        for locale in locales:
            st = locale_status(content, kind, item, locale, approvals)
            if st == "missing":
                done.append(f"skip {item['slug']} {locale}: required text missing")
                continue
            if st == "approved":
                continue
            approvals = [a for a in approvals if not (a.get("id") == item["id"] and a.get("locale") == locale)]
            approvals.append({"id": item["id"], "slug": item["slug"], "locale": locale, "hash": locale_hash(item, locale), "by": by, "at": at})
            done.append(f"approved {item['slug']} {locale}")
    approvals.sort(key=lambda a: (a["slug"], a["locale"]))
    write_yaml(content.root / "approvals.yaml", {"approvals": approvals})
    return done


# ---------- validation ----------

def _variant_cycles(content: Content) -> list[Problem]:
    ex = {e["id"]: e for e in content.items["exercises"]}
    problems = []
    for key in ("easierVariant", "harderVariant"):
        for start in ex:
            seen, cur = {start}, ex[start].get(key)
            while cur in ex:
                if cur in seen:
                    problems.append(Problem("error", ex[start]["slug"], f"{key} chain forms a cycle"))
                    break
                seen.add(cur)
                cur = ex[cur].get(key)
    return problems


def validate(content: Content, schema_path: Path = DEFAULT_SCHEMA) -> list[Problem]:
    problems = list(content.problems)
    _, lock_problems = revisions(content)
    problems += lock_problems
    problems += _variant_cycles(content)
    for kind, item in content.all_items():
        where = item["slug"]
        if item["id"] in (item.get("leadsInto") or []):
            problems.append(Problem("error", where, "an exercise cannot lead into itself"))
        for path, texts in localized_texts(item):
            for locale in content.locales:
                if locale not in texts:
                    problems.append(Problem("warning", f"{where} {path}", f"no {locale} text"))
            for locale in texts:
                if locale not in content.locales:
                    problems.append(Problem("warning", f"{where} {path}", f"{locale} is not a bundle locale"))
        for f in DESCRIPTION_FIELDS:
            for locale, text in (item.get(f) or {}).items():
                bad = disallowed(text)
                if bad:
                    problems.append(Problem("error", f"{where} {f}.{locale}", f"markdown outside the subset: {', '.join(bad)}"))
    # The whole thing, as it would be published with every text, must satisfy the schema.
    bundle, _ = assemble(content, drafts=True, version="2000-01-01.1", generated_at="2000-01-01T00:00:00Z")
    validator = Draft202012Validator(json.loads(schema_path.read_text(encoding="utf-8")))
    for err in sorted(validator.iter_errors(bundle), key=lambda e: list(e.absolute_path)):
        path = "/".join(str(p) for p in err.absolute_path)
        problems.append(Problem("error", f"schema {path}", err.message[:300]))
    return problems


# ---------- build ----------

def _publishable(item: dict) -> dict:
    """After unapproved locales are cut out, drop texts, links and media left without any text."""
    out = {k: v for k, v in item.items() if not (isinstance(v, dict) and not v and k != "extensions")}
    if "resources" in out:
        out["resources"] = [r for r in out["resources"] if r.get("title")]
    if "media" in out:
        out["media"] = [m for m in out["media"] if m.get("alt")]
    return out


def assemble(content: Content, drafts: bool, version: str, generated_at: str) -> tuple[dict, list[Problem]]:
    revs, _ = revisions(content)
    approvals = read_approvals(content.root)
    problems: list[Problem] = []
    out: dict[str, list[dict]] = {k: [] for k in KINDS}
    included: set[str] = set()
    for kind, item in content.all_items():
        ok = [l for l in content.locales if drafts or locale_status(content, kind, item, l, approvals) == "approved"]
        if not ok:
            continue
        published = _publishable(map_localized(item, lambda m, keep=set(ok): {k: v for k, v in m.items() if k in keep}))
        published = {"id": item["id"], "slug": item["slug"], "revision": revs[item["id"]], **{k: v for k, v in published.items() if k not in ("id", "slug")}}
        out[kind].append(published)
        included.add(item["id"])

    def need(ref: str | None, where: str) -> None:
        if ref and ref in content.kinds and ref not in included:
            problems.append(Problem("error", where, f"refers to {content.files[ref].stem}, which has no approved locale"))

    for e in out["exercises"]:
        need(e.get("discipline"), e["slug"])
        for k in ("easierVariant", "harderVariant"):
            need(e.get(k), e["slug"])
        for t in e.get("leadsInto", []) + e.get("equipment", []):
            need(t, e["slug"])
    for s in out["sessions"]:
        for b in s.get("blocks", []):
            need(b.get("exercise"), s["slug"])
    for c in out["courses"]:
        for sid in c.get("sessions", []):
            need(sid, c["slug"])

    used_media = {m["key"] for e in out["exercises"] for m in e.get("media", [])}
    m = content.manifest
    manifest: dict[str, Any] = {
        "id": m.get("id"),
        "version": version,
        "schemaVersion": SCHEMA_VERSION,
        "publisher": m.get("publisher"),
        "license": m.get("license"),
        "dependsOn": m.get("dependsOn", []),
        "generatedAt": generated_at,
    }
    if drafts:
        # Visible in the published file: this build includes texts nobody has approved yet.
        manifest["extensions"] = {"powerspot.build": {"drafts": True}}
    bundle = {
        "bundle": manifest,
        "locales": content.locales,
        **{k: v for k, v in out.items() if v or k != "equipment"},  # optional: absent = nothing needed
        "media": [content.media[k].asset() for k in sorted(used_media)],
    }
    return bundle, problems


def default_version(today: dt.date | None = None) -> str:
    return f"{(today or dt.datetime.now(dt.UTC).date()).isoformat()}.1"


def generated_now() -> str:
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    t = dt.datetime.fromtimestamp(int(epoch), dt.UTC) if epoch else dt.datetime.now(dt.UTC)
    return t.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def build(content: Content, out_dir: Path, drafts: bool, version: str, schema_path: Path = DEFAULT_SCHEMA) -> list[Problem]:
    problems = [p for p in validate(content, schema_path) if p.level == "error"]
    if problems:
        return problems
    bundle, problems = assemble(content, drafts, version, generated_now())
    if problems:
        return problems
    validator = Draft202012Validator(json.loads(schema_path.read_text(encoding="utf-8")))
    errors = list(validator.iter_errors(bundle))
    if errors:
        return [Problem("error", "build", e.message[:300]) for e in errors]
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "bundle.json").write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    media_dir = out_dir / "media"
    for asset in bundle["media"]:
        target = media_dir / asset["key"]
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(content.media[asset["key"]].path, target)
    return []


# ---------- authoring ----------

TEMPLATES: dict[str, dict] = {
    "disciplines": {"title": None},
    "equipment": {"title": None},
    "exercises": {"discipline": "", "difficulty": 1, "title": None, "summary": None, "description": None, "dosage": {"measure": "reps", "amount": 10}},
    "sessions": {"kind": "full", "title": None, "summary": None, "blocks": []},
    "courses": {"title": None, "summary": None, "sessions": []},
}


def new_item(root: Path, kind: str, slug: str) -> Path:
    content_locales = (read_yaml(root / "bundle.yaml") or {}).get("locales", [])
    path = root / kind / f"{slug}.yaml"
    if path.exists():
        raise FileExistsError(path)
    body: dict[str, Any] = {"id": str(uuid.uuid7()), "slug": slug, "status": "active"}
    for k, v in TEMPLATES[kind].items():
        body[k] = {l: "" for l in content_locales} if v is None else v
    path.parent.mkdir(parents=True, exist_ok=True)
    write_yaml(path, body)
    return path


__all__ = ["load", "lock", "status", "approve", "validate", "build", "new_item", "default_version"]
