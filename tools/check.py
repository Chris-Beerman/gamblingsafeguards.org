#!/usr/bin/env python3
"""Check the built site in docs/ before committing.

    python3 build.py && python3 tools/check.py

Standard library only. Verifies that every internal link and anchor resolves,
every page parses with balanced tags, structured data and the feed are valid,
images have alt text, no template placeholder leaked, and each page has one h1,
a title and a description of sensible length.
"""
import json
import re
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
problems = []


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.ids, self.links, self.h1, self.errors = [], set(), [], 0, []
        self.ld, self._in_ld, self.external = [], False, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            if a["id"] in self.ids:
                self.errors.append(f'duplicate id "{a["id"]}"')
            self.ids.add(a["id"])
        if tag == "h1":
            self.h1 += 1
        if tag == "img" and not a.get("alt"):
            self.errors.append(f'img without alt: {a.get("src")}')
        for key in ("href", "src"):
            v = a.get(key)
            if v and v.startswith("/") and not v.startswith("//"):
                self.links.append(v)
            elif v and v.startswith("http"):
                self.external.append(v)
                if " " in v:
                    self.errors.append(f"space in URL: {v}")
        if tag == "script" and a.get("type") == "application/ld+json":
            self._in_ld = True
            self.ld.append("")
        if tag not in VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag == "script":
            self._in_ld = False
        if tag in VOID:
            return
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"</{tag}> closes <{self.stack[-1] if self.stack else 'nothing'}> near line {self.getpos()[0]}")
            if tag in self.stack:
                while self.stack and self.stack.pop() != tag:
                    pass
        else:
            self.stack.pop()

    def handle_data(self, data):
        if self._in_ld:
            self.ld[-1] += data


def main() -> None:
    pages = {}
    for f in sorted(DOCS.rglob("*.html")):
        text = f.read_text()
        p = Page()
        p.feed(text)
        rel = "/" + str(f.relative_to(DOCS))
        pages[rel] = p
        errs = list(p.errors)
        if p.stack:
            errs.append("unclosed: " + ", ".join(p.stack))
        if p.h1 != 1:
            errs.append(f"{p.h1} h1 elements")
        if re.search(r"{{[\w-]+}}", text):
            errs.append("template placeholder left in page")
        title = re.search(r"<title>(.*?)</title>", text, re.S)
        desc = re.search(r'<meta name="description" content="(.*?)"', text, re.S)
        if not title or not 15 <= len(title.group(1)) <= 110:
            errs.append(f"title length {len(title.group(1)) if title else 0}")
        if not desc or not 40 <= len(desc.group(1)) <= 320:
            errs.append(f"description length {len(desc.group(1)) if desc else 0}")
        for block in p.ld:
            try:
                json.loads(block)
            except ValueError as e:
                errs.append(f"structured data does not parse: {e}")
        problems.extend(f"{rel}: {e}" for e in errs)

    for rel, p in pages.items():
        for link in p.links:
            path, _, frag = link.partition("#")
            target = DOCS / path.lstrip("/")
            if path.endswith("/"):
                target = target / "index.html"
            if not target.exists():
                problems.append(f"{rel}: broken link {link}")
            elif frag:
                key = "/" + str(target.relative_to(DOCS))
                if key in pages and frag not in pages[key].ids:
                    problems.append(f"{rel}: missing anchor {link}")

    try:
        feed = ET.parse(DOCS / "changes" / "feed.xml")
        n = len(feed.getroot().findall("{http://www.w3.org/2005/Atom}entry"))
        if not n:
            problems.append("feed.xml has no entries")
        ET.parse(DOCS / "sitemap.xml")
    except ET.ParseError as e:
        problems.append(f"XML does not parse: {e}")

    external = sorted({u for p in pages.values() for u in p.external})
    print(f"{len(pages)} pages, {sum(len(p.links) for p in pages.values())} internal links, "
          f"{len(external)} distinct external links")
    if problems:
        print("\n".join(problems))
        sys.exit(1)
    print("all checks passed")


if __name__ == "__main__":
    main()
