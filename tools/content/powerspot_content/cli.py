"""psc — PowerSpot content CLI.

    psc --content DIR new exercises cat-cow
    psc --content DIR lock
    psc --content DIR status
    psc --content DIR validate
    psc --content DIR approve --locale uk-UA --by NAME (all | SLUG ...)
    psc --content DIR build --out OUT [--drafts] [--version 2026-11-29.1]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import pipeline
from .model import KINDS, ContentError, load

ICONS = {"approved": "✓", "stale": "~", "draft": "·", "missing": "✗"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="psc", description="PowerSpot content pipeline")
    ap.add_argument("--content", type=Path, default=Path("content"), help="content directory (default: ./content)")
    ap.add_argument("--schema", type=Path, default=pipeline.DEFAULT_SCHEMA)
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new", help="create an item with a fresh UUIDv7")
    n.add_argument("kind", choices=KINDS)
    n.add_argument("slug")
    sub.add_parser("lock", help="bump revisions of changed items")
    sub.add_parser("status", help="per-locale approval status")
    sub.add_parser("validate", help="check sources: references, lock, markdown subset, schema")
    a = sub.add_parser("approve", help="approve current texts per locale")
    a.add_argument("targets", nargs="+", help="slugs or ids, or 'all'")
    a.add_argument("--locale", action="append", required=True)
    a.add_argument("--by", required=True, help="who approves (a person)")
    b = sub.add_parser("build", help="publish a bundle")
    b.add_argument("--out", type=Path, required=True)
    b.add_argument("--drafts", action="store_true", help="include unapproved texts (marked in the manifest)")
    b.add_argument("--version", default=None)
    args = ap.parse_args(argv)

    try:
        if args.cmd == "new":
            print(pipeline.new_item(args.content, args.kind, args.slug))
            return 0
        content = load(args.content)
        if args.cmd == "lock":
            for c in pipeline.lock(content) or ["nothing changed"]:
                print(c)
            return 0
        if args.cmd == "status":
            rows = pipeline.status(content)
            locales = content.locales
            print(f"{'kind':<11} {'slug':<28} " + " ".join(f"{l:<6}" for l in locales))
            for r in rows:
                print(f"{r['kind']:<11} {r['slug']:<28} " + " ".join(f"{ICONS[r['locales'][l]]:<6}" for l in locales))
            print("✓ approved  ~ stale (text changed)  · draft  ✗ required text missing")
            return 0
        if args.cmd == "validate":
            problems = pipeline.validate(content, args.schema)
            for p in problems:
                print(p)
            errors = sum(p.level == "error" for p in problems)
            print(f"{errors} error(s), {len(problems) - errors} warning(s)")
            return 1 if errors else 0
        if args.cmd == "approve":
            try:
                done = pipeline.approve(content, args.targets, args.locale, args.by)
            except ValueError as e:
                print(f"error: {e}", file=sys.stderr)
                return 1
            for line in done:
                print(line)
            return 0
        if args.cmd == "build":
            problems = pipeline.build(content, args.out, args.drafts, args.version or pipeline.default_version(), args.schema)
            for p in problems:
                print(p)
            if problems:
                return 1
            import json

            built = json.loads((args.out / "bundle.json").read_text(encoding="utf-8"))
            counts = {k: len(built.get(k, [])) for k in KINDS}
            print(f"built {args.out / 'bundle.json'}" + (" (drafts included)" if args.drafts else ""))
            print(", ".join(f"{v} {k}" for k, v in counts.items()))
            if sum(counts.values()) == 0:
                print("note: nothing is approved yet — the bundle is empty (use --drafts for a preview build)")
            return 0
    except (ContentError, FileExistsError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
