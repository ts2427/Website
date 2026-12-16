"""Site-wide checks on the built pages (run `python site.py --build` first). Standard library only:

    python -m unittest discover -s tests
"""
from __future__ import annotations

import html as html_lib
import importlib.util
import re
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAV = ["Research", "Teaching", "Portfolio", "Writing", "CV", "Contact"]
DISCLAIMER = "Views are my own. Public or licensed research data only; no employer data or input."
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

    def test_home_facts(self):
        """Review of 15 Dec 2026: location, degree wording, one FormSubmit sentence, APA author lists."""
        html = read("index.html")
        self.assertIn('<div class="contact-label">Location</div>\n            <div class="contact-value">Pensacola, Florida</div>',
                      html)
        self.assertIn("BAS, Business and Management (Organizational Administration)", html)
        self.assertNotIn("BAS in Organizational Administration", html)
        self.assertEqual(html.count("relayed by FormSubmit"), 1, "the footer's copy only")
        self.assertIn("Spivey, T. D., &amp; McIlveene, T.", html)
        self.assertIn("Batchelor, J. H., Spivey, T. D., &amp; McIlveene, T.", html)

    def test_blog_index_one_link_per_card(self):
        html = read("blog/index.html")
        for card in re.findall(r'<div class="post-card">(.*?)\n    </div>\n  ', html, re.S):
            self.assertEqual(len(re.findall(r"<a ", card)), 1)



class Disclosure(unittest.TestCase):
    EMPLOYER_NOTE = "The author works for a US cable operator. Views are his own; no employer data or input was used."

    def test_employer_risk_wording(self):
        """Round 3, Step 2: no operational anecdotes; the broadband paper's sample excludes the employer (T2)."""
        home = " ".join(html_lib.unescape(re.sub(r"<[^>]+>", " ", read("index.html"))).split())
        self.assertNotIn("escalation calls", home)
        self.assertIn("workforce forecasts. That experience shapes which questions he asks.", home)
        self.assertIn("can erode trust and raise insider risk", home)
        line = ("Disclosure: the author works for a US cable operator. The analysis uses only public FCC, Census and "
                "HUD data.")
        self.assertIn(line, home)
        self.assertIn(line, html_lib.unescape(read("portfolio.html")))
        for rel in ("index.html", "portfolio.html", "static/data/portfolio.json", "content/papers.yaml"):
            self.assertNotIn("excluded from the sample", read(rel), rel)
        gulf = " ".join(read("blog/gulf-coast-who-the-money-moves-through.html").split())
        self.assertNotIn("in this region", gulf)
        self.assertNotIn("answers the phone", gulf)
        self.assertIn("from a national provider or a local one.", gulf)
        pf = html_lib.unescape(read("portfolio.html"))
        self.assertIn("S&P Global Market Intelligence Kagan's US industry estimate for Q3 2025", pf)
        self.assertIn("illustrative margins", pf)

    def test_employer_not_named_on_any_page(self):
        for rel in PAGES + ["blog/feed.xml", "sitemap.xml"]:
            self.assertNotRegex(read(rel), r"(?i)mediacom", rel)

    def test_employer_note_on_every_post(self):
        """Owner decision R4 (15 Dec 2026): the one employer line on all 12 posts, once each."""
        posts = [p for p in (ROOT / "blog").glob("*.html") if p.name != "index.html"]
        self.assertEqual(len(posts), 12)
        for p in posts:
            self.assertEqual(p.read_text(encoding="utf-8").count(self.EMPLOYER_NOTE), 1, p.name)
        pf = read("portfolio.html")
        self.assertIn('<p class="pf-foot">Each card names its data source; linked projects give full sources and '
                      'licences.</p>', pf)
        self.assertNotIn(self.EMPLOYER_NOTE, pf, "the footer disclaimer covers the portfolio (round 2)")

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

    def test_no_consulting_on_the_personal_site(self):
        """T3 (round 3): no consulting email or practice row, no "consulting" in the contact section."""
        html = read("index.html")
        self.assertNotRegex(html, r"(?i)consult")
        self.assertNotIn("thresholddatasciences.com", html)
        self.assertIn('<div class="contact-label">Students and teaching</div>', html)
        self.assertIn("Research collaboration, speaking or teaching — reach out.", html)
        for rel in PAGES[1:]:
            self.assertNotIn('href="https://thresholddatasciences.com"', read(rel)[read(rel).rindex("<footer"):], rel)

    def test_no_profile_level_github_link(self):
        """Tim, 15 Dec 2026: project repositories may be linked; the profile is not."""
        for rel in PAGES + ["404.html", "thanks.html", "threshold/index.html"]:
            self.assertNotRegex(read(rel), r'github\.com/ts2427/?"', rel)

    def test_form_topics(self):
        html = read("index.html")
        self.assertIn("<option>Media</option>", html)
        self.assertIn("<option>Industry research</option>", html)
        self.assertNotIn("<option>Industry or consulting</option>", html)

    def test_no_ai_line_on_site_pages(self):
        # removed at the author's request, 10 Dec 2026 (the playbook page carries its own statement)
        for rel in PAGES:
            if rel != "retention-playbook.html":
                self.assertNotRegex(read(rel), r"AI (coding )?assist", rel)

    def test_playbook_terms(self):
        html = read("retention-playbook.html")
        ld = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1)
        self.assertNotIn('"license"', ld)
        self.assertIn("This page is non-commercial research; results from KKBox and Orange Belgium data are not "
                      "offered or used for consulting.", html)
        self.assertIn("<li>AI use: ", html)   # the playbook's own statement is kept (its wording is the playbook's)
        self.assertNotIn("Analysis built in Python from public data; no employer data.", html)



class Essays(unittest.TestCase):
    """The series copies follow the consulting site's 14 Dec edits and the owner's decisions of 15 Dec 2026."""
    POSTS = sorted(p for p in (ROOT / "blog").glob("*.html") if p.name != "index.html")

    def test_no_carrier_names_closing_prompts_or_old_tag(self):
        banned = (r"(?i)comcast|at&amp;t|\bat&t|\bsonic\b|google fiber|millry|ardmore|the only kind|"
                  r"curious what others|genuine rethink|love to hear about it|what was the metric|"
                  r"largest broadband investment in american history|natural experiment")
        for p in self.POSTS + [ROOT / "blog" / "index.html", ROOT / "blog" / "feed.xml"]:
            text = p.read_text(encoding="utf-8")
            self.assertNotRegex(text, banned, p.name)
            self.assertNotIn("AI Governance", text, p.name)   # tag renamed (P5); "AI governance" as a topic stays
        self.assertIn('<span class="tag">Technology Governance</span>', read("blog/index.html"))

    def test_source_lines_and_canonicals(self):
        for p in self.POSTS:
            html = p.read_text(encoding="utf-8")
            canonical = re.search(r'<link rel="canonical" href="([^"]+)"', html).group(1)
            self.assertIn(f'<meta property="og:url" content="{canonical}" />', html, p.name)
            if p.stem == "why-threshold-effects":
                continue
            line = re.search(r'<p class="source-line"><em>(.*?)</em></p>', html).group(1)
            self.assertIn("in the Threshold Effects series. First published on LinkedIn, ", line, p.name)
            if "thresholddatasciences.com" in canonical:
                self.assertIn(f'; the maintained version is at <a href="{canonical}">Threshold Data Sciences</a>.',
                              line, p.name)
        # No. 001 is a draft on the firm site: this copy is canonical and points nowhere else
        self.assertIn('<link rel="canonical" href="https://timothydspivey.com/blog/the-faster-is-better-assumption.html" />',
                      read("blog/the-faster-is-better-assumption.html"))

    def test_years_wording_and_sources(self):
        for p in self.POSTS:
            text = " ".join(p.read_text(encoding="utf-8").split())
            for m in re.finditer(r"(\d+|twenty) years", text):
                self.assertIn("more than 15 years in telecom operations", text[m.start() - 10:m.end() + 25], p.name)
        sox = read("blog/a-fair-fight-with-sox-404.html")
        self.assertIn("<h2>Sources</h2>", sox)
        self.assertIn("Accounting Horizons, 28(3), 627–671.", sox)
        self.assertIn('rel="noopener"', read("blog/why-threshold-effects.html"))
        self.assertNotRegex(read("blog/why-threshold-effects.html"), r'target="_blank"(?! rel="noopener")')
        gulf = " ".join(read("blog/gulf-coast-who-the-money-moves-through.html").split())
        self.assertIn("The largest awards went to national providers.", gulf)
        self.assertIn("smaller rural telephone companies also won awards of $3.2 million to $9.4 million", gulf)
        self.assertNotRegex(gulf, r"157|\$93", "no per-carrier amounts (Tim, 15 Dec)")
        self.assertIn("Construction was scheduled to start in spring 2026.", gulf)
        self.assertIn("Florida was allocated $1.17 billion.", gulf)
        self.assertNotRegex(gulf, r"about to start|1\.16 billion")
        labels = " ".join(read("blog/what-the-broadband-labels-revealed.html").split())
        self.assertIn("belonged to a small regional ISP, one of the smallest providers in the sample, tied with a "
                      "fiber provider.", labels)
        self.assertIn("That looks more like capacity than size, though 35 labels can't separate the two.", labels)
        self.assertIn("In this sample, the rule seems to have revealed compliance capacity more than it created it.",
                      labels)
        self.assertNotIn("depended", labels)
        self.assertNotIn("environmental regulation", labels)
        dash = " ".join(read("blog/the-dashboard-is-green.html").split())
        self.assertNotIn("18-week", dash)
        self.assertIn("Goodhart's Law (1975), in the later phrasing by Marilyn Strathern (1997)", dash)
        self.assertIn("Public Administration, 84(3), 517–538.", dash)
        self.assertIn("SOX after ten years", read("blog/say-something-vs-build-something.html"))
        # round 2 finish: Goodhart (1975) and Campbell (1976) cited, so the body keeps their years
        self.assertIn("Problems of monetary management: The U.K. experience", dash)
        self.assertIn("ERIC ED303512", dash)
        self.assertIn("Campbell's Law (1976)", dash)
        e911 = " ".join(read("blog/say-something-vs-build-something.html").split())
        self.assertIn("Federal Register, 61, 40348.", e911)
        self.assertIn("Federal Register, 64, 60126.", e911)
        self.assertNotRegex(e911, r"href=\"https?://(www|transition)\.fcc\.gov")
        cover = " ".join(read("blog/cover-yourself-8-ks.html").split())
        # round 3, Step 4: only what the SEC statement and Form 8-K support
        for gone in ("had a name for it", "The evidence suggests otherwise", "second-guessed",
                     "strategic disclosure behavior", "Filings changed after the guidance", "to correct the behavior"):
            self.assertNotIn(gone, cover)
        self.assertIn("four business days to file a Form 8-K under Item 1.05, counted from the day they determine "
                      "that an incident is material", cover)
        self.assertIn("a staff statement from the SEC's Division of Corporation Finance", html_lib.unescape(cover))
        self.assertIn("such as Item 8.01", cover)
        self.assertIn("www.sec.gov/newsroom/whats-new/gerding-cybersecurity-incidents-05212024", cover)
        self.assertIn("www.sec.gov/files/form8-k.pdf", cover)
        self.assertIn("An essay series", read("blog/index.html"))


class SearchAndSharing(unittest.TestCase):
    def test_sitemap_has_lastmod_everywhere(self):
        sm = read("sitemap.xml")
        urls = re.findall(r"<url>(.*?)</url>", sm)
        self.assertGreaterEqual(len(urls), 5)
        for u in urls:
            self.assertRegex(u, r"<lastmod>\d{4}-\d\d-\d\d</lastmod>", u)
        for path in ("/", "/portfolio", "/privacy", "/blog/"):
            self.assertIn(f"<loc>https://timothydspivey.com{path}</loc>", sm)
        self.assertNotIn("retention-playbook", sm, "the archived playbook pages are not in the sitemap")

    def test_share_cards(self):
        home, pf = read("index.html"), read("portfolio.html")
        self.assertIn('<meta property="og:image" content="https://timothydspivey.com/static/home-card.png" />', home)
        self.assertIn('<meta property="og:image" content="https://timothydspivey.com/static/portfolio-card.png" />', pf)
        for html in (home, pf):
            self.assertIn('<meta name="twitter:card" content="summary_large_image" />', html)
            self.assertIn('<meta property="og:image:width" content="1200" />', html)
        for card in ("home-card.png", "portfolio-card.png", "retention-card.png"):
            data = (ROOT / "static" / card).read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual((int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")), (1200, 630), card)

    def test_home_links_and_identity(self):
        home = read("index.html")
        self.assertNotIn("retention-playbook", home, "the archived playbook is promoted only by its portfolio card")
        self.assertNotIn("which customers to retain", home)
        self.assertNotIn("Customer retention analytics", home)
        self.assertIn("University of South Alabama", re.search(r"<title>(.*?)</title>", home).group(1))
        self.assertIn("University of South Alabama", re.search(r'<meta name="description" content="([^"]*)"', home).group(1))
        ld = re.search(r'<script type="application/ld\+json">(.*?)</script>', home, re.S).group(1)
        self.assertIn('"@id": "https://timothydspivey.com/#person"', ld)
        self.assertNotIn('"https://github.com/ts2427"', ld)
        self.assertNotIn("ssrn.com", ld)

    def test_home_round3(self):
        """Round 3, Step 7: job market paper line, no stat strip, teaching wording, JSON-LD, CV in the sitemap."""
        import json
        home = read("index.html")
        self.assertIn('<p class="hero-jmp">Job market paper: <a href="#essay-1"><em>Records Are Not Events</em></a></p>', home)
        self.assertNotIn("about-stat-row", home.split("</style>")[-1])
        self.assertIn("Prepared to teach (graduate coursework through the MBA):", home)
        self.assertIn("He teaches face-to-face, live online and asynchronous online", home)
        ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', home, re.S).group(1).replace("<\\/", "</"))
        graph = {g["@type"]: g for g in ld["@graph"]}
        self.assertEqual(graph["WebSite"]["@id"], "https://timothydspivey.com/#website")
        person = graph["ProfilePage"]["mainEntity"]
        self.assertIn("Tim Spivey", person["alternateName"])
        self.assertEqual(person["affiliation"]["url"], "https://www.southalabama.edu/")
        desc = re.search(r'<meta name="description" content="([^"]*)"', home).group(1)
        self.assertIn("data breach disclosure", desc)
        self.assertIn("<loc>https://timothydspivey.com/timothy-spivey-cv.pdf</loc>", read("sitemap.xml"))

    def test_decorative_arrows_hidden(self):
        for rel in PAGES + ["404.html", "thanks.html"]:
            if rel.startswith("retention-playbook"):
                continue
            html = read(rel)
            bare = re.sub(r'<span aria-hidden="true">&[lru]arr;</span>', "", html)
            self.assertNotRegex(bare, r"&[lru]arr;|[←→↑]", rel)

    def test_titles_and_descriptions_fit(self):
        """Review of 15 Dec 2026: descriptions 160 characters or fewer; the home title about 60."""
        for rel in PAGES:
            if rel == "retention-playbook.html":       # the playbook repository owns its wording
                continue
            desc = html_lib.unescape(re.search(r'<meta name="description" content="([^"]*)"', read(rel)).group(1))
            self.assertLessEqual(len(desc), 160, rel)
        title = re.search(r"<title>(.*?)</title>", read("index.html")).group(1)
        self.assertLessEqual(len(title), 62, title)

    def test_one_research_identity(self):
        home = read("index.html")
        statement = ("I study how the public data behind regulatory research is built, and how fixing it changes what "
                     "we conclude about disclosure rules and the markets they govern.")
        self.assertIn(f'<p class="hero-statement">{statement}</p>', home)
        about = home[home.index('<section id="about">'):home.index('<section id="dissertation">')]
        first = re.search(r"<p>(.*?)</p>", about).group(1)
        self.assertIn("His dissertation rebuilds breach-disclosure data and asks what changes when it is measured "
                      "at the event level.", first)
        # T1 (round 3): abstract wording and the dated note
        text = " ".join(html_lib.unescape(re.sub(r"<[^>]+>", " ", home)).split())
        self.assertIn("Abstracts as of December 2026; results may change before the January 2027 defense.", text)
        self.assertIn("Neither regulatory status, breach history, nor health-data exposure is associated", text)
        self.assertIn("As the standard measure codes it, disclosure timing shows no association either", text)
        self.assertIn("none of the industry-code conventions tested reproduces", text)
        self.assertIn("registry-based treatment", text)
        self.assertIn("precise enough to exclude large effects", text)
        self.assertNotIn("rules out large effects", text)
        self.assertIn("customer proprietary network information (47 CFR § 64.2011)", text)
        self.assertNotIn("He studies how the public data", about, "the About section no longer repeats the hero")
        self.assertIn("Breach disclosure is the core: the dissertation asks whether the public data", about)
        self.assertIn("That experience shapes which questions he asks.", about)
        teaching = home[home.index('<section id="teaching">'):home.index('<section id="service">')]
        self.assertIn("the business courses he is credentialed to teach", teaching)
        self.assertNotRegex(re.sub(r"<[^>]+>", " ", about + teaching), r"\b(I|my|me)\b")
        self.assertIn("<span>Entrepreneurship Marketing and Sales</span>", teaching)
        self.assertNotIn("Spring 2027", teaching)
        self.assertIn("mandatory disclosure and markets (the core), and competition", home)
        self.assertNotRegex(home, r'href="timothy-spivey-cv\.pdf"[^>]*target=')
        self.assertIn('<h3 class="stream-title">Other work: security culture and IT governance</h3>', home)

    def test_shared_head(self):
        """Review of 15 Dec 2026: every subpage shares og:site_name, a share image and a Twitter card."""
        subpages = [r for r in PAGES if r not in ("index.html", "retention-playbook.html")] + ["404.html", "thanks.html"]
        for rel in subpages + ["index.html"]:
            html = read(rel)
            self.assertIn('<meta property="og:site_name" content="Timothy D. Spivey" />', html, rel)
            self.assertIn('<meta name="twitter:card" content="summary_large_image" />', html, rel)
            self.assertRegex(html, r'<meta property="og:image" content="https://timothydspivey\.com/static/[a-z-]+\.png" />')
            self.assertIn('<link rel="icon" href="/favicon.ico" sizes="any" />', html, rel)
        self.assertIn('<meta property="og:type" content="website" />', read("blog/index.html"))
        for rel in ("404.html", "thanks.html"):
            self.assertNotIn('rel="canonical"', read(rel), f"{rel} is noindex: no canonical")
        ico = (ROOT / "favicon.ico").read_bytes()
        self.assertEqual(ico[:4], b"\x00\x00\x01\x00", "favicon.ico is an icon file")
        self.assertTrue((ROOT / "headshot.jpg").is_file(), "the Person JSON-LD image")

    def test_blogposting_json_ld_on_self_canonical_posts(self):
        import json
        for p in sorted((ROOT / "blog").glob("*.html")):
            if p.name == "index.html":
                continue
            html = p.read_text(encoding="utf-8")
            canonical = re.search(r'<link rel="canonical" href="([^"]+)"', html).group(1)
            ld = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
            if canonical.startswith("https://timothydspivey.com/"):
                data = json.loads(ld.group(1))
                self.assertEqual(data["@type"], "BlogPosting", p.name)
                self.assertEqual(data["author"]["@id"], "https://timothydspivey.com/#person")
                self.assertRegex(data["datePublished"], r"^\d{4}-\d\d-\d\d$")
            else:
                self.assertIsNone(ld, p.name)

    def test_pages_excludes_sources(self):
        """Pages builds with Jekyll; _config.yml keeps the sources out of the published site (15 Dec 2026)."""
        import yaml
        cfg = yaml.safe_load(read("_config.yml"))
        for path in ("content", "docs", "tools", "scripts", "site.py"):
            self.assertIn(path, cfg["exclude"])
        for rel in PAGES + ["404.html", "thanks.html"]:
            self.assertNotRegex(read(rel), r'(href|src)="/?(content|docs|tools|scripts|tests)/|(href|src)="/?site\.py"', rel)

    def test_school_logos(self):
        """About card: USA and PSC logos from the official brand files, served locally (15 Dec 2026)."""
        for name in ("usa-logo-56h.png", "usa-logo-112h.png", "psc-logo-56h.png", "psc-logo-112h.png"):
            data = (ROOT / "static" / "img" / name).read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n", name)
            self.assertEqual(int.from_bytes(data[20:24], "big"), 112 if "112h" in name else 56, f"{name} height")
        home = read("index.html")
        for key, alt in (("usa", "University of South Alabama"), ("psc", "Pensacola State College")):
            img = re.search(rf'<img src="/?static/img/{key}-logo-56h\.png"[^>]*>', home)
            self.assertIsNotNone(img, key)
            tag = img.group(0)
            self.assertIn(f'srcset="static/img/{key}-logo-112h.png 2x"', tag)
            self.assertIn(f'alt="{alt}"', tag)
            self.assertRegex(tag, r'width="\d+" height="56"')
            self.assertNotIn("target=", home[home.rindex("<a ", 0, img.start()):img.start()])
        css = home[home.index("<style>"):home.index("</style>")]
        rules = re.findall(r"\.school-logo[^{]*\{([^}]*)\}", css)
        self.assertTrue(rules)
        for r in rules:
            self.assertNotRegex(r, r"filter|opacity", "brand rules: no effects on the logos")

    def test_no_hotlinked_wikimedia_images(self):
        for rel in PAGES + ["404.html", "thanks.html", "threshold/index.html"]:
            self.assertNotRegex(read(rel), r'(?i)(src|srcset|content)="[^"]*(wikipedia|wikimedia)\.org', rel)

    def test_analytics_only_after_consent(self):
        """T4 (round 3): Consent Mode default denied; gtag.js and `config` only after "Accept analytics"."""
        for rel in PAGES + ["404.html", "thanks.html"]:
            html = read(rel)
            head = html[:html.index("</head>")]
            self.assertIn("gtag('consent', 'default', {analytics_storage: 'denied'", head, rel)
            self.assertNotIn("googletagmanager.com/gtag/js", head, f"{rel}: nothing loads before consent")
            self.assertNotIn("gtag('config'", head, rel)
            self.assertEqual(html.count("gtag('config'"), 1, rel)
            load = re.search(r"function load\(\) \{(.*?)\n  \}", html, re.S).group(1)
            self.assertIn("gtag('config'", load, f"{rel}: config only inside load()")
            self.assertIn("googletagmanager.com/gtag/js", load, rel)
            self.assertIn('<div id="consent" class="consent" role="region" aria-label="Analytics consent" hidden>', html, rel)
            self.assertIn('data-consent="granted">Accept analytics</button>', html, rel)
            self.assertIn('data-consent="denied">Decline</button>', html, rel)
            self.assertIn('data-consent-open>Cookie settings</button>', html, rel)
            self.assertIn("try { return localStorage.getItem(KEY); } catch (e)", html, rel)
            self.assertIn("Data and code carry their own licences where noted.", html, rel)
        privacy = " ".join(read("privacy.html").split())
        self.assertIn("Google Analytics runs only if you accept it.", privacy)
        self.assertIn("The site is hosted on GitHub Pages; GitHub records visitors' IP addresses for security", html_lib.unescape(privacy))
        self.assertIn("github-general-privacy-statement", privacy)
        pf = html_lib.unescape(read("portfolio.html"))
        self.assertIn("OpenML dataset 45580, churn-uplift-mlg, version 1", pf)
        self.assertIn("CC BY-NC-ND 4.0", pf)
        self.assertIn('<a href="https://sabr.org/lahman-database/">Data: Lahman Baseball Database (SABR), CC BY-SA 3.0</a>', pf)

    def test_playbook_scholar_meta(self):
        pb = read("retention-playbook.html")
        for name in ("citation_title", "citation_author", "citation_publication_date", "citation_pdf_url"):
            self.assertIn(f'<meta name="{name}"', pb)
        self.assertEqual(pb.count('"@id": "https://timothydspivey.com/#person"'), 1, "article author")

    def test_playbook_is_an_archive(self):
        """Owner decision P1 (15 Dec 2026): noindex,follow, an archive banner, no Dataset node, one version line."""
        for rel in ("retention-playbook.html", "retention-playbook-v1.html"):
            self.assertIn('<meta name="robots" content="noindex,follow">', read(rel), rel)
        pb = read("retention-playbook.html")
        self.assertIn("Archived research demonstration (December 2026). Kept for reference; not maintained.", pb)
        ld = re.search(r'<script type="application/ld\+json">(.*?)</script>', pb, re.S).group(1)
        self.assertNotIn('"Dataset"', ld)
        self.assertIn('"ScholarlyArticle"', ld)
        self.assertNotIn('class="draft"', pb)
        self.assertEqual(pb.count('data-r="config.release.current"'), 1, "the version bar is gone (byline and closing keep it)")
        # promoted nowhere (R1, round 2): no built page but the playbook pages links to it
        for rel in PAGES + ["404.html", "thanks.html", "blog/feed.xml", "sitemap.xml"]:
            if rel.startswith("retention-playbook"):
                continue
            self.assertNotRegex(read(rel), r'href="[^"]*/?retention-playbook', rel)
        self.assertEqual(pb.count('rel="preconnect" href="https://fonts.googleapis.com"'), 1, "one preconnect")
        self.assertIn('<meta property="og:site_name" content="Timothy D. Spivey">', pb)
        self.assertNotIn("Analysis built in Python", pb)
        footer = pb[pb.rindex("<footer"):]
        self.assertEqual(pb[:pb.rindex("<footer")].count("© 2026 Timothy D. Spivey"), 0, "copyright once, in the footer")
        self.assertIn(DISCLAIMER, footer)

    def test_robots_keeps_crawlers_off_the_archive(self):
        robots = read("robots.txt")
        lines = [l.strip() for l in robots.splitlines()]
        self.assertIn("Allow: /", lines)
        for path in ("/retention-playbook", "/retention-playbook-v1", "/static/retention-playbook/"):
            self.assertIn(f"Disallow: {path}", lines)
        disallowed = [l.split(":", 1)[1].strip() for l in lines if l.startswith("Disallow:")]
        for public in ("/", "/portfolio", "/blog/", "/static/home-card.png"):
            self.assertFalse(any(public.startswith(d) for d in disallowed), public)



def load_site(stage: str | None = None):
    """site.py as a module; with `stage`, as if DEGREE_STAGE were set to it."""
    src = (ROOT / "site.py").read_text(encoding="utf-8")
    if stage:
        old = 'DEGREE_STAGE = "candidate"'
        assert src.count(old) == 1
        src = src.replace(old, f'DEGREE_STAGE = "{stage}"')
    mod = types.ModuleType(f"spivey_site_{stage or 'live'}")
    mod.__file__ = str(ROOT / "site.py")
    exec(compile(src, str(ROOT / "site.py"), "exec"), mod.__dict__)
    return mod


class Engineering(unittest.TestCase):
    def test_defended_stage_claims_no_phd(self):
        mod = load_site("defended")
        with mod.app.test_request_context():
            pages = {"home": mod.render(building=True), "blog": mod.render_blog(),
                     "portfolio": mod.render_portfolio()}
        for name, html in pages.items():
            text = re.sub(r"<script.*?</script>", " ", html, flags=re.S)
            visible = " ".join(html_lib.unescape(re.sub(r"<[^>]+>", " ", text)).split())
            # allowed: the Education entry (dated "Expected May 2027") and "the PhD ..., expected May 2027"
            visible = visible.replace("PhD, Business Administration (Business Analytics) University of South "
                                      "Alabama, Mitchell College of Business · Expected May 2027", "")
            visible = re.sub(r"the PhD in Business Administration \(Business Analytics\), expected May 2027", "",
                             visible)
            claims = re.findall(r"\bPhD\b(?! candidate| expected)", visible)
            self.assertEqual(claims, [], f"{name}: says PhD before conferral")
            self.assertIn("PhD candidate in Business Administration (Business Analytics)", html, name)
            self.assertIn("conferral expected May 2027", html, name)
        self.assertIn("Dissertation defended January 2027", pages["home"])

    def test_generated_thanks_and_404(self):
        for rel, h1 in (("thanks.html", "Message sent"), ("404.html", "Page not found")):
            html = read(rel)
            self.assertIn('<meta name="robots" content="noindex" />', html, rel)
            self.assertIn(f"<h1>{h1}</h1>", html, rel)
            self.assertEqual([l for l in nav_labels(html)], [NAV, NAV], rel)
            self.assertIn(DISCLAIMER, html[html.rindex("<footer"):], rel)
            self.assertNotIn("<loc>https://timothydspivey.com/" + rel, read("sitemap.xml"))

    def test_no_stale_post_html(self):
        mod = load_site()
        published = {p["slug"] + ".html" for p in mod._published_posts()} | {"index.html"}
        on_disk = {p.name for p in (ROOT / "blog").glob("*.html")}
        self.assertEqual(on_disk, published)

    def test_every_referenced_image_exists(self):
        self.assertEqual(load_site().missing_images(), [])

    def test_link_checker_passes_on_the_site_and_catches_breaks(self):
        ok = subprocess.run([sys.executable, str(ROOT / "tools" / "check_links.py"), str(ROOT)],
                            capture_output=True, text=True)
        self.assertEqual(ok.returncode, 0, ok.stdout)
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "index.html").write_text('<a href="#here">x</a><a href="gone.html">y</a><img src="no.png">'
                                               '<a href="other.html#nope">z</a>', encoding="utf-8")
            Path(tmp, "other.html").write_text('<p id="yes">o</p>', encoding="utf-8")
            bad = subprocess.run([sys.executable, str(ROOT / "tools" / "check_links.py"), tmp],
                                 capture_output=True, text=True)
        self.assertEqual(bad.returncode, 1)
        for needle in ("missing #here", "missing gone.html", "missing no.png", "missing anchor other.html#nope"):
            self.assertIn(needle, bad.stdout)

    def test_playbook_chrome_matches_site(self):
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "check_playbook_chrome.py")],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
