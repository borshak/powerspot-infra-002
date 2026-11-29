"""Restricted Markdown subset (docs/specs/rich-text.md).

Reports disallowed nodes with the same names the client core uses (mdast names), so both sides can be
checked against contracts/content/examples/markdown-cases.json.
"""

from urllib.parse import urlparse

from markdown_it import MarkdownIt

_md = MarkdownIt("commonmark")
# markdown-it silently drops javascript:/data: links; we want to see them and reject them explicitly.
_md.validateLink = lambda url: True
MAX_LIST_DEPTH = 2


def is_allowed_href(href: str) -> bool:
    try:
        u = urlparse(href)
    except ValueError:
        return False
    return u.scheme == "https" and bool(u.netloc)


def disallowed(markdown: str) -> list[str]:
    env: dict = {}
    tokens = _md.parse(markdown, env)
    found: set[str] = set()
    if env.get("references"):
        found |= {"definition", "linkReference"}
    depth = 0
    for t in tokens:
        if t.type in ("bullet_list_open", "ordered_list_open"):
            depth += 1
            if depth > MAX_LIST_DEPTH:
                found.add("listDepth")
        elif t.type in ("bullet_list_close", "ordered_list_close"):
            depth -= 1
        elif t.type == "heading_open" and t.tag not in ("h3", "h4"):
            found.add(f"heading{t.tag[1:]}")
        elif t.type == "html_block":
            found.add("html")
        elif t.type in ("fence", "code_block"):
            found.add("code")
        elif t.type == "hr":
            found.add("thematicBreak")
        elif t.type == "inline":
            for c in t.children or []:
                if c.type == "html_inline":
                    found.add("html")
                elif c.type == "image":
                    found.add("image")
                elif c.type == "code_inline":
                    found.add("inlineCode")
                elif c.type == "link_open" and not is_allowed_href(str(c.attrGet("href") or "")):
                    found.add("linkScheme")
    return sorted(found)
