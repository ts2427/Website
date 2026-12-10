"""Site-wide checks on the built pages (run `python site.py --build` first). Standard library only:

    python -m unittest discover -s tests
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAV = ["Research", "Teaching", "Portfolio", "Writing", "CV", "Contact"]
DISCLAIMER = "Views are my own. Public data only; no employer data or input."
PAGES = ["index.html", "portfolio.html", "retention-playbook.html", "blog/index.html"] + \
        sorted(str(p.relative_to(ROOT)).replace("\\", "/") for p in (ROOT / "blog").glob("*.html")
               if p.name != "index.html")


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def nav_labels(html: str) -> list[list[str]]:
    lists = re.findall(r'<ul class="nav-links">(.*?)</ul>', html, re.S)
    menus = re.findall(r'<details class="nav-menu">.*?<ul>(.*?)</ul>', html, re.S)
    return [re.findall(r"<a [^>]*>([^<]*)</a>", block) for block in lists + menus]


class Structure(unittest.TestCase):
    def test_nav_on_every_page(self):
        for rel in PAGES:
            navs = nav_labels(read(rel))
            self.assertEqual(len(navs), 2, f"{rel}: bar and menu")
            for labels in navs:
                self.assertEqual(labels, NAV, rel)

    def test_one_disclaimer_in_every_footer(self):
        for rel in PAGES:
            html = read(rel)
            footer = html[html.rindex("<footer"):]
            self.assertEqual(footer.count(DISCLAIMER), 1, rel)
            self.assertEqual(html.count(DISCLAIMER), 1, f"{rel}: disclaimer outside the footer")

    def test_form_notice_only_where_there_is_a_form(self):
        for rel in PAGES:
            html = read(rel)
            has_form = "<form" in html
            self.assertEqual("FormSubmit" in html[html.rindex("<footer"):], has_form, rel)

    def test_home_structure(self):
        html = read("index.html")
        self.assertNotIn('id="applied"', html)
        self.assertEqual(html.count('class="essay-abstract"'), 3, "full abstracts only under Dissertation")
        for n in (1, 2, 3):
            self.assertIn(f'href="#essay-{n}"', html)
            self.assertIn(f'id="essay-{n}"', html)
        self.assertEqual(html.count("1,054"), 1, "breach counts only in the job market paper abstract")
        self.assertIn('href="portfolio" class="btn btn-outline">Data portfolio</a>', html)
        self.assertIn('href="portfolio#pf-wtngd"', html)
        body = html[html.index("<body"):]
        body = body[:body.rindex("<footer")]
        self.assertEqual(body.count("scholar.google.com"), 1, "one Google Scholar link in the body")
        self.assertEqual(body.count('href="https://orcid.org'), 1, "one ORCID link in the body")

    def test_blog_index_one_link_per_card(self):
        html = read("blog/index.html")
        for card in re.findall(r'<div class="post-card">(.*?)\n    </div>\n  ', html, re.S):
            self.assertEqual(len(re.findall(r"<a ", card)), 1)


if __name__ == "__main__":
    unittest.main()
