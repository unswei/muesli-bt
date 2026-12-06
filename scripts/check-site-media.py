#!/usr/bin/env python3
"""Check local video, poster and source URLs as resolved from rendered Pages HTML."""

import argparse
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit


class MediaLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if (tag, name) in {("video", "src"), ("video", "poster"), ("source", "src")}:
                self.links.append((self.getpos()[0], value or ""))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path, help="rendered MkDocs site directory")
    parser.add_argument("--base-path", default="/", help="URL path where the site is published")
    args = parser.parse_args()
    root = args.site.resolve()
    base = "/" + args.base_path.strip("/")
    pages = sorted(root.rglob("*.html"))
    if not pages:
        parser.error(f"no rendered HTML pages under {root}")

    errors = []
    for page in pages:
        html = page.read_text(encoding="utf-8")
        if "<video" not in html.lower() and "<source" not in html.lower():
            continue
        links = MediaLinks()
        links.feed(html)
        links.close()
        page_url = base.rstrip("/") + "/" + page.relative_to(root).as_posix()
        for line, src in links.links:
            url = urlsplit(urljoin(page_url, src))
            if url.scheme or url.netloc:
                continue
            try:
                relative = Path(unquote(url.path)).relative_to(base)
                target = (root / relative).resolve()
                if target.is_relative_to(root) and target.is_file() and urlsplit(src).path:
                    continue
            except ValueError:
                pass  # A root-relative reference escaped the published project.
            errors.append(f"{page.relative_to(root)}:{line}: missing local media: {src!r}")
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print("rendered media links ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
