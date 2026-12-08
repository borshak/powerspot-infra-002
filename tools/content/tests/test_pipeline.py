import json
import shutil
import struct
from pathlib import Path

import pytest

from powerspot_content import pipeline
from powerspot_content.markdown_subset import disallowed
from powerspot_content.model import load
from powerspot_content.cli import main

REPO = Path(__file__).resolve().parents[3]
CONTENT = REPO / "content"
CASES = json.loads((REPO / "contracts/content/examples/markdown-cases.json").read_text(encoding="utf-8"))["cases"]


@pytest.fixture
def content_dir(tmp_path: Path) -> Path:
    """A copy of our content with no approvals: tests set up the approval state they check."""
    d = tmp_path / "content"
    shutil.copytree(CONTENT, d)
    (d / "approvals.yaml").unlink(missing_ok=True)
    return d


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, old
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


@pytest.mark.parametrize("case", CASES, ids=[c["md"][:30] for c in CASES])
def test_markdown_subset_agrees_with_shared_cases(case):
    assert disallowed(case["md"]) == case["disallowed"]


def test_our_content_is_clean():
    problems = pipeline.validate(load(CONTENT))
    assert [str(p) for p in problems] == []


def test_lock_bumps_revision_only_for_changed_items(content_dir):
    c = load(content_dir)
    cat_cow = next(i for _, i in c.all_items() if i["slug"] == "cat-cow")
    before = pipeline.read_lock(content_dir)["items"][cat_cow["id"]]["revision"]
    edit(content_dir / "exercises/cat-cow.yaml", "amount: 6", "amount: 8")
    assert pipeline.validate(load(content_dir))  # stale lock is an error
    changes = pipeline.lock(load(content_dir))
    assert changes == [f"changed exercise cat-cow r{before + 1}"]
    assert pipeline.validate(load(content_dir)) == []


def test_approval_is_bound_to_the_text_of_its_locale(content_dir):
    c = load(content_dir)
    pipeline.approve(c, ["all"], ["uk-UA", "en-US"], by="tester")
    st = {r["slug"]: r["locales"] for r in pipeline.status(load(content_dir))}
    assert st["cat-cow"] == {"uk-UA": "approved", "ru-RU": "draft", "en-US": "approved", "es-ES": "draft"}

    edit(content_dir / "exercises/cat-cow.yaml", "en-US: Cat-cow", "en-US: Cat and cow")
    pipeline.lock(load(content_dir))
    st = {r["slug"]: r["locales"] for r in pipeline.status(load(content_dir))}
    assert st["cat-cow"]["en-US"] == "stale"  # only the edited locale needs a new look
    assert st["cat-cow"]["uk-UA"] == "approved"

    edit(content_dir / "exercises/cat-cow.yaml", "amount: 6", "amount: 7")
    pipeline.lock(load(content_dir))
    st = {r["slug"]: r["locales"] for r in pipeline.status(load(content_dir))}
    assert st["cat-cow"]["uk-UA"] == "stale"  # a non-text change concerns every locale


def test_build_publishes_only_approved_locales(content_dir, tmp_path):
    pipeline.approve(load(content_dir), ["all"], ["en-US"], by="tester")
    out = tmp_path / "out"
    assert pipeline.build(load(content_dir), out, drafts=False, version="2026-11-29.1") == []
    bundle = json.loads((out / "bundle.json").read_text(encoding="utf-8"))
    titles = [e["title"] for e in bundle["exercises"]]
    assert titles and all(set(t) == {"en-US"} for t in titles)
    assert "extensions" not in bundle["bundle"]


def test_approve_refuses_unknown_items_and_writes_nothing(content_dir):
    before = (content_dir / "approvals.yaml").read_text(encoding="utf-8") if (content_dir / "approvals.yaml").exists() else None
    with pytest.raises(ValueError, match="cat-cow half-forward-fold"):
        pipeline.approve(load(content_dir), ["cat-cow half-forward-fold"], ["en-US"], by="tester")  # one word, as an unsplit shell variable
    after = (content_dir / "approvals.yaml").read_text(encoding="utf-8") if (content_dir / "approvals.yaml").exists() else None
    assert after == before


def test_build_refuses_references_to_unpublished_items(content_dir, tmp_path):
    c = load(content_dir)
    targets = [item["slug"] for kind, item in c.all_items() if item["slug"] != "half-forward-fold"]
    pipeline.approve(c, targets, ["en-US"], by="tester")
    problems = pipeline.build(load(content_dir), tmp_path / "out", drafts=False, version="2026-11-29.1")
    assert any("half-forward-fold" in str(p) for p in problems)


def test_drafts_build_is_marked(content_dir, tmp_path):
    assert pipeline.build(load(content_dir), tmp_path / "out", drafts=True, version="2026-11-29.1") == []
    bundle = json.loads((tmp_path / "out/bundle.json").read_text(encoding="utf-8"))
    assert bundle["bundle"]["extensions"] == {"powerspot.build": {"drafts": True}}
    assert len(bundle["exercises"]) == len(list((content_dir / "exercises").glob("*.yaml")))  # every one, approved or not


def test_unknown_slug_and_variant_cycle_are_errors(content_dir):
    edit(content_dir / "sessions/desk-break.yaml", "exercise: shoulder-circles", "exercise: shoulder-circlez")
    edit(content_dir / "exercises/half-forward-fold.yaml", "harderVariant: forward-fold", "harderVariant: forward-fold\neasierVariant: forward-fold")
    pipeline.lock(load(content_dir))
    msgs = [str(p) for p in pipeline.validate(load(content_dir))]
    assert any("unknown exercise 'shoulder-circlez'" in m for m in msgs)
    assert any("easierVariant chain forms a cycle" in m for m in msgs)


def test_markdown_outside_the_subset_is_rejected(content_dir):
    edit(content_dir / "exercises/forward-fold.yaml", "### Technique", "# Technique\n\n    <script>x</script>")
    pipeline.lock(load(content_dir))
    msgs = [str(p) for p in pipeline.validate(load(content_dir))]
    assert any("forward-fold description.en-US" in m and "heading1" in m for m in msgs)


def test_media_gets_a_content_hash_key_and_dimensions(content_dir, tmp_path):
    gif = b"GIF89a" + struct.pack("<HH", 320, 240) + b"\x00" * 20
    (content_dir / "media/neck.gif").write_bytes(gif)
    edit(content_dir / "exercises/neck-rolls.yaml", "file: neck-rolls.webm", "file: neck.gif")
    pipeline.lock(load(content_dir))
    out = tmp_path / "out"
    assert pipeline.build(load(content_dir), out, drafts=True, version="2026-11-29.1") == []
    bundle = json.loads((out / "bundle.json").read_text(encoding="utf-8"))
    (asset,) = [a for a in bundle["media"] if a["key"].endswith(".gif")]
    neck = next(e for e in bundle["exercises"] if e["slug"] == "neck-rolls")
    assert neck["media"][0]["key"] == asset["key"]
    assert asset["key"].startswith("sha256/") and asset["key"].endswith(".gif")
    assert (asset["width"], asset["height"], asset["contentType"]) == (320, 240, "image/gif")
    assert (out / "media" / asset["key"]).read_bytes() == gif


def test_webm_media_is_typed_and_sized_from_the_container(content_dir, tmp_path):
    pipeline.lock(load(content_dir))
    out = tmp_path / "out"
    assert pipeline.build(load(content_dir), out, drafts=True, version="2026-12-06.1") == []
    bundle = json.loads((out / "bundle.json").read_text(encoding="utf-8"))
    assert bundle["bundle"]["schemaVersion"] == "1.2.0"
    webm = [a for a in bundle["media"] if a["key"].endswith(".webm")]
    assert webm and all(a["contentType"] == "video/webm" and (a["width"], a["height"]) == (640, 480) for a in webm)


def test_svg_media_is_typed_sized_and_checked_for_active_content(content_dir, tmp_path):
    # another publisher's SVG illustration: typed, sized, and refused when it carries anything active
    (content_dir / "media/neck-rolls.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="320" height="240" viewBox="0 0 320 240"><path d="M0 0L1 1"/></svg>')
    edit(content_dir / "exercises/neck-rolls.yaml", "file: neck-rolls.webm", "file: neck-rolls.svg")
    pipeline.lock(load(content_dir))
    out = tmp_path / "out"
    assert pipeline.build(load(content_dir), out, drafts=True, version="2026-12-05.1") == []
    bundle = json.loads((out / "bundle.json").read_text(encoding="utf-8"))
    svg = [a for a in bundle["media"] if a["key"].endswith(".svg")]
    assert svg and all(a["contentType"] == "image/svg+xml" and (a["width"], a["height"]) == (320, 240) for a in svg)

    (content_dir / "media/neck-rolls.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" onload="x()"><script>x</script></svg>')
    pipeline.lock(load(content_dir))
    msgs = [str(p) for p in pipeline.validate(load(content_dir))]
    assert any("neck-rolls.svg" in m and "<script>" in m for m in msgs)
    assert any("neck-rolls.svg" in m and "event handler" in m for m in msgs)


def test_new_creates_an_item_with_uuid7_and_all_locales(content_dir):
    assert main(["--content", str(content_dir), "new", "exercises", "plank"]) == 0
    text = (content_dir / "exercises/plank.yaml").read_text(encoding="utf-8")
    assert "id: " in text and "uk-UA: ''" in text and "es-ES: ''" in text
    pipeline.lock(load(content_dir))
    msgs = [str(p) for p in pipeline.validate(load(content_dir))]
    assert any("plank" in m and "unknown discipline" in m for m in msgs)


def test_every_demo_exercise_has_an_illustration_with_alt_in_all_locales():
    c = load(CONTENT)
    for e in c.items["exercises"]:
        assert e.get("media"), e["slug"]
        assert set(e["media"][0]["alt"]) == set(c.locales), e["slug"]
        assert c.media[e["media"][0]["key"]].width == 640  # the app's WebM


def test_contract_example_bundle_satisfies_the_schema():
    from jsonschema import Draft202012Validator

    schema = json.loads((REPO / "contracts/content/content.schema.json").read_text(encoding="utf-8"))
    example = json.loads((REPO / "contracts/content/examples/minimal-bundle.json").read_text(encoding="utf-8"))
    assert [e.message for e in Draft202012Validator(schema).iter_errors(example)] == []


def test_equipment_is_referenced_by_slug_and_published_only_when_there_is_some(content_dir, tmp_path):
    ex = next(p for p in (content_dir / "exercises").glob("*.yaml") if "equipment:" in p.read_text(encoding="utf-8"))
    edit(ex, "equipment:\n- ", "equipment:\n- no-such-")
    assert any("unknown equipment" in str(p) for p in pipeline.validate(load(content_dir)))
    edit(ex, "equipment:\n- no-such-", "equipment:\n- ")

    pipeline.lock(load(content_dir))
    assert pipeline.build(load(content_dir), tmp_path / "with", drafts=True, version="2026-01-01.1") == []
    bundle = json.loads((tmp_path / "with/bundle.json").read_text(encoding="utf-8"))
    ids = {e["id"] for e in bundle["equipment"]}
    assert ids and all(set(e.get("equipment", [])) <= ids for e in bundle["exercises"])

    # a publisher without equipment: the optional array is absent, the bundle still satisfies the schema
    shutil.rmtree(content_dir / "equipment")
    for p in (content_dir / "exercises").glob("*.yaml"):
        text = p.read_text(encoding="utf-8")
        if "equipment:" in text:
            lines = text.split("\n")
            i = lines.index("equipment:")
            del lines[i : i + 2]
            p.write_text("\n".join(lines), encoding="utf-8")
    pipeline.lock(load(content_dir))
    assert pipeline.build(load(content_dir), tmp_path / "without", drafts=True, version="2026-01-01.1") == []
    assert "equipment" not in json.loads((tmp_path / "without/bundle.json").read_text(encoding="utf-8"))


def test_the_publisher_orders_items_in_bundle_yaml(content_dir, tmp_path):
    manifest = content_dir / "bundle.yaml"
    last = sorted(p.stem for p in (content_dir / "sessions").glob("*.yaml"))[-1]
    manifest.write_text(manifest.read_text(encoding="utf-8") + f"order:\n  sessions:\n  - {last}\n", encoding="utf-8")
    assert pipeline.build(load(content_dir), tmp_path / "b", drafts=True, version="2026-01-01.1") == []
    bundle = json.loads((tmp_path / "b/bundle.json").read_text(encoding="utf-8"))
    slugs = [s["slug"] for s in bundle["sessions"]]
    assert slugs[0] == last and slugs[1:] == sorted(slugs[1:])  # the rest by slug
    assert "order" not in bundle["bundle"]  # authoring, not published

    manifest.write_text(manifest.read_text(encoding="utf-8") + "  - no-such-session\n", encoding="utf-8")
    assert any("unknown session 'no-such-session'" in str(p) for p in pipeline.validate(load(content_dir)))
