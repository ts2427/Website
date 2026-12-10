"""Check every local link, image and #anchor in the built site (site review 11, E7). Run from CI after the build:

    python tools/check_links.py .

Exits non-zero, listing each problem, if a local target (page, file, image, srcset entry) is missing or a #fragment
has no matching id. Links to other sites are not fetched; links to this site's own domain are checked as local.
"""
import os
import re
import sys
from html.parser import HTMLParser
from urllib.parse import unquote, urlparse

ROOT = sys.argv[1] if len(sys.argv) > 1 else "."
OWN = {"timothydspivey.com", "www.timothydspivey.com"}
SKIP_SCHEMES = ("mailto", "tel", "data", "javascript")


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.ids = [], set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        if tag == "a" and a.get("name"):
            self.ids.add(a["name"])
        if tag == "link" and a.get("rel") not in ("canonical", "icon", "alternate"):
            return                                  # preconnect, stylesheet: external services
        for key in ("href", "src", "action"):
            if a.get(key):
                self.links.append((a[key], self.getpos()[0]))
        for part in (a.get("srcset") or "").split(","):
            if part.strip():
                self.links.append((part.split()[0], self.getpos()[0]))


def resolve(page, path):
    target = unquote(path.lstrip("/") if path.startswith("/") else os.path.join(os.path.dirname(page), path))
    candidates = ([os.path.join(target, "index.html")] if target in ("", ".") or target.endswith("/")
                  else [target, target + ".html", os.path.join(target, "index.html")])
    for c in candidates:
        c = os.path.normpath(c)
        if os.path.isfile(os.path.join(ROOT, c)):
            return c
    return None


def main():
    pages = {}
    for d, dirs, files in os.walk(ROOT):
        dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("__pycache__", "tests", "tools")]
        for f in files:
            if f.endswith(".html"):
                path = os.path.join(d, f)
                parser = Page()
                with open(path, encoding="utf-8") as fh:
                    parser.feed(fh.read())
                pages[os.path.normpath(os.path.relpath(path, ROOT))] = parser

    bad = []
    for page, parser in sorted(pages.items()):
        for url, line in parser.links:
            u = urlparse(url.strip())
            if u.scheme in SKIP_SCHEMES:
                continue
            if u.scheme or url.startswith("//"):
                if u.netloc not in OWN:
                    continue
            if not u.path:
                if u.fragment and u.fragment not in parser.ids:
                    bad.append(f"{page}:{line} missing #{u.fragment}")
                continue
            target = resolve(page, u.path)
            if not target:
                bad.append(f"{page}:{line} missing {url}")
            elif u.fragment and target in pages and u.fragment not in pages[target].ids:
                bad.append(f"{page}:{line} missing anchor {url}")
    print("\n".join(bad) or f"OK: {len(pages)} pages, every local link, image and anchor found")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
