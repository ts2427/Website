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
PAGES = ["index.html", "portfolio.html", "privacy.html", "retention-playbook.html", "blog/index.html"] + \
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
            if rel != "retention-playbook.html":   # the playbook's Disclosure bullet and closing line use it too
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



class Disclosure(unittest.TestCase):
    EMPLOYER_NOTE = "The author works for a US cable operator. Views are his own; no employer information was used."

    def test_employer_not_named_on_any_page(self):
        for rel in PAGES + ["blog/feed.xml", "sitemap.xml"]:
            self.assertNotRegex(read(rel), r"(?i)mediacom", rel)

    def test_employer_note_on_telecom_and_workplace_posts(self):
        flagged = {"gulf-coast-who-the-money-moves-through", "what-the-broadband-labels-revealed",
                   "the-dashboard-is-green"}
        for p in (ROOT / "blog").glob("*.html"):
            if p.name == "index.html":
                continue
            self.assertEqual(self.EMPLOYER_NOTE in p.read_text(encoding="utf-8"), p.stem in flagged, p.name)
        self.assertIn(self.EMPLOYER_NOTE, read("portfolio.html"), "fiber paper card")

    def test_privacy_link_in_every_footer(self):
        for rel in PAGES:
            html = read(rel)
            footer = html[html.rindex("<footer"):]
            self.assertRegex(footer, r'<a href="/?privacy">Privacy</a>', rel)
        self.assertIn('<p class="form-note">', read("index.html"))
        self.assertIn("<loc>https://timothydspivey.com/privacy</loc>", read("sitemap.xml"))
        privacy = read("privacy.html")
        for s in ("tools.google.com/dlpage/gaoptout", "FormSubmit", "_ga", "Google Fonts"):
            self.assertIn(s, privacy)
        self.assertNotIn("not shared", read("index.html"))

    def test_firm_only_in_contact(self):
        html = read("index.html")
        ld = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1)
        self.assertNotIn("thresholddatasciences.com", ld.split('"sameAs"')[1].split("]")[0])
        footer = html[html.rindex("<footer"):]
        self.assertNotIn("thresholddatasciences.com", footer)
        self.assertEqual(html.count('href="https://thresholddatasciences.com"'), 1)
        for rel in PAGES[1:]:
            self.assertNotIn('href="https://thresholddatasciences.com"', read(rel)[read(rel).rindex("<footer"):], rel)

    def test_form_topics(self):
        html = read("index.html")
        self.assertIn("<option>Media</option>", html)
        self.assertIn("<option>Industry research</option>", html)
        self.assertNotIn("<option>Industry or consulting</option>", html)

    def test_ai_line_on_home(self):
        self.assertIn("Some analysis code on this site was written with AI coding assistants under my direction.",
                      read("index.html"))

    def test_playbook_terms(self):
        html = read("retention-playbook.html")
        ld = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1)
        self.assertNotIn('"license"', ld)
        self.assertIn("This page is non-commercial research; results from KKBox and Orange Belgium data are not "
                      "offered or used for consulting.", html)
        self.assertIn("AI use: Analysis code was written with AI coding assistants", html)
        self.assertNotIn("Analysis built in Python from public data; no employer data.", html)


if __name__ == "__main__":
    unittest.main()
