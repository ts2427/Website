#!/usr/bin/env python3
"""
Timothy D. Spivey — personal / academic site. Single file, no other assets.

    pip install -r requirements.txt
    python site.py            # dev server at http://127.0.0.1:5000
    python site.py --build    # writes index.html + blog/ + threshold/ + sitemap.xml

Settings are in the CONTENT section at the top; papers, courses, teaching
interests, service, talks and awards live in content/*.yaml.
The HTML, CSS, and JS are in TEMPLATE at the bottom.

Drop a headshot named headshot.jpg beside this file and it will be picked up
automatically. Anything marked TODO needs a real value before you publish.
"""

import json
import os
import re
import sys
from datetime import date, datetime
from xml.sax.saxutils import escape as xml_escape

import yaml

from flask import (Flask, render_template_string, request, redirect,
                   url_for, flash, send_from_directory, abort)

HERE = os.path.dirname(os.path.abspath(__file__))

# =============================================================================
# CONTENT — edit everything below
# =============================================================================

# Degree stage drives every piece of degree wording on the main page (hero,
# About card, bio, footer, JSON-LD). One of "candidate", "defended",
# "conferred", "faculty". "faculty" uses POSITION below.
DEGREE_STAGE = "candidate"

# Used only when DEGREE_STAGE == "faculty". Values starting with TODO render
# nothing.
POSITION = {
    "title": "TODO",        # e.g. "Assistant Professor of Information Systems"
    "department": "TODO",
    "school": "TODO",
}

# One sentence under the hero. Description only, no findings.
RESEARCH_STATEMENT = (
    "I study how the public data behind regulatory research is built, and how "
    "fixing it changes what we conclude about disclosure rules and the markets "
    "they govern.")

# Dissertation block (after About). TODO / empty values render nothing.
DISSERTATION_TITLE = ("Records, Codes, and Filings: Measurement, Regulatory Status, "
                      "and the Consequences of Data Breaches")
# From the CV committee list (proposal defense, April 2026).
DISSERTATION_CHAIR = "Dr. Ying Johnson"

# Hero line announcing candidacy. Empty hides it; clear it once you accept a
# position.
JOB_MARKET = "On the 2026–27 academic job market"

# Shown only if this file exists beside site.py.
TEACHING_STATEMENT_PDF = "teaching-statement.pdf"
# Shown in the Research section only if this file exists beside site.py.
RESEARCH_STATEMENT_PDF = "research-statement.pdf"

# Profile URLs for the JSON-LD sameAs list; skipped while empty.
ORCID_URL = "https://orcid.org/0009-0009-8990-4308"
ORCID_LABEL = "ORCID 0009-0009-8990-4308"
# GitHub profile: not linked anywhere on the site (Tim, 15 Dec 2026); kept here for reference only.
GITHUB_URL = "https://github.com/ts2427"
# SSRN author page: not used while it returns "Page Cannot be Found" (no paper posted yet). Add it to
# sameAs in person_json_ld() once the first paper is up and the page loads.
SSRN_URL = "https://papers.ssrn.com/sol3/cf_dev/AbsByAuth.cfm?per_id=13977868"

# Research address. While empty, the Contact section and form behave as
# before (form posts to PROFESSIONAL_EMAIL). Once set, it becomes the primary
# contact and the FormSubmit endpoint (FormSubmit sends a one-time activation
# email to the new address).
RESEARCH_EMAIL = "ts2427@jagmail.southalabama.edu"

# Address on my own domain; shown as a second contact line while non-empty.
PROFESSIONAL_EMAIL = "timothy@thresholddatasciences.com"

# Where the contact FORM delivers. School address for now, by choice.
# BEFORE GRADUATION: switch this to the new academic address (or
# PROFESSIONAL_EMAIL). A FormSubmit form posting to a closed inbox fails
# silently. Any change triggers FormSubmit's one-time activation email to the
# new address (click it, or nothing is delivered).
FORM_EMAIL = RESEARCH_EMAIL

# Footer copyright year on every page (and the playbook page). Set by hand: change it each January, then rebuild
# the site and the playbook page. A fixed year keeps the build the same on every day of the year.
COPYRIGHT_YEAR = 2026

# The Person's JSON-LD @id; other pages (portfolio, playbook) point their author at it.
PERSON_ID = "https://timothydspivey.com/#person"

FIRM_NAME = "Threshold Data Sciences"
FIRM_URL = "https://thresholddatasciences.com"

# =============================================================================
# DATA FILES — papers, courses, service etc. live in content/*.yaml
# =============================================================================

CONTENT_DIR = os.path.join(HERE, "content")


def load_yaml(name):
    """content/<name>.yaml, or an empty list when the file is missing/empty."""
    path = os.path.join(CONTENT_DIR, name + ".yaml")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return data if data is not None else []


def shown(value):
    """Empty = hidden: None, "", [], {} and strings starting with TODO."""
    if value is None:
        return False
    if isinstance(value, str):
        v = value.strip()
        return bool(v) and not v.upper().startswith("TODO")
    if isinstance(value, (list, tuple, dict)):
        return len(value) > 0
    return True


def clean(value):
    """Return value if it should render, else ""."""
    return value if shown(value) else ""


STATUS_LABELS = {
    "working_paper": "Working paper",
    "under_review": "Under review",
    "revise_resubmit": "Revise and resubmit",
    "accepted": "Accepted",
    "published": "Published",
}
KIND_LABELS = {
    "research": "",
    "practitioner": "Practitioner publication",
    "dissertation_essay": "Dissertation essay",
}
# Optional "Related" link under a research stream.
STREAM_RELATED = {
    "broadband": [
        {"text": ("Related: an open, versioned dataset of cell-site outages in Gulf Coast "
                  "hurricanes and tropical storms, 2017\u20132026."),
         "label": "See it in the portfolio",
         "href": "portfolio#pf-wtngd"},
    ],
}
STREAMS = [
    ("disclosure", "Mandatory disclosure and markets"),
    ("broadband", "Competition and regulation in broadband"),
    ("security_culture", "Other work: security culture and IT governance"),
]


def _authors_line(authors):
    if isinstance(authors, str):
        authors = [authors]
    authors = [a for a in (authors or []) if shown(a)]
    if len(authors) == 1 and authors[0].startswith("Spivey"):
        return "Sole author"
    if len(authors) <= 1:
        return "".join(authors)
    return ", ".join(authors[:-1]) + ", & " + authors[-1]


def _paper_view(p):
    """Paper dict with display fields; None if the paper has no real title."""
    if not shown(p.get("title")):
        return None
    status = p.get("status", "working_paper")
    authors = p.get("authors") or []
    if isinstance(authors, str):
        authors = [authors]
    return {
        "title": p["title"],
        "year": clean(str(p.get("year") or "")),
        "stream": p.get("stream"),
        "kind": p.get("kind", "research"),
        "kind_label": KIND_LABELS.get(p.get("kind"), ""),
        "status": status,
        "status_label": STATUS_LABELS.get(status, ""),
        # Never show a target journal before submission.
        "venue": clean(p.get("venue")) if status != "working_paper" else "",
        "abstract": clean(p.get("abstract")),
        "url": clean(p.get("url")),
        "featured": bool(p.get("featured")),
        "authors_line": _authors_line(authors),
        "sole": len(authors) == 1 and authors[0].startswith("Spivey"),
    }


PAPERS_RAW = load_yaml("papers")
PAPERS = [v for v in (_paper_view(p) for p in PAPERS_RAW) if v]
# Essays keep their number from yaml order even while some are hidden.
ESSAYS = []
for _i, _p in enumerate([p for p in PAPERS_RAW if p.get("kind") == "dissertation_essay"], 1):
    _v = _paper_view(_p)
    if _v:
        _v["number"] = _i
        ESSAYS.append(_v)
# In Research, an essay shows its title and a pointer to its abstract under Dissertation.
_ESSAY_NO = {e["title"]: e["number"] for e in ESSAYS}
for _p in PAPERS:
    _p["essay_number"] = _ESSAY_NO.get(_p["title"])
N_ESSAYS = sum(1 for p in PAPERS_RAW if p.get("kind") == "dissertation_essay")
RESEARCH_STREAMS = [
    {"key": k, "title": t, "papers": [p for p in PAPERS if p["stream"] == k],
     "related": STREAM_RELATED.get(k)}
    for k, t in STREAMS
]
RESEARCH_STREAMS = [s for s in RESEARCH_STREAMS if s["papers"]]


COURSES = load_yaml("courses")
for _inst in COURSES:
    _inst["courses"] = [
        # term "current" renders no label; other terms render as "(Spring 2027)".
        c["title"] + (f" ({c['term']})" if shown(c.get("term"))
                      and str(c["term"]).strip().lower() != "current" else "")
        for c in (_inst.get("courses") or []) if shown(c.get("title"))
    ]
COURSES = [i for i in COURSES if shown(i.get("institution")) and i["courses"]]
def load_course_list(name):
    """content/<name>.yaml with an intro line and items (course, optional basis)."""
    data = load_yaml(name) or {}
    items = [i for i in (data.get("items") or []) if shown(i.get("course"))]
    for i in items:
        i["basis"] = clean(i.get("basis"))
    return {"intro": clean(data.get("intro")), "entries": items}


QUALIFIED_TO_TEACH = load_course_list("qualified_to_teach")
TEACHING_INTERESTS = load_course_list("teaching_interests")
_service = load_yaml("service") or {}
SERVICE = {
    "review": [r for r in (_service.get("review") or [])
               if shown(r.get("role")) and shown(r.get("journal"))],
    "affiliations": [a for a in (_service.get("affiliations") or []) if shown(a.get("name"))],
}
TALKS = [t for t in load_yaml("talks") if shown(t.get("title"))]
AWARDS = [a for a in load_yaml("awards") if shown(a.get("title"))]
REFERENCES = [r for r in load_yaml("references") if shown(r.get("name"))]
EDUCATION = []
for _e in load_yaml("education"):
    if not shown(_e.get("degree")):
        continue
    _e = dict(_e)
    if str(_e.get("year", "")).strip().lower() == "auto":
        _e["year"] = ("Expected May 2027" if DEGREE_STAGE in ("candidate", "defended")
                      else "2027")
    _e["year"] = clean(str(_e.get("year") or ""))
    _e["school"] = clean(_e.get("school"))
    EDUCATION.append(_e)

# Headline numbers in the About card. Methodological, not results.
# Counted from papers.yaml. Essays are counted once: "further" working papers exclude them.
N_FURTHER_WP = sum(1 for p in PAPERS_RAW
                   if p.get("kind") == "research" and p.get("status") == "working_paper"
                   and shown(p.get("title")))
N_ISACA = sum(1 for p in PAPERS_RAW
              if p.get("kind") == "practitioner" and p.get("status") == "published"
              and "ISACA Journal" in (p.get("venue") or ""))


def _plural(n, one, many):
    return one if n == 1 else many


STATS = [
    {"value": str(N_ESSAYS), "label": _plural(N_ESSAYS, "dissertation essay", "dissertation essays")},
    {"value": str(N_FURTHER_WP), "label": _plural(N_FURTHER_WP, "further working paper", "further working papers")},
    {"value": str(N_ISACA), "label": _plural(N_ISACA, "ISACA Journal article", "ISACA Journal articles")},
]
STATS = [s for s in STATS if shown(s["value"]) and s["value"] != "0"]

# =============================================================================
# SITE COPY
# =============================================================================

_pos_title = clean(POSITION["title"])
_pos_school = clean(POSITION["school"])
_pos_dept = clean(POSITION["department"])

# The About section's second sentence (round 2: it no longer repeats the hero).
_BIO_IDEA = ("His dissertation rebuilds breach-disclosure data and asks what changes when it is measured "
             "at the event level.")

DEGREE_WORDING = {
    "candidate": {
        "name_suffix": "",
        "short_title": ("PhD candidate in Business Administration (Business Analytics), "
                        "University of South Alabama"),
        "head_title": "PhD candidate, University of South Alabama",
        "job_title": "PhD Candidate",
        "hero_line": ("PhD candidate in Business Administration (Business Analytics), "
                      "University of South Alabama · Mitchell College of Business"),
        "defense_line": "PhD expected May 2027 (dissertation defense January 2027)",
        "about_role": "PhD candidate in Business Administration (Business Analytics)",
        "footer": ("PhD candidate in Business Administration (Business Analytics), "
                   "University of South Alabama"),
        "bio_first": (
            "Timothy D. Spivey is a PhD candidate in Business Administration "
            "(Business Analytics) at the University of South Alabama. " + _BIO_IDEA),
    },
    "defended": {
        # Between the defense (January 2027) and conferral (May 2027): still a candidate. Nothing here
        # may say "PhD" as a held degree (tests render the site in this stage).
        "name_suffix": "",
        "short_title": ("PhD candidate in Business Administration (Business Analytics), "
                        "University of South Alabama"),
        "head_title": "PhD candidate, University of South Alabama",
        "job_title": "PhD Candidate",
        "hero_line": ("PhD candidate in Business Administration (Business Analytics), "
                      "University of South Alabama · Dissertation defended January 2027; "
                      "conferral expected May 2027"),
        "defense_line": "",
        "about_role": ("PhD candidate in Business Administration (Business Analytics); "
                       "dissertation defended January 2027"),
        "footer": ("PhD candidate in Business Administration (Business Analytics), "
                   "University of South Alabama (conferral expected May 2027)"),
        "bio_first": (
            "Timothy D. Spivey is a PhD candidate in Business Administration "
            "(Business Analytics) at the University of South Alabama, where he defended "
            "his dissertation in January 2027. " + _BIO_IDEA),
    },
    "conferred": {
        "name_suffix": ", PhD",
        "short_title": ("PhD in Business Administration (Business Analytics), "
                        "University of South Alabama"),
        "head_title": "PhD, University of South Alabama",
        "job_title": "Adjunct Instructor",
        "hero_line": ("PhD in Business Administration (Business Analytics), "
                      "University of South Alabama (2027)"),
        "defense_line": "",
        "about_role": "PhD in Business Administration (Business Analytics)",
        "footer": ("PhD in Business Administration (Business Analytics), "
                   "University of South Alabama"),
        "bio_first": (
            "Timothy D. Spivey holds a PhD in Business Administration (Business "
            "Analytics) from the University of South Alabama. " + _BIO_IDEA),
    },
    "faculty": {
        "name_suffix": ", PhD",
        "short_title": _pos_title or "PhD in Business Administration (Business Analytics)",
        "head_title": ", ".join(x for x in (_pos_title, _pos_school) if x) or "PhD, Business Analytics",
        "job_title": _pos_title,
        "hero_line": " · ".join(x for x in (_pos_title, _pos_dept, _pos_school) if x),
        "defense_line": "",
        "about_role": _pos_title,
        "footer": ", ".join(x for x in (_pos_title, _pos_school) if x),
        "bio_first": (
            "Timothy D. Spivey holds a PhD in Business Administration (Business "
            "Analytics) from the University of South Alabama. " + _BIO_IDEA),
    },
}
DEGREE = DEGREE_WORDING[DEGREE_STAGE]

SITE = {
    "name": "Timothy D. Spivey",
    # The hero renders the name with a small "drop" animation on the period
    # after the middle initial, mirroring the reference design.
    "hero_name_before_dot": "Timothy D",
    "hero_name_after_dot": " Spivey" + DEGREE["name_suffix"],
    # Nav logo; gains ", PhD" once the degree is conferred.
    "display_name": "Timothy D. Spivey" + DEGREE["name_suffix"],
    "title": DEGREE["short_title"],
    # The home page <title> (about 60 characters).
    "head_title": DEGREE["head_title"],
    "hero_line": DEGREE["hero_line"],
    "defense_line": DEGREE["defense_line"],
    "research_statement": RESEARCH_STATEMENT,
    "footer_degree": DEGREE["footer"],
    "institution": "University of South Alabama · Mitchell College of Business",
    # The one disclaimer, in every footer and nowhere else.
    "disclaimer": "Views are my own. Public or licensed research data only; no employer data or input.",
    "copyright_year": COPYRIGHT_YEAR,
    # Shown under every post (owner decision R4, 15 Dec 2026).
    "employer_note": ("The author works for a US cable operator. Views are his own; no "
                      "employer data or input was used."),
    "form_note": "Form messages are relayed by FormSubmit, a third-party service, to my email; I use them only to reply.",
    # From the hero sentence, 160 characters or fewer.
    "meta_description": (
        "Timothy D. Spivey (University of South Alabama) studies how public data "
        "behind regulatory research is built, and what fixing it changes about "
        "disclosure rules."
    ),
    "email": "tspivey@pensacolastate.edu",
    "location_lines": ["Pensacola, Florida"],
    "cv_url": "timothy-spivey-cv.pdf",
    "links": {
        "linkedin": "https://www.linkedin.com/in/tispivey/",
        "linkedin_label": "Timothy D. Spivey on LinkedIn",
        "scholar": "https://scholar.google.com/citations?user=S9sSV1EAAAAJ&hl=en",
        "firm": FIRM_URL,
    },
    # Where the contact form posts (FormSubmit). Leave blank to use the local
    # Flask /contact route instead.
    "contact_endpoint": "https://formsubmit.co/"
                        + (FORM_EMAIL or PROFESSIONAL_EMAIL
                           or "tspivey@pensacolastate.edu"),
    # Google Analytics 4 Measurement ID (looks like "G-XXXXXXXXXX"). Leave blank
    # to omit the tracking snippet entirely.
    "ga_measurement_id": "G-Q1XYCGEW06",
    # Canonical origin of the deployed site (no trailing slash). Used for
    # canonical URLs, Open Graph tags, and the blog's RSS feed.
    "base_url": "https://timothydspivey.com",
    "theme_color": "#0d1b2a",
}

NAV = [
    {"label": "Research", "href": "#research"},
    {"label": "Teaching", "href": "#teaching"},
    {"label": "Portfolio", "href": "portfolio"},
    {"label": "Writing", "href": "blog/"},
    {"label": "CV", "href": "timothy-spivey-cv.pdf"},
    {"label": "Contact", "href": "#contact"},
]

# Sidebar profile card in the About section.
ABOUT_CARD = {
    "role": DEGREE["about_role"],
    "school": ("University of South Alabama" if DEGREE_STAGE != "faculty"
               else _pos_school),
    "secondary_role": ("Adjunct Instructor · Pensacola State College"
                       if DEGREE_STAGE != "faculty" else ""),
    # Official brand files, served from this site (never hotlinked), resized only: scripts/make_logo_copies.py makes
    # the 1x (56 px) and 2x (112 px) copies from static/img/*-logo-horizontal.png. Shown on the card's white
    # background with no CSS filter or opacity (both schools' brand rules).
    "school_logos": [
        {"src": "static/img/usa-logo-56h.png", "src2x": "static/img/usa-logo-112h.png", "width": 271, "height": 56,
         "alt": "University of South Alabama", "href": "https://www.southalabama.edu/colleges/mcob/"},
        {"src": "static/img/psc-logo-56h.png", "src2x": "static/img/psc-logo-112h.png", "width": 231, "height": 56,
         "alt": "Pensacola State College", "href": "https://www.pensacolastate.edu/"},
    ],
}

ABOUT = {
    "heading": "Researcher, Analyst & Educator",
    "paragraphs": [
        DEGREE["bio_first"],

        "Breach disclosure is the core: the dissertation asks whether the public "
        "data used to judge mandatory breach disclosure can support the conclusions "
        "drawn from it, and what changes when breaches are counted as events and "
        "regulatory status is taken from the FCC's records. The empirical design compares breaches at carriers subject "
        "to the FCC's 2007 rule on breaches of customer proprietary network information "
        "(47 CFR § 64.2011) with breaches at other "
        "public firms, using breach notices from the Privacy Rights Clearinghouse "
        "chronology (licensed), 2006 to 2025, rebuilt as distinct breach events.",

        "The second line is broadband: how competition from fiber and fixed "
        "wireless shapes cable incumbents’ service and networks, with an open "
        "dataset of cell-site outages in Gulf Coast storms. Other work examines "
        "security culture: whether fear-based policies, rigid IT controls and "
        "workplace surveillance create the risks they are meant to prevent.",

        "Outside the dissertation, he supervises management information systems at "
        "a US cable operator and teaches Introduction to Entrepreneurship and "
        "Entrepreneurship Marketing and Sales as an adjunct at "
        "Pensacola State College. More than 15 years in telecom operations lie "
        "beneath the research: he has built reporting pipelines, executive "
        "scorecards and workforce forecasts. That experience shapes which questions he asks.",

        "He holds an MBA in Business Analytics from the University of West Florida "
        "and a BAS, Business and Management (Organizational Administration), from "
        "Pensacola State College — where he now teaches.",
    ],
    # Fallback if headshot.jpg is ever removed — the local file wins when present.
    "portrait": ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' "
                 "width='220' height='220'%3E%3Crect width='220' height='220' "
                 "fill='%230d1b2a'/%3E%3Ctext x='110' y='132' font-family='Georgia' "
                 "font-size='64' fill='%23eaf4fb' text-anchor='middle'%3ETS%3C/text%3E"
                 "%3C/svg%3E"),
    "portrait_alt": "Timothy D. Spivey",
    "keywords": [
        "Mandatory Disclosure",
        "Cybersecurity Governance",
        "Event Studies",
        "Capital Markets",
        "IT Ethics",
        "Business Analytics",
        "Telecom Markets",
        "Customer Analytics",
    ],
}

RESEARCH = {
    "intro": (
        "Two lines of empirical work: mandatory disclosure and markets (the core), "
        "and competition and regulation in broadband. Other work covers security "
        "culture and IT governance."
    ),
}

TEACHING = {
    "intro": (
        "Courses taught at Pensacola State College and the University of West "
        "Florida, the business courses he is credentialed to teach, and the "
        "information systems and analytics courses his research prepares him for."
    ),
    # rendered only if the file exists (the build also fails on any missing image)
    "photo": "clocktower.jpg" if os.path.exists(os.path.join(HERE, "clocktower.jpg")) else "",
    "photo_alt": "M. J. Menge clock tower, Pensacola State College",
    "institutions": COURSES,
    # Rendered in this order, each only when it has items.
    "lists": [
        {"title": "Qualified to teach", "id": "qualified", **QUALIFIED_TO_TEACH},
        {"title": "Teaching interests", "id": "interests", **TEACHING_INTERESTS},
    ],
}

CONTACT = {
    "intro": "Research collaboration, speaking or teaching — reach out.",
    "topics": [
        "Research Collaboration",
        "Speaking / Presentation",
        "Teaching Inquiry",
        "Industry research",
        "Media",
        "Request CV",
        "Other",
    ],
}

BLOG = {
    "name": "Threshold Effects",
    "label": "Essays & Research Notes",
    "tagline": ("Rules change what organizations are required to do. They "
                "rarely change what they are. An essay series on the "
                "gap between the two — regulation, disclosure, governance, and "
                "the organizational capacity that actually decides outcomes."),
    # Same idea as the tagline, within 160 characters.
    "meta_description": (
        "Threshold Effects, essays by Timothy D. Spivey: rules change what "
        "organizations must do, rarely what they are. On regulation, disclosure "
        "and governance."
    ),
}

# Each post is one dict. To publish: add an entry here and rerun
#     python site.py --build
# Newest date sorts first. Set "draft": True to keep a post out of the build.
# The body is plain HTML — <p>, <h2>, <blockquote>, <ul>, <pre><code>, <img>
# are all styled. Keep slugs stable once published; they become the URL.
POSTS = [
    {
        "slug": "why-threshold-effects",
        # Meta description (160 characters or fewer); the summary stays the teaser.
        "description": "The name comes from econometrics: a relationship that changes character once a variable crosses a critical value. It also describes what this blog is about.",
        "title": "Why “Threshold Effects”",
        "date": "2026-08-25",
        "tags": ["Meta"],
        "summary": ("The name comes from econometrics — a relationship that "
                    "changes character once a variable crosses a critical "
                    "value. It is also a fair description of everything this "
                    "blog will be about."),
        "body": """
<p>In econometrics, a threshold effect is a relationship that changes character
once a variable crosses a critical value. Below the line, one regime; above it,
another. The relationship is not linear, and pretending it is will mislead you
precisely when the stakes are highest.</p>

<p>Most of the questions I study live on lines like these. The moment a breach
becomes reportable. The day a disclosure deadline arrives. The point at which a
board stops treating security as an IT expense and starts treating it as a
governance problem. My dissertation asks whether the public data used to judge
disclosure timing can support the conclusions drawn from it. So far, the
interesting action is almost never in the average. It is at the thresholds.</p>

<p>The name is also, admittedly, an echo of
<a href="https://thresholddatasciences.com" target="_blank" rel="noopener">Threshold Data
Sciences</a>, my separate consulting practice.
The pun was sitting right there.</p>

<h2>What to expect</h2>

<p>Research notes as the dissertation moves toward defense — methods,
measurement decisions, and the occasional dead end, because dead ends are data
too. Commentary on disclosure regulation as it keeps evolving. Notes from
teaching entrepreneurship, and from more than 15 years in telecom operations
that keep the empirical questions honest.</p>

<p>The cadence will be honest rather than ambitious: I will write when I have
something worth saying, and not otherwise. If that suits you, there is an
<a href="feed.xml">RSS feed</a>.</p>
""",
    },
    # ------------------------------------------------------------------
    # The original Threshold Effects series, first published on LinkedIn
    # (July–August 2026), archived here as posts No. 001–011.
    # ------------------------------------------------------------------
    {
        "slug": "the-faster-is-better-assumption",
        # One dated editor's note above the body (it replaces the November and 10 December notes).
        "note": ("Updated 15 December 2026 to match the revised analysis in Essay 1. "
                 "The original post said faster disclosure brought costs without the "
                 "regulatory payoff; the revised analysis shows the standard timing "
                 "measure cannot test that."),
        "title": "The Faster-Is-Better Assumption",
        "date": "2026-07-20",
        "updated": "2026-12-15",
        "tags": ["Mandatory Disclosure", "Cybersecurity", "Research"],
        "summary": ("Breach disclosure deadlines assume faster is better. "
                    "In 1,054 notification records (489 breach events), the "
                    "standard timing measure cannot test it."),
        "body": """
<p>The assumption behind mandatory breach disclosure timing is that faster =
better. Markets get cleaner signals. Firms recover faster. Uncertainty
drops.</p>

<p>I've been testing that assumption for a while now. The first thing the
test turned up was a measurement problem.</p>

<p>Public breach databases record notifications, not incidents. Rebuilt at the
event level, the data hold 1,054 notification records (489 breach events). Most breaches
coded as "fast" carry a filing date in place of a breach date, so the standard
timing measure cannot test whether faster disclosure matters. The current
results are in the <a href="/#dissertation">dissertation abstracts</a>.</p>

<p>That thread connects back to earlier work during my MBA on the cable and
telecom industry, where the same gap kept showing up between policy intent and
market reality.</p>

<p>Still a lot of work left on this.</p>

""",
    },
    {
        "slug": "cover-yourself-8-ks",
        "sources": [
            {"name": ("Gerding, E. (2024, May 21). Disclosure of Cybersecurity Incidents Determined To Be Material "
                      "and Other Cybersecurity Incidents [Statement]"),
             "publisher": "U.S. Securities and Exchange Commission, Division of Corporation Finance",
             "url": "https://www.sec.gov/newsroom/whats-new/gerding-cybersecurity-incidents-05212024"},
            {"name": "Form 8-K, General Instruction B.1 and Item 1.05",
             "publisher": "U.S. Securities and Exchange Commission",
             "url": "https://www.sec.gov/files/form8-k.pdf"},
        ],
        # Meta description (160 characters or fewer); the summary stays the teaser.
        "description": "The SEC's cyber-incident 8-K item is for material incidents; a 2024 staff statement steered the rest elsewhere. What does that say about how firms respond?",
        "title": "Cover-Yourself 8-Ks",
        "date": "2026-07-22",
        "updated": "2026-12-15",
        # Revised 15 Dec 2026 (round 3): every statement about the rule and the May 2024 statement is checked against
        # the two sources; claims without a source are gone.
        "note": ("Updated 15 December 2026: the description of the SEC rule and the May 2024 staff statement now "
                 "follows the cited sources, and statements about firms' motives that had no source are removed."),
        "tags": ["Mandatory Disclosure", "Regulatory Policy", "Cybersecurity"],
        "summary": ("The SEC's cyber-incident 8-K item is meant for material incidents, yet a 2024 "
                    "staff statement had to steer the rest to another item. What does that say about "
                    "how organizations respond to disclosure rules?"),
        "body": """
<p>Mandatory disclosure rules are built on an assumption that organizations
will respond to transparency requirements with transparency.</p>

<p>The SEC's cybersecurity rule gives public companies four business days to
file a Form 8-K under Item 1.05, counted from the day they determine that an
incident is material. In May 2024, a staff statement from the SEC's Division of
Corporation Finance addressed incidents that a company had not yet judged
material, or had judged immaterial. It encouraged companies to disclose those
under a different item, such as Item 8.01, and noted that disclosing them under
Item 1.05 could confuse investors.</p>

<p>That is worth noticing. An item written for material incidents needed a
staff statement to keep it meaning what it was meant to mean.</p>

<p>One reading is that organizations respond to regulatory incentives as much
as to regulatory intent, and that the two are not always the same. Whether
companies used the material-incident item more broadly, and if so why (caution,
uncertainty about materiality, or something else), is an open question.</p>

<p>The question regulators should be asking isn't just what information do
markets need — it's how will organizations behave when required to provide
it?</p>

<p>We're not great at answering that second question yet.</p>

""",
    },
    {
        "slug": "paper-trails-and-shadow-ai",
        # Meta description (160 characters or fewer); the summary stays the teaser.
        "description": "Only 37% of compliance leaders are confident they can measure whether their programs work, and half the U.S. workforce uses AI without knowing if it's allowed.",
        "sources": [
            {"name": "ISACA 2026 AI Pulse Poll (3,400 digital trust professionals)", "publisher": "ISACA"},
            {"name": "Trust, Attitudes and Use of AI \u2014 Global Study 2025", "publisher": "KPMG"},
        ],
        "title": "Paper Trails and Shadow AI",
        "date": "2026-07-27",
        "tags": ["Technology Governance", "Shadow AI", "Compliance"],
        "summary": ("Only 37% of compliance leaders are confident they can measure whether their "
                    "programs work — and half the U.S. workforce is using AI "
                    "at work without knowing if it's allowed. Why did we "
                    "think a document was going to govern a behavior?"),
        "body": """
<p>Organizations invest significant resources building compliance programs —
policies, training, audits, documentation.</p>

<p>How much of that investment actually changes behavior versus simply
documenting that the organization tried?</p>

<p>According to Gartner, only 37% of compliance leaders are confident in their
ability to measure program effectiveness. That's not a data collection
problem. That's a design problem.</p>

<p>In my experience, the gap between a compliance program that documents
effort and one that actually shifts behavior comes down to a single question:
do the people who wrote the policy understand why the behavior they're trying
to govern exists in the first place?</p>

<p>Most of the time, they don't. And a rule written without that understanding
doesn't change behavior — it just creates a paper trail.</p>

<p>ISACA's 2026 AI Pulse Poll surveyed 3,400 digital trust professionals and
found that 90% believe employees at their organizations are using AI tools.
Only 38% have a formal comprehensive AI policy. One in four have no policy at
all.</p>

<p>KPMG's research puts the behavioral picture in even sharper focus. Half of
the U.S. workforce reports using AI tools at work without knowing whether it's
allowed. Another 44% admit to knowingly using AI in ways that contravene
company policies and guidelines. Only 41% of employees report that their
organization has any policy guiding AI use at all.</p>

<p>Read those numbers together. Then read them again.</p>

<p>This isn't a compliance gap. It's a governance design problem.</p>

<p>AI policy travels top-down as a document — authored by leadership, signed
once, filed somewhere. AI behavior travels peer-to-peer as a habit — spread
through shared prompts, chat threads, and a colleague saying "you have to try
this." Those two channels don't touch each other. A rule that travels one path
and a behavior that travels the other will diverge no matter how well the rule
is written.</p>

<p>The productivity calculus makes it worse. When the reward for using an
unapproved tool is concrete, recurring, and personal — and the risk is
abstract, deferred, and someone else's problem — the behavior wins. Every
time.</p>

<p>We've seen this pattern before. Shadow IT didn't disappear because
organizations wrote better policies. It persisted because the tools people
weren't supposed to use worked better than the ones they were supposed to use.
AI is following the same road at a much faster speed.</p>

<p>The question worth asking isn't how do we enforce the policy we already
have. It's why did we think a document was going to govern a behavior in the
first place.</p>

""",
    },
    {
        "slug": "shadow-it-was-the-rehearsal",
        # Meta description (160 characters or fewer); the summary stays the teaser.
        "description": "Shadow IT persisted because unsanctioned tools solved real problems faster than approved ones. AI governance is replaying it, in months instead of years.",
        "sources": [
            {"name": ("Navigating the Shadows: A Comprehensive Framework for Anticipating, Identifying, and "
                      "Managing Shadow IT"),
             "publisher": "ISACA Journal, vol. 6", "date": 2024,
             "url": "https://www.isaca.org/resources/isaca-journal/issues/2024/volume-6/navigating-the-shadows"},
        ],
        "title": "Shadow IT Was the Rehearsal",
        "date": "2026-07-29",
        "tags": ["Shadow IT", "Technology Governance", "ISACA"],
        "summary": ("Shadow IT persisted because unsanctioned tools solved "
                    "real problems faster than approved ones. AI governance "
                    "is replaying the same dynamic — in months instead of "
                    "years."),
        "body": """
<p>In 2024, T. McIlveene and I published a piece in the ISACA Journal on shadow IT governance —
specifically how and why employees adopt unauthorized technology outside of
sanctioned IT channels, and what that means for organizational security
culture.</p>

<p>The core argument wasn't surprising in hindsight: employees don't adopt
shadow IT because they're trying to create risk. They adopt it because the
unsanctioned tools solve a real problem faster than the approved ones do. The
productivity gain is immediate and personal. The governance risk is diffuse
and deferred. When those two things compete, behavior wins over policy almost
every time.</p>

<p>What made shadow IT hard to govern wasn't the technology. It was the gap
between how the policy traveled — top-down, documented, signed — and how the
behavior traveled — peer-to-peer, through habit, through a colleague saying
"just use this."</p>

<p>Organizations that never closed that gap didn't close it by writing better
shadow IT policies. Most just learned to live with it.</p>

<p>Reading the AI governance data coming out in 2026, I keep seeing the same
dynamic — same incentive structure, same behavioral pattern, same governance
gap. The difference is speed and scale. Shadow IT crept in over years. AI is
doing the same thing in months, across every function, at every level of the
organization.</p>

<p>A policy document didn't solve shadow IT. It's not going to solve this
either.</p>

""",
    },
    {
        "slug": "three-rules-same-outcome",
        # Meta description (160 characters or fewer); the summary stays the teaser.
        "description": "AI governance, compliance programs, mandatory disclosure: three rules, same outcome. The rule changes what organizations must do, rarely what they are.",
        "sources": [
            {"name": "Doshi, Dowell & Toffel (2013), How firms respond to mandatory information disclosure",
             "publisher": "Strategic Management Journal",
             "url": "https://sms.onlinelibrary.wiley.com/doi/abs/10.1002/smj.2055"},
            {"name": "Doshi, Dowell & Toffel \u2014 free working paper version", "publisher": "Harvard Business School",
             "url": "https://www.hbs.edu/ris/Publication%20Files/12-001_0ea15705-512a-49eb-aae3-451e27e4ba28.pdf"},
            {"name": "Haapam\u00e4ki & Sihvonen (2026), cybersecurity disclosures under the SEC 10-K requirement",
             "publisher": "International Journal of Accounting Information Systems",
             "url": "https://www.sciencedirect.com/science/article/pii/S1467089526000059"},
            {"name": "Haapam\u00e4ki & Sihvonen \u2014 free full text", "publisher": "University of Vaasa (Osuva)",
             "url": ("https://osuva.uwasa.fi/server/api/core/bitstreams/"
                     "dffcef7c-7d76-4df1-9338-5947aa52a495/content")},
            {"name": "Corporate Enforcement and Voluntary Self-Disclosure Policy (justice.gov)",
             "publisher": "U.S. Department of Justice, Criminal Division"},
        ],
        "title": "Three Rules, Same Outcome",
        "date": "2026-08-03",
        "tags": ["Regulatory Policy", "Mandatory Disclosure",
                 "Organizational Behavior"],
        "summary": ("AI governance, compliance programs, mandatory "
                    "disclosure: three domains, three rules, same outcome. "
                    "The rule changes what organizations are required to do. "
                    "It rarely changes what they are."),
        "body": """
<p>In Nos. 002 to 004 of this series, the same pattern has shown up in
three different places.</p>

<p>AI governance: ISACA found that 90% of organizations believe employees are
using AI tools. Only 38% have a formal policy. KPMG found half the U.S.
workforce uses AI at work without knowing whether it's allowed.</p>

<p>Compliance programs: Gartner found that only 37% of compliance leaders are
confident they can measure program effectiveness. The investment is real. The
evidence that it changes behavior is not.</p>

<p>Mandatory disclosure: When the SEC required companies to report material
cybersecurity incidents within four business days, firms started filing
disclosures for incidents that didn't meet the materiality threshold. A rule
designed to produce cleaner signals produced strategic noise instead.</p>

<p>Three domains. Three rules. Same outcome.</p>

<p>Here's what the research says about why.</p>

<p>Doshi, Dowell, and Toffel (Strategic Management Journal, 2013) studied how
thousands of establishments responded to a mandatory environmental disclosure
program. Responses weren't uniform — they were moderated by organizational
characteristics. The fastest improvement came from establishments near their
headquarters and those owned by private firms. Same mandate, different
organizations, different outcomes.</p>

<p>Haapamäki and Sihvonen (International Journal of Accounting Information
Systems, 2026) analyzed 3,440 cybersecurity disclosures filed under the SEC's
new 10-K requirement. Disclosure quality varied with firm size, auditor
quality, and peer practices — and firms' actual cyber histories showed no
influence at all. Strategic discretion persisted under the mandate. And the
market's response to these newly required disclosures? Minimal. Investors and
analysts barely reacted.</p>

<p>The DOJ — in its own Corporate Enforcement Policy — draws the same
distinction. "Paper programs" versus effective ones. And what separates them
isn't the document. It's culture, leadership commitment, and reporting trust.
Characteristics that predate the rule and persist regardless of it.</p>

<p>The pattern across all of it: the rule changes what organizations are
required to do. It rarely changes what they are.</p>

<p>We keep passing rules that tell companies what to do — and the companies
that were already going to do it, do it. The ones that weren't, don't. The
rule itself changes very little.</p>

""",
    },
    {
        "slug": "wanted-the-best-counterexample",
        "title": "Wanted: The Best Counterexample",
        "date": "2026-08-05",
        "tags": ["Regulatory Policy", "Organizational Behavior"],
        "summary": ("The honest version of an argument has to survive its "
                    "best counterexample. So: what's the strongest case of a "
                    "rule that actually changed what organizations are?"),
        "body": """
<p>In No. 005 I made an argument: rules change what organizations are required
to do, but rarely change what they are. The research I cited backs it. So does
most of what I've seen in more than 15 years in telecom operations.</p>

<p>But the honest version of that argument has to survive its best
counterexample — and I'd rather go looking for it than wait for it to find
me.</p>

<p>So here's the question: what's the strongest case you've seen of a rule
that actually changed what organizations are? Not compliance on paper — real,
durable change in how firms behave, staff, invest, or think. A regulation that
built capacity rather than just revealing who already had it.</p>

<p>Seatbelt-style engineering mandates? SOX internal controls, a decade on?
Something in your industry I've never heard of?</p>

<p>I have a candidate or two of my own, but I'm more interested in yours.</p>


""",
    },
    {
        "slug": "what-the-broadband-labels-revealed",
        # Meta description (160 characters or fewer); the summary stays the teaser.
        "description": "The FCC's broadband labels were the same for all 35 ISPs in a 2025 study; the results were not. The rule seems to have revealed capacity more than created it.",
        "sources": [
            {"name": "Obar & Chen (2025), broadband label compliance study, York University",
             "publisher": ("TPRC conference paper (SSRN) \u2014 conference proceedings, not a peer-reviewed journal "
                           "publication")},
            {"name": "Ettredge et al., disclosure compliance and governance", "publisher": "Review of Accounting Studies"},
            {"name": "Trebbi et al., economies of scale in regulatory compliance"},
        ],
        "title": "What the Broadband Labels Revealed",
        "date": "2026-08-10",
        "tags": ["Telecom", "FCC", "Mandatory Disclosure"],
        "summary": ("The FCC's broadband nutrition labels were the same for all "
                    "35 ISPs a 2025 study scored; the results were not. The rule seems "
                    "to have revealed compliance capacity more than it created it."),
        "body": """
<p>In 2021, Congress mandated "broadband nutrition labels" — standardized
disclosures of pricing, fees, and speeds, modeled on FDA food labels. The FCC
adopted the rules in November 2022. Unanimously. Full compliance was required
by October 2024.</p>

<p>I've spent more than 15 years in telecom operations. Here's how it played out.</p>

<p>A 2025 study by Obar and Chen (York University, presented at TPRC) assessed
35 ISPs against ten FCC-mandated criteria — label placement, formatting,
machine-readability, required policy links. The average score: 5.2 out of 10.
Only sixteen of 35 properly placed labels at the point of sale. Not a single
provider received full marks.</p>

<p>On average, compliance tracked size — larger ISPs scored 5.8, medium 5.4,
smaller 3.75. But the averages hide the more interesting finding. Three small
ISPs scored zero. No compliant label at all. And one of the highest scores in
the entire study — 7.5 out of 10 — belonged to a small regional ISP, one of
the smallest providers in the sample, tied with a fiber provider.</p>

<p>That looks more like capacity than size, though 35 labels can't separate
the two. And it's consistent with what the academic literature has been
saying for years. Research on SEC
disclosure compliance (Ettredge et al., Review of Accounting Studies) found
noncompliant firms weren't smaller than compliant ones — they had weaker
governance. Work on regulatory cost (Trebbi et al.) documents economies of
scale in compliance.</p>

<p>The mandate was the same for all 35 providers; the results were not. In this
sample, the rule seems to have revealed compliance capacity more than it
created it.</p>

<p>Meanwhile, enforcement never materialized — and at its July 2026 Open
Meeting, the FCC scaled the label requirements back, citing compliance
burdens.</p>

<p>The label was supposed to fix an information asymmetry between providers
and consumers. The asymmetry that actually determined the outcome was inside
the firms — between organizations with the capacity to comply and
organizations without it.</p>

""",
    },
    {
        "slug": "the-dashboard-is-green",
        "sources": [
            {"name": ("Bevan, G., & Hood, C. (2006). What's measured is what matters: Targets and gaming in the English "
                      "public health care system. Public Administration, 84(3), 517\u2013538."),
             "url": "https://doi.org/10.1111/j.1467-9299.2006.00600.x"},
            {"name": ("Strathern, M. (1997). \u2018Improving ratings\u2019: Audit in the British University system. "
                      "European Review, 5(3), 305\u2013321."),
             "url": "https://doi.org/10.1002/(SICI)1234-981X(199707)5:3<305::AID-EURO184>3.0.CO;2-4"},
            # Confirmed in Harvard Library's catalogue record of the volume (via Open Library; OCLC 5848665).
            {"name": ("Goodhart, C. A. E. (1975). Problems of monetary management: The U.K. experience. In Papers in "
                      "Monetary Economics (Vol. 1). Reserve Bank of Australia."),
             "url": "https://openlibrary.org/books/OL50478173M"},
            # Confirmed in ERIC (ED303512), which gives the Evaluation Center at Western Michigan University.
            {"name": ("Campbell, D. T. (1976). Assessing the impact of planned social change (Occasional Paper "
                      "Series No. 8). Evaluation Center, Western Michigan University. ERIC ED303512."),
             "url": "https://eric.ed.gov/?id=ED303512"},
        ],
        # Meta description (160 characters or fewer); the summary stays the teaser.
        "description": "Goodhart's and Campbell's Laws warned fifty years ago: a metric changes what an organization reports, not what it is. We built the dashboards anyway.",
        "title": "The Dashboard Is Green",
        "date": "2026-08-12",
        "tags": ["Metrics", "Goodhart's Law", "Data Governance"],
        "summary": ("Goodhart's Law and Campbell's Law warned us fifty years "
                    "ago: the metric changes what the organization reports, "
                    "not what the organization is. We built the dashboards "
                    "anyway."),
        "body": """
<p>If you build reporting infrastructure for a living, you've watched this
happen.</p>

<p>Leadership picks a metric. The metric becomes a target. The target gets a
dashboard. And then the number starts improving — while the thing the number
was supposed to measure doesn't move at all. Sometimes it gets worse.</p>

<p>Everyone in the room knows. Nobody says it. The dashboard is green.</p>

<p>This pattern has a name — two, actually. Goodhart's Law (1975), in the later
phrasing by Marilyn Strathern (1997): when a measure becomes a target, it ceases
to be a good measure. Campbell's Law
(1976): the more a quantitative indicator is used for decision-making, the
more it corrupts the very process it was meant to monitor. Two researchers,
working independently, warned us fifty years ago. We built the dashboards
anyway.</p>

<p>The case studies are brutal. Wells Fargo set a cross-selling target — eight
accounts per customer — and wired incentives to it. Employees opened millions
of unauthorized accounts. The metric hit its numbers right up until the moment
it detonated. Waiting-time targets in the English NHS, documented by Bevan and
Hood in Public Administration, produced delayed referrals to
keep the clock from starting, minor procedures scheduled to reset it, easy
cases prioritized while complex ones waited. Wait-time metrics improved.
Waiting didn't.</p>

<p>Here's what fifty years of evidence says, and it's the same thing this
series has been saying about federal rules: the metric changes what the
organization reports. It doesn't change what the organization is. People don't
game numbers because they're dishonest — they game them because the metric
became the job, and the metric was never the job.</p>

<p>Every reporting requirement — a federal disclosure rule, a compliance
program, a KPI on an executive dashboard — is a bet that measuring a thing
will improve it. Fifty years of research says: only if the capacity and the
culture underneath already point that way. Otherwise you get a green dashboard
and a red reality.</p>

<p>Most organizations have a version of this.</p>

""",
    },
    {
        "slug": "say-something-vs-build-something",
        "sources": [
            # Both confirmed through the Federal Register API (federalregister.gov/api/v1), 15 Dec 2026.
            {"name": ("Federal Communications Commission. (1996, August 2). Compatibility of Wireless Services With "
                      "Enhanced 911 (Report and Order, CC Docket No. 94-102, FCC 96-264). Federal Register, 61, 40348."),
             "url": "https://www.federalregister.gov/documents/1996/08/02/96-19662/compatibility-of-wireless-services-with-enhanced-911"},
            {"name": ("Federal Communications Commission. (1999, November 4). Wireless Radio Services; Compatibility "
                      "With Enhanced 911 Emergency Calling Systems (CC Docket No. 94-102, FCC 99-245). Federal "
                      "Register, 64, 60126."),
             "url": ("https://www.federalregister.gov/documents/1999/11/04/99-28483/"
                     "wireless-radio-services-compatibility-with-enhanced-911-emergency-calling-systems")},
            {"name": ("Coates, J. C., & Srinivasan, S. (2014). SOX after ten years: A multidisciplinary review. "
                      "Accounting Horizons, 28(3), 627\u2013671."),
             "url": "https://doi.org/10.2308/acch-50759"},
        ],
        # Meta description (160 characters or fewer); the summary stays the teaser.
        "description": "Some rules require organizations to say something; others, to build something. The second kind has the clearest track record of changing them.",
        "title": "Say Something vs. Build Something",
        "date": "2026-08-17",
        "tags": ["Regulatory Policy", "SOX", "Telecom"],
        "summary": ("There are rules that require organizations to say "
                    "something and rules that require them to build "
                    "something. The second kind has the clearest track record "
                    "of changing what organizations are."),
        "body": """
<p>Across the earlier issues in this series I've made the same argument from
different angles: rules change what organizations are required to do, but rarely change what they are.
Disclosure mandates get absorbed by whatever the organization already is — its
capacity, its culture, its governance.</p>

<p>A fair question follows: can regulation change what organizations are at
all?</p>

<p>Yes. But not the kind we keep writing.</p>

<p>There are two kinds of mandates. Rules that require organizations to SAY
something — disclose the breach, post the label, file the 8-K. And rules that
require organizations to BUILD something. The evidence in the earlier issues
in this series is about the first kind. The second kind behaves differently, and my own
industry produced the best example I know.</p>

<p>In 1996 and 1999, the FCC ordered wireless carriers to be able to locate
911 callers — Phase II required latitude and longitude within 50 to 300
meters. There was no document a carrier could file to satisfy that. The FCC's
own implementation record describes what compliance required: developing new
location technologies, upgrading networks, and coordinating across carriers,
vendors, and public safety agencies. Carriers fought it. They requested
waivers. Deployment ran slow. But you cannot paper-comply with an accuracy
standard — and the capability got built. The location infrastructure that
mandate forced into existence now underpins far more than emergency
calling.</p>

<p>SOX Section 404 tells a similar story with an honest asterisk. It didn't
just require companies to report on internal controls — it required the
controls to exist and to survive an audit. John Coates and Suraj Srinivasan's
review of more than 120 studies (Accounting Horizons, 2014) found the
institutions SOX created survived intact and financial reporting quality
appears to have improved — though causal attribution is weak, and the costs
fell disproportionately on smaller firms. Even a capacity mandate routes
through capacity distribution. There's no escaping that. But note what nobody
claims about Section 404: that firms satisfied it with a filing.</p>

<p>So here's the pattern, stated plainly.</p>

<p>Disclosure mandates are cheap to write, cheap to comply with, and cheap to
verify — which is exactly why we keep writing them. A timing window costs the
regulator a paragraph and costs the firm a template. Capacity mandates are
expensive, slow, contested, and hard to specify. They're also the kind with
the clearest track record of changing what organizations are.</p>

<p>We regulate the announcement because the announcement is what we can afford
to regulate. Then we're surprised the announcement is all we get.</p>

<p>If the outcome is what we want, the capacity is what we have to require.
Everything else is asking organizations to describe themselves — and they
will, in exactly the way the earlier issues in this series predict.</p>

""",
    },
    {
        "slug": "a-fair-fight-with-sox-404",
        # Meta description (160 characters or fewer); the summary stays the teaser.
        "description": "Arguing against myself: SOX Section 404 is the strongest counterexample to this series' thesis. The argument survives, and comes out more precise.",
        "sources": [
            {"name": ("Coates, J. C., & Srinivasan, S. (2014). SOX after ten years: A multidisciplinary review. "
                      "Accounting Horizons, 28(3), 627\u2013671."),
             "url": "https://doi.org/10.2308/acch-50759"},
        ],
        "title": "A Fair Fight with SOX 404",
        "date": "2026-08-19",
        "tags": ["SOX", "Regulatory Policy", "Compliance"],
        "summary": ("Arguing against myself: SOX Section 404 is the strongest "
                    "counterexample to this series' thesis. The argument "
                    "survives — but comes out more precise than it went in."),
        "body": """
<p>Since the start of this series I've been arguing that rules change what
organizations are required to do — but rarely change what they are. Today I'm arguing against
myself, because every argument deserves a fair fight against its best
counterexample.</p>

<p>The strongest one I know is Sarbanes-Oxley (SOX) Section 404. And the case
is real. It didn't ask firms to describe their internal controls — it required
the controls to exist and survive an independent audit. Two decades later, the
infrastructure it forced into existence — control documentation, testing
regimes, audit committee muscle — is simply how public-company financial
reporting works now. Coates and Srinivasan's review of more than 120 studies
(Accounting Horizons, 2014) found the institutions SOX built survived intact
and reporting quality appears to have improved. If my thesis were "regulation
never changes organizations," SOX would break it.</p>

<p>But the same review cuts back the other way on three fronts.</p>

<p>Causal attribution is weak. Reporting quality rose after SOX, but the
research can't cleanly separate the rule's effect from everything else that
changed after Enron and WorldCom — including the scared-straight effect of
watching two giants implode.</p>

<p>The costs fell disproportionately on smaller firms — so heavily that
Congress permanently exempted thousands of smaller companies from the audit
requirement. The mandate that worked was also the mandate a large share of
firms were eventually excused from. Capacity determined who could even afford
to be changed by it.</p>

<p>And the part of SOX that worked was precisely the part that couldn't be
satisfied with paperwork. The certification and disclosure provisions — the
say-something parts — produced exactly the boilerplate this series has been
documenting from the start.</p>

<p>So the honest scorecard: regulation can change what organizations are —
when it mandates capability, verifies it independently, and the regulated
firms can bear the cost. That's a narrow gate, and most rules never attempt
it, because that kind of rule is expensive, slow, and fought at every
step.</p>

<p>My argument survives — but it comes out more precise than it went in.
That's what counterexamples are for.</p>

""",
    },
    {
        "slug": "gulf-coast-who-the-money-moves-through",
        # Meta description (160 characters or fewer); the summary stays the teaser.
        "description": "BEAD money is headed for northwest Florida and south Alabama. Compliance capacity may matter as much as construction capability in who gets to build.",
        "sources": [
            {"name": "BEAD program and award announcements", "publisher": "NTIA"},
            {"name": "Provisional award list", "publisher": "ADECA (Alabama Department of Economic and Community Affairs)"},
            {"name": "Office of Broadband", "publisher": "FloridaCommerce"},
        ],
        "title": "Gulf Coast: Who the Money Moves Through",
        "date": "2026-08-24",
        "tags": ["BEAD", "Broadband", "Gulf Coast", "Telecom"],
        "summary": ("BEAD money is headed for northwest Florida and south "
                    "Alabama. Five years of process shaped who gets to build, and "
                    "the compliance stack may matter as much as construction "
                    "capability in deciding it."),
        "body": """
<p>One of the largest federal broadband programs is headed for the counties
around us. Florida was allocated $1.17 billion. Alabama, $1.4 billion. The unserved locations this money
targets are disproportionately rural — the Panhandle, the Black Belt, the
counties between Pensacola and Montgomery. I've spent more than 15 years in
telecom operations.</p>

<p>Here's the timeline that should get more attention than it does.</p>

<p>The law passed in November 2021. Florida filed its letter of intent in July
2022. The challenge process — determining which locations actually qualify —
wasn't approved until April 2025. Then in June 2025, the federal government
rewrote the program rules mid-stream, rescinding prior guidance and giving
every state 90 days to redo its work. Florida's final proposal went in that
October. NTIA approved it in January 2026. Construction was scheduled to start in spring 2026.</p>

<p>Five years from law to shovels. The program's first half-decade produced,
almost exclusively, compliance documents.</p>

<p>Now look at who came through the process. Alabama's provisional award list
is instructive. The largest awards went to national providers. That part
surprises no one. But keep reading the list: smaller rural telephone
companies also won awards of $3.2 million to $9.4 million. Small rural Alabama
telcos, competing and winning.</p>

<p>My read is that what separated the small providers who won from the ones
who never made the list was less their size than their capacity to survive the
process: federal grant applications, letters of credit, environmental reviews,
labor certifications, challenge filings. The providers with grant-writing and
compliance muscle got through a five-year gauntlet. The ones without it aren't
on the list — and their absence doesn't show up in any official record. The
communities they might have served just wait for someone bigger.</p>

<p>Here's the honest tension. BEAD is the kind of program I've argued for in
this series — it mandates building something real, not describing something.
You can't paper-comply with fiber in the ground. Some of that process is the
legitimate price of spending $42 billion carefully. But a build-something
program wrapped in five years of say-something process inherits the flaw it
was designed to avoid: the compliance stack may matter as much as construction
capability in deciding who gets to build.</p>

<p>For northwest Florida and south Alabama, that's not an abstraction. It
determines which counties get fiber from a national provider or a local one.</p>

<p>The money is on its way. Worth watching who it moves through.</p>

""",
    },
]


# =============================================================================
# APP — you shouldn't need to edit past this line
# =============================================================================

app = Flask(__name__)
app.secret_key = "change-me-before-deploying"  # only used for flash messages

PORTRAIT_FILE = os.path.join(HERE, "headshot.jpg")


def portrait_url(building=False):
    """Local headshot.jpg if present, otherwise the placeholder in ABOUT."""
    if os.path.exists(PORTRAIT_FILE):
        return "headshot.jpg" if building else url_for("portrait")
    return ABOUT["portrait"]


def headshot_abs_url():
    return f"{SITE['base_url']}/headshot.jpg"


def person_json_ld():
    """schema.org ProfilePage/Person, serialized with json.dumps. '</' is
    escaped so no string value can close the <script> element early."""
    org = lambda name, kind="CollegeOrUniversity": {"@type": kind, "name": name}
    alumni = [org("University of West Florida"), org("Pensacola State College")]
    if DEGREE_STAGE in ("conferred", "faculty"):
        alumni.append(org("University of South Alabama"))
    person = {
        "@type": "Person",
        "@id": PERSON_ID,
        "name": "Timothy D. Spivey",
        "alternateName": ["Timothy Spivey", "T. D. Spivey"],
        "url": SITE["base_url"],
        "image": headshot_abs_url(),
        "jobTitle": DEGREE["job_title"],
        "affiliation": org("University of South Alabama"),
        "alumniOf": alumni,
        "memberOf": org("ISACA", "Organization"),
        "knowsAbout": ["Business analytics", "Cybersecurity governance",
                       "Mandatory breach disclosure", "Broadband markets"],
        # No profile-level GitHub link (Tim, 15 Dec 2026); project repositories are linked where they are shown.
        "sameAs": [u for u in (SITE["links"]["scholar"], SITE["links"]["linkedin"], ORCID_URL) if u],
    }
    if not person["jobTitle"]:
        del person["jobTitle"]
    if DEGREE_STAGE == "faculty" and _pos_school:
        person["affiliation"] = org(_pos_school)
        person["worksFor"] = org(_pos_school)
    if DEGREE_STAGE in ("conferred", "faculty"):
        person["honorificSuffix"] = "PhD"
    data = {"@context": "https://schema.org", "@type": "ProfilePage",
            "mainEntity": person}
    return json.dumps(data, ensure_ascii=False, indent=2).replace("</", "<\\/")


def contact_rows():
    """(label, address) pairs for the Contact section, primary first."""
    # No consulting row (Tim's decision T3, 15 Dec 2026): the personal site lists research and teaching only.
    if RESEARCH_EMAIL:
        return [("Research & academic", RESEARCH_EMAIL),
                ("Students and teaching", SITE["email"])]
    return [("Research, students and teaching", SITE["email"])]


def existing_file(name):
    """name if it is set and the file exists beside site.py, else ""."""
    if shown(name) and os.path.exists(os.path.join(HERE, name)):
        return name
    return ""


def teaching_statement_url():
    return existing_file(TEACHING_STATEMENT_PDF)


FAVICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<rect width="64" height="64" rx="12" fill="#0d1b2a"/>
<text x="32" y="43" text-anchor="middle" font-family="'Playfair Display', Georgia, serif"
 font-size="30" font-weight="700" fill="#e2c84b">TS</text>
</svg>
"""


# Shared by the main page and the blog. Below 768px the link list is replaced
# by a <details> menu, which opens and closes without JavaScript.
# --- Shared page pieces ---------------------------------------------------------------------------------------------
# One source for the head, base styles and footer of every page: the home page (TEMPLATE), the subpages (_BLOG_HEAD /
# _BLOG_FOOT) and the playbook page (scripts/build_playbook_page.py renders HEAD_COMMON and _BLOG_FOOT from here).
# Google Analytics stays off until the visitor accepts (Tim's decision T4, 15 Dec 2026). The head only sets Consent Mode
# defaults to "denied" and loads nothing; CONSENT_PARTIAL (in the footer) loads gtag.js and calls `config` only after
# "Accept analytics", now or on a later visit (the choice is kept in localStorage).
GA_HEAD = r"""{% if site.ga_measurement_id %}
  <!-- Google Analytics 4: nothing loads or is sent before consent -->
  <script>
    window.dataLayer = window.dataLayer || [];
    function gtag(){dataLayer.push(arguments);}
    gtag('consent', 'default', {analytics_storage: 'denied', ad_storage: 'denied', ad_user_data: 'denied', ad_personalization: 'denied'});
  </script>
{% endif %}"""

CONSENT_PARTIAL = r"""{% if site.ga_measurement_id %}
<style>
  .consent { position: fixed; left: 1rem; right: 1rem; bottom: 1rem; z-index: 150; max-width: 34rem; margin: 0 auto;
    background: #ffffff; color: #16222d; border: 1px solid #ddd9cd; border-radius: 12px; padding: 1rem 1.1rem;
    box-shadow: 0 12px 48px rgba(13,27,42,.18); font: .9rem/1.5 'Inter', sans-serif; text-align: left; }
  .consent[hidden] { display: none; }
  .consent p { margin: 0 0 .75rem; }
  .consent a { color: #7a6304; }
  .consent-actions { display: flex; flex-wrap: wrap; gap: .5rem; }
  .consent button, .consent-open { font: inherit; cursor: pointer; }
  .consent button { min-height: 44px; padding: .5rem 1rem; border-radius: 8px; border: 1px solid #0d1b2a; }
  .consent .consent-accept { background: #0d1b2a; color: #ffffff; }
  .consent .consent-decline { background: #ffffff; color: #0d1b2a; }
  .consent button:focus-visible, .consent-open:focus-visible { outline: 3px solid #7a6304; outline-offset: 2px; }
  .consent-open { background: none; border: 0; padding: 0; color: #e2c84b; text-decoration: underline; text-underline-offset: 2px; font-size: inherit; }
</style>
<div id="consent" class="consent" role="region" aria-label="Analytics consent" hidden>
  <p>May this site count your visit with Google Analytics? Nothing is loaded or sent unless you accept. <a href="/privacy">Privacy</a></p>
  <div class="consent-actions">
    <button type="button" class="consent-accept" data-consent="granted">Accept analytics</button>
    <button type="button" class="consent-decline" data-consent="denied">Decline</button>
  </div>
</div>
<script>
(function () {
  var KEY = 'analytics-consent', box = document.getElementById('consent'), loaded = false;
  function read() { try { return localStorage.getItem(KEY); } catch (e) { return null; } }
  function save(v) { try { localStorage.setItem(KEY, v); } catch (e) {} }
  function load() {
    if (loaded) { return; }
    loaded = true;
    gtag('consent', 'update', {analytics_storage: 'granted'});
    var s = document.createElement('script');
    s.async = true;
    s.src = 'https://www.googletagmanager.com/gtag/js?id={{ site.ga_measurement_id }}';
    document.head.appendChild(s);
    gtag('js', new Date());
    gtag('config', '{{ site.ga_measurement_id }}');
  }
  function choose(v) {
    save(v);
    box.hidden = true;
    if (v === 'granted') { load(); } else { gtag('consent', 'update', {analytics_storage: 'denied'}); }
  }
  box.querySelectorAll('[data-consent]').forEach(function (b) {
    b.addEventListener('click', function () { choose(b.getAttribute('data-consent')); });
  });
  document.querySelectorAll('[data-consent-open]').forEach(function (b) {
    b.addEventListener('click', function () { box.hidden = false; box.querySelector('button').focus(); });
  });
  var choice = read();
  if (choice === 'granted') { load(); } else if (choice !== 'denied') { box.hidden = false; }
})();
</script>
{% endif %}"""

HEAD_COMMON = r"""  <link rel="icon" href="/favicon.ico" sizes="any" />
  <link rel="icon" href="/static/favicon.svg" type="image/svg+xml" />
  <meta name="theme-color" content="{{ site.theme_color }}" />
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=Playfair+Display:wght@400;700&display=swap" rel="stylesheet" />
""" + GA_HEAD

BASE_CSS = r"""    *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }

    :root {
      --navy:   #0d1b2a;
      --blue:   #223b52;
      --accent: #b8970a;
      --accent-lit: #e2c84b;
      --accent-text: #7a6304;
      --light:  #f8f2dc;
      --sand:   #f4f2ed;
      --text:   #16222d;
      --muted:  #5a6a78;
      --border: #ddd9cd;
      --white:  #ffffff;
      --radius: 12px;
      --shadow: 0 4px 24px rgba(13,27,42,.08);
      --shadow-lg: 0 12px 48px rgba(13,27,42,.14);
    }

    html { scroll-behavior: smooth; }

    body {
      font-family: 'Inter', sans-serif;
      color: var(--text);
      background: var(--white);
      line-height: 1.65;
      -webkit-font-smoothing: antialiased;
    }

    /* NAV */
    nav {
      position: fixed; top: 0; left: 0; right: 0; z-index: 100;
      backdrop-filter: blur(14px) saturate(160%);
      background: rgba(255,255,255,.88);
      border-bottom: 1px solid var(--border);
      height: 64px;
      display: flex; align-items: center;
    }
    .nav-inner {
      max-width: 1100px; margin: 0 auto; padding: 0 2rem;
      width: 100%;
      display: flex; align-items: center; justify-content: space-between;
    }
    .nav-logo {
      font-family: 'Playfair Display', serif;
      font-size: 1.15rem; font-weight: 700;
      color: var(--navy); text-decoration: none;
    }
    .nav-links { display: flex; gap: 2rem; list-style: none; }
    .nav-links a {
      text-decoration: none; font-size: .875rem; font-weight: 500;
      color: var(--muted); transition: color .2s;
    }
    .nav-links a:hover, .nav-links a.active { color: var(--accent-text); }

    /* FOOTER */
    footer {
      background: var(--navy); color: rgba(255,255,255,.5);
      text-align: center; padding: 2rem; font-size: .82rem;
    }
    footer strong { color: rgba(255,255,255,.8); }
    .footer-links { margin-top: .5rem; }
    .footer-links a, .footer-privacy a { color: var(--accent-lit); text-decoration: underline; text-underline-offset: 2px; }
"""

# footer_home: the home page, which has the contact form (form notice) and the Writing link.
FOOTER = r"""<footer>
  <p><strong>{{ site.name }}</strong>{% if site.footer_degree %} &nbsp;&middot;&nbsp; {{ site.footer_degree }}{% endif %}</p>
{% if footer_home %}  <p class="footer-links">Writing: <a href="/blog/">Threshold Effects</a></p>
{% endif %}  <p style="margin-top:.4rem">&copy; {{ site.copyright_year }} {{ site.name }}. All rights reserved. Data and code carry their own licences where noted.{% if last_updated %} &nbsp;&middot;&nbsp; Last updated {{ last_updated }}{% endif %}</p>
  <p style="margin-top:.6rem; font-size:.72rem">{{ site.disclaimer }}</p>
  <p class="footer-privacy" style="margin-top:.3rem; font-size:.72rem">{% if site.ga_measurement_id %}With your consent, this site uses Google Analytics to count visits. {% endif %}{% if footer_home %}{{ site.form_note }} {% endif %}<a href="/privacy">Privacy</a>{% if site.ga_measurement_id %} &nbsp;&middot;&nbsp; <button type="button" class="consent-open" data-consent-open>Cookie settings</button>{% endif %}</p>
</footer>
""" + CONSENT_PARTIAL


NAV_CSS = r"""
    .skip-link {
      position: absolute; left: 1rem; top: -3rem; z-index: 200;
      background: var(--navy); color: var(--white); padding: .6rem 1rem;
      border-radius: 8px; font-size: .875rem; font-weight: 600; text-decoration: none;
    }
    .skip-link:focus { top: .75rem; }
    .nav-menu { display: none; position: relative; }
    .nav-menu summary {
      list-style: none; cursor: pointer; user-select: none;
      display: inline-flex; align-items: center; gap: .45rem;
      font-size: .875rem; font-weight: 600; color: var(--navy);
      padding: .45rem .85rem; border: 1px solid var(--border); border-radius: 8px;
      background: var(--white);
    }
    .nav-menu summary::-webkit-details-marker { display: none; }
    .nav-menu summary::before { content: "\2630"; font-size: 1rem; line-height: 1; }
    .nav-menu[open] summary { color: var(--accent-text); border-color: var(--accent); }
    .nav-menu[open] summary::before { content: "\2715"; }
    .nav-menu ul {
      position: absolute; right: 0; top: calc(100% + .5rem); min-width: 200px;
      list-style: none; padding: .4rem 0; background: var(--white);
      border: 1px solid var(--border); border-radius: var(--radius); box-shadow: var(--shadow-lg);
    }
    .nav-menu a {
      display: block; padding: .7rem 1.2rem; font-size: .95rem; font-weight: 500;
      color: var(--text); text-decoration: none;
    }
    .nav-menu a:hover, .nav-menu a:focus { color: var(--accent-text); background: var(--sand); }
    @media (max-width: 767px) {
      .nav-links { display: none; }
      .nav-menu { display: block; }
      .nav-inner { padding: 0 1.25rem; }
    }
"""

NAV_PARTIAL = r"""<a class="skip-link" href="#main">Skip to content</a>
<nav aria-label="Main">
  <div class="nav-inner">
    <a href="{{ home }}" class="nav-logo">{{ site.display_name }}</a>
    <ul class="nav-links">
      {% for item in nav %}<li><a href="{{ prefix ~ item.href }}"{% if active and item.href == active %} class="active" aria-current="page"{% endif %}>{{ item.label }}</a></li>{% endfor %}
    </ul>
    <details class="nav-menu">
      <summary>Menu</summary>
      <ul>
        {% for item in nav %}<li><a href="{{ prefix ~ item.href }}"{% if active and item.href == active %} class="active" aria-current="page"{% endif %}>{{ item.label }}</a></li>{% endfor %}
      </ul>
    </details>
  </div>
</nav>"""


def nav_html(on_blog=False, active=None):
    return render_template_string(
        NAV_PARTIAL, site=SITE, nav=NAV, active=active,
        prefix="/" if on_blog else "", home="/" if on_blog else "#hero")


def render(building=False):
    if SITE["contact_endpoint"]:
        action = SITE["contact_endpoint"]
    elif building:
        action = "#contact"
    else:
        action = url_for("contact")

    return render_template_string(
        TEMPLATE,
        site=SITE,
        nav_html=nav_html(),
        nav_css=NAV_CSS,
        footer_home=True,
        about_card=ABOUT_CARD,
        about=ABOUT,
        research=RESEARCH,
        streams=RESEARCH_STREAMS,
        essays=ESSAYS,
        dissertation_title=clean(DISSERTATION_TITLE),
        dissertation_chair=clean(DISSERTATION_CHAIR),
        stats=STATS,
        talks=TALKS,
        awards=AWARDS,
        contact_rows=contact_rows(),
        primary_email=RESEARCH_EMAIL or SITE["email"],
        teaching_statement=teaching_statement_url(),
        research_statement_pdf=existing_file(RESEARCH_STATEMENT_PDF),
        job_market=clean(JOB_MARKET),
        education=EDUCATION,
        references=REFERENCES,
        last_updated=date.today().strftime("%B %Y"),
        firm_name=FIRM_NAME,
        orcid_url=ORCID_URL,
        orcid_label=ORCID_LABEL,
        headshot_abs=headshot_abs_url(),
        json_ld=person_json_ld(),
        service=SERVICE,
        teaching=TEACHING,
        contact=CONTACT,
        portrait_url=portrait_url(building),
        portrait_sized=all(os.path.exists(os.path.join(HERE, "static", "img", f"headshot-{n}.{ext}"))
                           for n in (330, 660) for ext in ("jpg", "webp")),
        form_action=action,
    )


def render_threshold():
    """/threshold/ is a redirect stub: the firm site lives at its own
    domain now. GitHub Pages cannot 301, so meta-refresh + canonical."""
    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n'
        '<meta charset="UTF-8" />\n'
        '<meta http-equiv="refresh" content="0; '
        'url=https://thresholddatasciences.com/" />\n'
        '<link rel="canonical" href="https://thresholddatasciences.com/" />\n'
        '<meta name="robots" content="noindex" />\n'
        "<title>Threshold Data Sciences</title>\n</head>\n<body>\n"
        "<p>Threshold Data Sciences has moved to\n"
        '<a href="https://thresholddatasciences.com/">'
        "thresholddatasciences.com</a>.</p>\n</body>\n</html>\n"
    )


# The Threshold Effects series now has its canonical home on the firm site.
# These posts stay readable here, but each one published there carries a
# rel=canonical link (and og:url) to its numbered counterpart so search engines
# treat the firm site as the record. The template writes each post's source line
# ("No. 0XX ... First published on LinkedIn ...") from these numbers.
SERIES_NUMBER = {
    "the-faster-is-better-assumption": 1,
    "cover-yourself-8-ks": 2,
    "paper-trails-and-shadow-ai": 3,
    "shadow-it-was-the-rehearsal": 4,
    "three-rules-same-outcome": 5,
    "wanted-the-best-counterexample": 6,
    "what-the-broadband-labels-revealed": 7,
    "the-dashboard-is-green": 8,
    "say-something-vs-build-something": 9,
    "a-fair-fight-with-sox-404": 10,
    "gulf-coast-who-the-money-moves-through": 11,
}
# No. 001 is a draft on the firm site (not published there as of 15 Dec 2026), so this copy is its canonical one.
NOT_ON_FIRM_SITE = {"the-faster-is-better-assumption"}
SERIES_CANONICAL = {slug: n for slug, n in SERIES_NUMBER.items() if slug not in NOT_ON_FIRM_SITE}


def _published_posts():
    posts = [p for p in POSTS if not p.get("draft")]
    return sorted(posts, key=lambda p: p["date"], reverse=True)


def _post_view(post):
    """Post dict plus the derived fields the templates need."""
    d = datetime.strptime(post["date"], "%Y-%m-%d")
    words = len(re.findall(r"\w+", re.sub(r"<[^>]+>", " ", post["body"])))
    view = dict(post)
    view["display_date"] = f"{d.strftime('%B')} {d.day}, {d.year}"
    view["minutes"] = max(1, round(words / 200))
    view["href"] = post["slug"] + ".html"
    view["url"] = f"{SITE['base_url']}/blog/{post['slug']}.html"
    n = SERIES_CANONICAL.get(post["slug"])
    view["canonical"] = (
        f"https://thresholddatasciences.com/threshold-effects/no-{n:03d}/"
        if n else view["url"])
    view["number"] = SERIES_NUMBER.get(post["slug"])
    view["maintained_elsewhere"] = bool(n)
    view["sources"] = post.get("sources") or []
    return view


def render_blog():
    return render_template_string(
        BLOG_TEMPLATE,
        site=SITE,
        nav_html=nav_html(on_blog=True, active="blog/"),
        nav_css=NAV_CSS,
        blog=BLOG,
        posts=[_post_view(p) for p in _published_posts()],
        og_type="website",
        page_title=f"{BLOG['name']} | {SITE['name']}",
        page_desc=BLOG["meta_description"],
        page_url=f"{SITE['base_url']}/blog/",
    )


def post_json_ld(view):
    """schema.org BlogPosting for a post whose canonical URL is on this site (the firm site describes the others)."""
    if view["canonical"] != view["url"]:
        return ""
    data = {"@context": "https://schema.org", "@type": "BlogPosting", "headline": view["title"],
            "description": view.get("description") or view["summary"], "url": view["url"],
            "mainEntityOfPage": view["url"], "datePublished": view["date"],
            "dateModified": view.get("updated") or view["date"],
            "author": {"@type": "Person", "@id": PERSON_ID, "name": SITE["name"], "url": SITE["base_url"]},
            "isPartOf": {"@type": "Blog", "name": BLOG["name"], "url": f"{SITE['base_url']}/blog/"}}
    return json.dumps(data, ensure_ascii=False, indent=2).replace("</", "<\\/")


def render_post(post):
    view = _post_view(post)
    return render_template_string(
        POST_TEMPLATE,
        site=SITE,
        nav_html=nav_html(on_blog=True, active="blog/"),
        nav_css=NAV_CSS,
        blog=BLOG,
        post=view,
        page_title=f"{view['title']} | {BLOG['name']}",
        page_desc=view.get("description") or view["summary"],
        page_url=view["url"],
        canonical=view["canonical"],
        post_json_ld=post_json_ld(view),
    )


PORTFOLIO_JSON = os.path.join(HERE, "static", "data", "portfolio.json")


# Two layouts of the event-study chart. The page shows the narrow one when the card is narrow (container query), so
# axis text stays at least 11 px on screen: wide 13 units at >= 440 px of card; narrow 12 units at about 300 px.
MEDICAID_LAYOUTS = {
    "wide": {"w": 560, "h": 230, "left": 40, "right": 12, "top": 10, "bottom": 28, "every": 1},
    "narrow": {"w": 280, "h": 210, "left": 32, "right": 6, "top": 10, "bottom": 26, "every": 2},
}


def _medicaid_chart(card, layout, default=0):
    """Positions for the event-study chart (SVG user units). Values come from the card; nothing is computed
    here but layout. `every` = label every nth year on the x axis (the narrow layout labels even years)."""
    g = MEDICAID_LAYOUTS[layout]
    w, h, left, right, top, bottom = g["w"], g["h"], g["left"], g["right"], g["top"], g["bottom"]
    pts = card["points"]
    ticks = [t["value"] for t in card["y_ticks"]]
    y_max = max(1.0, max(p["hi"] for p in pts))
    y_min = min(ticks)
    step = (w - left - right) / len(pts)

    def y(v):
        return round(top + (y_max - v) / (y_max - y_min) * (h - top - bottom), 1)

    points = [dict(p, x=round(left + step * (i + .5), 1), y=y(p["estimate"]), ylo=y(p["lo"]), yhi=y(p["hi"]),
                   label=(p["t"] % g["every"] == 0))
              for i, p in enumerate(pts)]
    return {"layout": layout, "w": w, "h": h, "left": left, "right": right, "top": top, "bottom": bottom,
            "step": round(step, 1), "zero": y(0), "points": points,
            "ticks": [{"y": y(t["value"]), "display": t["display"]} for t in card["y_ticks"]]}


def _medicaid_charts(card, default=0):
    return {"default": default,
            "default_readout": next(p["readout"] for p in card["points"] if p["t"] == default),
            "layouts": [_medicaid_chart(card, k, default) for k in ("wide", "narrow")]}


def render_privacy():
    return render_template_string(
        PRIVACY_TEMPLATE,
        site=SITE,
        nav_html=nav_html(on_blog=True),
        nav_css=NAV_CSS,
        blog=BLOG,
        og_type="website",
        contact_email=RESEARCH_EMAIL or SITE["email"],
        updated=PRIVACY_UPDATED,
        page_title=f"Privacy | {SITE['name']}",
        page_desc="What timothydspivey.com collects (Google Analytics, Google Fonts, the contact form) and how to opt out.",
        page_url=f"{SITE['base_url']}/privacy",
    )


def render_portfolio():
    with open(PORTFOLIO_JSON, encoding="utf-8") as fh:
        data = json.load(fh)
    cards = {c["id"]: c for c in data["cards"]}
    return render_template_string(
        PORTFOLIO_TEMPLATE,
        site=SITE,
        nav_html=nav_html(on_blog=True, active="portfolio"),
        nav_css=NAV_CSS,
        page_css=PORTFOLIO_CSS,
        blog=BLOG,
        cards=cards,
        med=_medicaid_charts(cards["medicaid"]),
        og_type="website",
        og_image="static/portfolio-card.png",
        og_image_alt=f"Data portfolio: public data, honest tests. {SITE['name']}",
        page_title=f"Data portfolio | {SITE['name']}",
        page_desc=("Data projects by Timothy D. Spivey: public data and honest tests, each with a small interactive "
                   "preview and links to the analysis, code or data where public."),
        page_url=f"{SITE['base_url']}/portfolio",
    )


def blog_feed_xml():
    items = []
    for p in _published_posts():
        link = f"{SITE['base_url']}/blog/{p['slug']}.html"
        pub = datetime.strptime(p["date"], "%Y-%m-%d").strftime(
            "%a, %d %b %Y 12:00:00 GMT")
        items.append(
            "<item>"
            f"<title>{xml_escape(p['title'])}</title>"
            f"<link>{link}</link>"
            f'<guid isPermaLink="true">{link}</guid>'
            f"<pubDate>{pub}</pubDate>"
            f"<description>{xml_escape(p['summary'])}</description>"
            "</item>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0"><channel>'
        f"<title>{xml_escape(BLOG['name'])}</title>"
        f"<link>{SITE['base_url']}/blog/</link>"
        f"<description>{xml_escape(BLOG['meta_description'])}</description>"
        f"<language>en-us</language>"
        + "".join(items)
        + "</channel></rss>\n"
    )


# Sitemap lastmod for the home page. Set by hand when its content changes (keeps the build byte-stable).
HOME_UPDATED = "2026-12-15"


def _portfolio_built():
    """Newest built_at date in static/data/portfolio.json (written by tools/build_portfolio_data.py)."""
    with open(PORTFOLIO_JSON, encoding="utf-8") as fh:
        return max(c["built_at"][:10] for c in json.load(fh)["cards"])


def sitemap_xml():
    """Pages whose canonical URL is on this site. Leaves out /threshold/ (a
    redirect stub), the archived playbook pages (noindex) and the series posts whose canonical is the firm site.
    No lastmod on undated pages, so the build stays byte-for-byte stable."""
    base = SITE["base_url"]
    posts = _published_posts()
    # The retention playbook is an archive (noindex since 15 Dec 2026) and is left out.
    urls = [(f"{base}/", HOME_UPDATED),
            (f"{base}/portfolio", _portfolio_built()),
            (f"{base}/privacy", PRIVACY_UPDATED_ISO),
            (f"{base}/blog/", max(p.get("updated") or p["date"] for p in posts))]
    for p in _published_posts():
        v = _post_view(p)
        if v["canonical"] == v["url"]:
            urls.append((v["url"], p.get("updated") or p["date"]))
    rows = "".join(
        f"  <url><loc>{xml_escape(u)}</loc>"
        + (f"<lastmod>{d}</lastmod>" if d else "") + "</url>\n"
        for u, d in urls)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + rows + "</urlset>\n")


@app.route("/sitemap.xml")
def sitemap():
    return app.response_class(sitemap_xml(), mimetype="application/xml")


@app.route("/robots.txt")
def robots():
    return send_from_directory(HERE, "robots.txt", mimetype="text/plain")


@app.route("/")
def index():
    return render()


@app.route("/threshold/")
def threshold_page():
    return render_threshold()


@app.route("/blog/")
def blog_index():
    return render_blog()


@app.route("/blog/<slug>.html")
def blog_post(slug):
    for p in _published_posts():
        if p["slug"] == slug:
            return render_post(p)
    abort(404)


@app.route("/blog/feed.xml")
def blog_feed():
    return app.response_class(blog_feed_xml(), mimetype="application/rss+xml")


@app.route("/favicon.ico")
def favicon_ico():
    return send_from_directory(HERE, "favicon.ico", mimetype="image/vnd.microsoft.icon")


@app.route("/headshot.jpg")
def portrait():
    return send_from_directory(HERE, "headshot.jpg")


@app.route("/clocktower.jpg")
def clocktower():
    return send_from_directory(HERE, "clocktower.jpg")


@app.route("/teaching-statement.pdf")
def teaching_statement():
    return send_from_directory(HERE, "teaching-statement.pdf")


@app.route("/timothy-spivey-cv.pdf")
def cv():
    return send_from_directory(HERE, "timothy-spivey-cv.pdf")


@app.route("/thanks.html")
def thanks_page():
    return render_thanks()


@app.errorhandler(404)
def not_found(_err):
    return render_not_found(), 404


@app.route("/privacy")
@app.route("/privacy.html")
def privacy_page():
    return render_privacy()


@app.route("/portfolio")
@app.route("/portfolio.html")
def portfolio_page():
    return render_portfolio()


# Static on GitHub Pages too: Pages serves /retention-playbook from the .html file.
@app.route("/retention-playbook")
@app.route("/retention-playbook.html")
def retention_playbook():
    return send_from_directory(HERE, "retention-playbook.html")


# The archived first version (tag playbook-v1), noindex; Pages serves it from the .html file.
@app.route("/retention-playbook-v1")
@app.route("/retention-playbook-v1.html")
def retention_playbook_v1():
    return send_from_directory(HERE, "retention-playbook-v1.html")


@app.route("/contact", methods=["POST"])
def contact():
    """Local fallback — prints the submission to your terminal.

    For a real deploy set SITE["contact_endpoint"] to a Formspree URL (or wire
    an SMTP send in here); a static host cannot run this route.
    """
    fields = {k: request.form.get(k, "") for k in
              ("first_name", "last_name", "email", "topic", "message")}
    app.logger.info("Contact form submission: %s", fields)
    flash("Thanks - your message was received.")
    return redirect(url_for("index") + "#contact")


def build():
    """Write standalone index.html + blog/ you can upload to any static host."""
    out = os.path.join(HERE, "index.html")
    with app.test_request_context():
        html = render(building=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(html)
    print("Wrote", out)

    fav = os.path.join(HERE, "static", "favicon.svg")
    os.makedirs(os.path.dirname(fav), exist_ok=True)
    with open(fav, "w", encoding="utf-8") as fh:
        fh.write(FAVICON_SVG)
    print("Wrote", fav)

    th_dir = os.path.join(HERE, "threshold")
    os.makedirs(th_dir, exist_ok=True)
    th_out = os.path.join(th_dir, "index.html")
    with app.test_request_context():
        th_html = render_threshold()
    with open(th_out, "w", encoding="utf-8") as fh:
        fh.write(th_html)
    print("Wrote", th_out)

    pv_out = os.path.join(HERE, "privacy.html")
    with app.test_request_context():
        pv_html = render_privacy()
    with open(pv_out, "w", encoding="utf-8") as fh:
        fh.write(pv_html)
    print("Wrote", pv_out)

    for name, render_page in (("thanks.html", render_thanks), ("404.html", render_not_found)):
        out_path = os.path.join(HERE, name)
        with app.test_request_context():
            page_html = render_page()
        with open(out_path, "w", encoding="utf-8") as fh:
            fh.write(page_html)
        print("Wrote", out_path)

    pf_out = os.path.join(HERE, "portfolio.html")
    with app.test_request_context():
        pf_html = render_portfolio()
    with open(pf_out, "w", encoding="utf-8") as fh:
        fh.write(pf_html)
    print("Wrote", pf_out)

    blog_dir = os.path.join(HERE, "blog")
    os.makedirs(blog_dir, exist_ok=True)
    with app.test_request_context():
        pages = [("index.html", render_blog())]
        pages += [(p["slug"] + ".html", render_post(p))
                  for p in _published_posts()]
    pages.append(("feed.xml", blog_feed_xml()))
    for name, content in pages:
        path = os.path.join(blog_dir, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
        print("Wrote", path)
    # A post removed from POSTS or marked draft must not stay live as a stale copy.
    keep = {name for name, _ in pages}
    for name in sorted(os.listdir(blog_dir)):
        if name.endswith(".html") and name not in keep:
            os.remove(os.path.join(blog_dir, name))
            print("Removed", os.path.join(blog_dir, name), "(not a published post)")

    sm = os.path.join(HERE, "sitemap.xml")
    with open(sm, "w", encoding="utf-8") as fh:
        fh.write(sitemap_xml())
    print("Wrote", sm)

    if not SITE["contact_endpoint"]:
        print("Note: set SITE['contact_endpoint'] to a Formspree URL - the "
              "contact form has nowhere to post in a static build.")

    missing = missing_images()
    if missing:
        raise SystemExit("Build failed: images referenced but not in the repository:\n  " + "\n  ".join(missing))


IMG_REFS = re.compile(r'<(?:img|source)\b[^>]*?\b(?:src|srcset)="([^"]+)"'
                      r'|<meta property="og:image" content="([^"]+)"')


def missing_images():
    """Every image a built page references (img/src, source/srcset, og:image on this domain) must exist in the
    repository. Returns "page: reference" for each one that doesn't."""
    pages = ["index.html", "portfolio.html", "privacy.html", "thanks.html", "404.html",
             "retention-playbook.html", "threshold/index.html"]
    pages += ["blog/" + n for n in sorted(os.listdir(os.path.join(HERE, "blog"))) if n.endswith(".html")]
    base = SITE["base_url"]
    missing = []
    for page in pages:
        path = os.path.join(HERE, page)
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        for m in IMG_REFS.finditer(text):
            for ref in (m.group(1) or m.group(2) or "").split(","):
                url = ref.strip().split(" ")[0]
                if not url or url.startswith("data:"):
                    continue
                if url.startswith(base):
                    url = url[len(base):]
                elif url.startswith(("http://", "https://", "//")):
                    continue
                local = (url.lstrip("/") if url.startswith("/")
                         else os.path.normpath(os.path.join(os.path.dirname(page), url)))
                if not os.path.isfile(os.path.join(HERE, local.split("?")[0].split("#")[0])):
                    missing.append(f"{page}: {ref.strip()}")
    return missing


# =============================================================================
# TEMPLATE — HTML, CSS, and JS
# =============================================================================

TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{{ site.name }} | {{ site.head_title }}</title>
  <meta name="description" content="{{ site.meta_description }}" />
  <link rel="canonical" href="{{ site.base_url }}/" />
  <meta property="og:title" content="{{ site.name }} — {{ site.title }}" />
  <meta property="og:description" content="{{ site.meta_description }}" />
  <meta property="og:type" content="profile" />
  <meta property="og:site_name" content="{{ site.name }}" />
  <meta property="og:url" content="{{ site.base_url }}/" />
  <meta property="og:image" content="{{ site.base_url }}/static/home-card.png" />
  <meta property="og:image:width" content="1200" />
  <meta property="og:image:height" content="630" />
  <meta property="og:image:alt" content="{{ site.name }}, {{ site.title }}" />
  <meta name="twitter:card" content="summary_large_image" />
  <script type="application/ld+json">
{{ json_ld | safe }}
  </script>
""" + HEAD_COMMON + r"""
  <style>
""" + BASE_CSS + r"""{{ nav_css | safe }}
    /* HERO */
    #hero {
      min-height: 60vh;
      background: linear-gradient(135deg, var(--navy) 0%, #16293d 60%, var(--blue) 100%);
      display: flex; align-items: center; justify-content: center;
      text-align: center; padding: 6.5rem 2rem 3.5rem;
      position: relative; overflow: hidden;
    }
    #hero::before {
      content: '';
      position: absolute; inset: 0;
      background: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='60' height='60'%3E%3Ccircle cx='30' cy='30' r='1' fill='rgba(255,255,255,.06)'/%3E%3C/svg%3E") repeat;
      pointer-events: none;
    }
    .hero-content { position: relative; z-index: 1; max-width: 720px; }
    h1 {
      font-family: 'Playfair Display', serif;
      font-size: clamp(2.4rem, 6vw, 4rem); font-weight: 700;
      color: var(--white); line-height: 1.15; margin-bottom: 1rem;
    }
    .hero-subtitle { font-size: 1.15rem; color: rgba(255,255,255,.78); margin-bottom: .5rem; }
    .hero-institution { font-size: .95rem; color: rgba(255,255,255,.6); margin-bottom: 1.5rem; }
    .hero-market {
      display: inline-block; margin: -.75rem 0 1.75rem;
      font-size: .78rem; font-weight: 700; letter-spacing: .1em; text-transform: uppercase;
      color: var(--accent-lit); border: 1px solid rgba(226,200,75,.45);
      padding: .4rem 1rem; border-radius: 999px;
    }
    .hero-statement {
      font-size: 1.12rem; line-height: 1.6; color: rgba(255,255,255,.88);
      max-width: 620px; margin: 0 auto 2.25rem;
    }
    .hero-ctas { display: flex; gap: 1rem; justify-content: center; flex-wrap: wrap; }
    .btn {
      display: inline-flex; align-items: center; gap: .5rem;
      padding: .75rem 1.75rem; border-radius: 8px;
      font-size: .9rem; font-weight: 600;
      text-decoration: none; transition: all .22s; cursor: pointer; border: none;
    }
    .btn-primary { background: var(--white); color: var(--navy); }
    .btn-primary:hover { background: var(--light); transform: translateY(-1px); box-shadow: 0 6px 20px rgba(0,0,0,.18); }
    .btn-outline { background: transparent; color: var(--white); border: 1.5px solid rgba(255,255,255,.45); }
    .btn-outline:hover { background: rgba(255,255,255,.1); border-color: rgba(255,255,255,.75); transform: translateY(-1px); }
    .drop-dot {
      display: inline-block;
      animation: dropDot .7s cubic-bezier(.34,1.1,.4,1) 1.3s both;
    }
    @keyframes dropDot {
      0%   { transform: translateY(-2.2em); opacity: 0; }
      55%  { transform: translateY(.12em); opacity: 1; }
      72%  { transform: translateY(-.06em); }
      86%  { transform: translateY(.03em); }
      100% { transform: translateY(0); }
    }
    @media (prefers-reduced-motion: reduce) {
      .drop-dot { animation: none; }
      html { scroll-behavior: auto; }
    }

    /* SECTIONS */
    section { padding: 5rem 2rem; }
    .container { max-width: 1100px; margin: 0 auto; }
    .section-label {
      font-size: .72rem; font-weight: 700; letter-spacing: .12em;
      text-transform: uppercase; color: var(--accent-text); margin-bottom: .6rem;
    }
    .section-title {
      font-family: 'Playfair Display', serif;
      font-size: clamp(1.7rem, 3vw, 2.4rem); font-weight: 700;
      color: var(--navy); line-height: 1.2; margin-bottom: 1rem;
    }
    .section-desc { font-size: 1rem; color: var(--muted); max-width: 560px; margin-bottom: 3rem; }
    .divider { width: 48px; height: 3px; background: var(--accent); border-radius: 2px; margin: 1rem 0 3rem; }

    /* ABOUT */
    #about { background: var(--sand); }
    .about-grid { display: grid; grid-template-columns: 1fr 1.6fr; gap: 4rem; align-items: start; }
    .about-card {
      background: var(--white); border-radius: var(--radius);
      padding: 2rem; box-shadow: var(--shadow); border: 1px solid var(--border);
    }
    .about-photo {
      width: 110px; height: 110px;
      border-radius: 50%;
      object-fit: cover; object-position: center top;
      border: 3px solid var(--light);
      box-shadow: 0 4px 16px rgba(13,27,42,.14);
      margin-bottom: 1.25rem;
      display: block;
    }
    .about-name { font-family: 'Playfair Display', serif; font-size: 1.25rem; font-weight: 700; color: var(--navy); margin-bottom: .25rem; }
    .about-role { font-size: .85rem; color: var(--accent-text); font-weight: 600; margin-bottom: .2rem; }
    .about-school { font-size: .82rem; color: var(--muted); }
    .about-second-role { font-size: .78rem; color: var(--muted); font-style: italic; margin: .3rem 0 .75rem; padding-top: .3rem; border-top: 1px solid var(--border); }
    /* School logos: official files, resized only. No filter, opacity or recolouring; the card behind them is white. */
    .school-logos {
      display: flex; flex-wrap: wrap; align-items: center; justify-content: center;
      gap: 1.25rem; margin: 1rem 0 .25rem;
    }
    .school-logo-link { display: block; max-width: 46%; }
    .school-logo { display: block; width: auto; height: auto; max-width: 100%; max-height: 56px; }
    .about-stat-row {
      display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 1rem .9rem;
      margin: 1rem 0 1.5rem; padding-top: 1rem; border-top: 1px solid var(--border);
    }
    .about-stat strong { display: block; font-size: 1.35rem; font-weight: 700; color: var(--navy); line-height: 1.2; }
    .about-stat span { display: block; font-size: .75rem; color: var(--muted); line-height: 1.4; }
    .about-links { display: flex; flex-direction: column; gap: .6rem; }
    .about-link {
      display: flex; align-items: center; gap: .6rem;
      font-size: .83rem; color: var(--muted); text-decoration: none; transition: color .2s;
    }
    .about-link:hover { color: var(--accent-text); }
    .about-link svg { width: 14px; flex-shrink: 0; }
    .about-bio p { color: var(--muted); font-size: 1rem; line-height: 1.75; margin-bottom: 1rem; }
    .about-bio p:last-child { margin-bottom: 0; }
    .edu-list { list-style: none; display: flex; flex-direction: column; gap: .75rem; }
    .edu-list li { border-left: 3px solid var(--accent); padding-left: 1rem; }
    .edu-degree { font-weight: 600; color: var(--navy); font-size: .95rem; }
    .edu-meta { font-size: .85rem; color: var(--muted); }
    .tags { display: flex; flex-wrap: wrap; gap: .5rem; margin-top: 1.5rem; }
    .tag {
      background: var(--light); color: var(--blue); font-size: .78rem; font-weight: 600;
      padding: .3rem .85rem; border-radius: 999px; border: 1px solid rgba(184,151,10,.3);
    }

    /* RESEARCH */
    #research { background: var(--sand); }
    .streams { display: flex; flex-direction: column; gap: 1.5rem; }
    .stream {
      background: var(--white); border: 1px solid var(--border);
      border-radius: var(--radius); padding: 1.75rem 2rem;
    }
    .stream-title {
      font-family: 'Playfair Display', serif; font-size: 1.25rem; font-weight: 700;
      color: var(--navy); margin-bottom: 1rem; padding-bottom: .75rem;
      border-bottom: 2px solid var(--light);
    }
    .stream-related {
      margin-top: 1.25rem; padding-top: 1rem; border-top: 1px dashed var(--border);
      font-size: .88rem; color: var(--muted);
    }
    .stream-related a { color: var(--accent-text); font-weight: 600; text-decoration: none; white-space: nowrap; }
    .stream-related a:hover { text-decoration: underline; }
    .paper-abstract a { color: var(--accent-text); font-weight: 600; text-decoration: none; }
    .paper-abstract a:hover { text-decoration: underline; }
    .paper-list { list-style: none; display: flex; flex-direction: column; gap: 1.35rem; }
    .paper-title { font-size: .98rem; font-weight: 600; color: var(--navy); line-height: 1.45; }
    .paper-title a { color: inherit; text-decoration: none; border-bottom: 1px solid var(--accent); }
    .paper-meta { font-size: .82rem; color: var(--muted); margin-top: .2rem; }
    .paper-abstract { font-size: .88rem; color: var(--muted); line-height: 1.65; margin-top: .4rem; max-width: 760px; }
    .paper-tags { display: flex; flex-wrap: wrap; gap: .4rem; margin-top: .5rem; }
    .jmp-tag {
      display: inline-block; font-size: .7rem; font-weight: 700;
      letter-spacing: .06em; text-transform: uppercase;
      background: var(--accent); color: var(--navy);
      padding: .18rem .55rem; border-radius: 4px;
    }

    /* DISSERTATION */
    #dissertation { background: var(--white); }
    .diss-meta { display: flex; flex-wrap: wrap; gap: .4rem 1.5rem; font-size: .92rem; color: var(--muted); }
    .essay-asof { font-size: .85rem; color: var(--muted); font-style: italic; margin: -1.5rem 0 1.25rem; }
    .essay-list { display: flex; flex-direction: column; gap: 1.25rem; }
    .essay {
      background: var(--sand); border: 1px solid var(--border);
      border-radius: var(--radius); padding: 1.6rem 1.9rem;
    }
    .essay-featured { border-left: 4px solid var(--accent); }
    .essay-head { display: flex; align-items: center; gap: .75rem; flex-wrap: wrap; margin-bottom: .5rem; }
    .essay-num { font-size: .72rem; font-weight: 700; letter-spacing: .12em; text-transform: uppercase; color: var(--accent-text); }
    .essay-title { font-family: 'Playfair Display', serif; font-size: 1.3rem; line-height: 1.35; color: var(--navy); }
    .essay-title a { color: inherit; text-decoration: none; border-bottom: 1px solid var(--accent); }
    .essay-abstract { font-size: .92rem; color: var(--muted); margin-top: .6rem; max-width: 780px; }
    .research-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 1.5rem; }

    /* PAPER LABELS */
    .pub-journal { font-size: .82rem; color: var(--accent-text); font-style: italic; margin-top: .15rem; }
    .pub-type {
      display: inline-block; font-size: .7rem; font-weight: 700;
      letter-spacing: .06em; text-transform: uppercase; color: var(--muted);
      border: 1px solid var(--border); padding: .15rem .5rem; border-radius: 4px;
    }

    /* REFERENCES */
    #references { background: var(--white); }
    .ref-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 1rem; }
    .ref-card { background: var(--sand); border: 1px solid var(--border); border-radius: var(--radius); padding: 1.25rem 1.5rem; }
    .ref-card a { color: var(--accent-text); text-decoration: none; }

    /* TALKS & AWARDS */
    #talks { background: var(--sand); }
    #awards { background: var(--white); }

    /* SERVICE & AFFILIATIONS */
    #service { background: var(--sand); }
    .service-grid { display: grid; grid-template-columns: 1.4fr 1fr; gap: 1.5rem; align-items: start; }
    @media (max-width: 768px) { .service-grid { grid-template-columns: 1fr; } }
    .service-card {
      background: var(--sand); border: 1px solid var(--border);
      border-radius: var(--radius); padding: 1.5rem 1.75rem;
    }
    .service-card h3 { font-size: 1rem; font-weight: 700; color: var(--navy); margin-bottom: 1rem; }
    .service-item { margin-bottom: 1.1rem; }
    .service-item:last-child { margin-bottom: 0; }
    .service-role { font-size: .92rem; font-weight: 600; color: var(--navy); }
    .service-role em { color: var(--accent-text); }
    .service-years {
      font-size: .72rem; font-weight: 700; letter-spacing: .05em;
      color: var(--accent-text); text-transform: uppercase; margin: .15rem 0 .3rem;
    }
    .service-item p { font-size: .82rem; color: var(--muted); line-height: 1.6; }

    /* TEACHING */
    #teaching { background: var(--white); }
    .teaching-header {
      display: grid; grid-template-columns: 1fr 1fr; gap: 3rem; align-items: center; margin-bottom: 1rem;
    }
    .teaching-photo {
      width: 100%; height: 240px; object-fit: cover; border-radius: var(--radius);
      box-shadow: var(--shadow-lg); display: block;
    }
    @media (max-width: 768px) { .teaching-header { grid-template-columns: 1fr; } }
    .sub-title {
      font-size: .78rem; font-weight: 700; letter-spacing: .12em; text-transform: uppercase;
      color: var(--navy); margin: 2.5rem 0 1rem;
    }
    .institution-timeline { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 1.25rem; }
    .institution-block {
      background: var(--sand); border: 1px solid var(--border); border-radius: var(--radius);
      padding: 1.5rem 1.75rem;
    }
    .institution-name { font-family: 'Playfair Display', serif; font-size: 1.15rem; font-weight: 700; color: var(--navy); }
    .institution-role { font-size: .85rem; color: var(--muted); margin-top: .1rem; }
    .institution-years { font-size: .78rem; color: var(--accent-text); font-weight: 700; letter-spacing: .04em; margin: .2rem 0 .9rem; text-transform: uppercase; }
    .institution-courses { display: flex; flex-direction: column; gap: .5rem; }
    .institution-courses span {
      font-size: .92rem; background: var(--white); border: 1px solid var(--border);
      padding: .5rem .9rem; border-radius: 8px; color: var(--text);
    }
    .ready-list {
      list-style: none; display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
      gap: 1rem;
    }
    .ready-list li {
      border: 1px solid var(--border); border-left: 3px solid var(--accent);
      border-radius: 8px; padding: 1rem 1.25rem; background: var(--white);
    }
    .ready-course { font-weight: 600; color: var(--navy); font-size: .95rem; }
    .ready-basis { font-size: .85rem; color: var(--muted); margin-top: .2rem; }
    .list-intro { font-size: .95rem; color: var(--muted); margin: -.35rem 0 1rem; }
    .teaching-statement { margin-top: 2rem; }

    .btn-accent { background: var(--accent); color: var(--navy); }
    .btn-accent:hover { background: var(--accent-lit); transform: translateY(-1px); box-shadow: 0 4px 16px rgba(184,151,10,.35); }

    /* CV STRIP */
    #cv {
      background: linear-gradient(135deg, var(--navy) 0%, var(--blue) 100%);
      padding: 4rem 2rem; text-align: center;
    }
    #cv h2 {
      font-family: 'Playfair Display', serif;
      font-size: clamp(1.6rem, 3vw, 2.2rem); color: var(--white); margin-bottom: .75rem;
    }
    #cv p { color: rgba(255,255,255,.7); font-size: 1rem; margin-bottom: 2rem; }
    .cv-buttons { display: flex; gap: 1rem; justify-content: center; flex-wrap: wrap; }

    /* CONTACT */
    #contact { background: var(--sand); }
    .contact-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 3rem; }
    .contact-info h3 { font-size: 1.1rem; font-weight: 700; color: var(--navy); margin-bottom: 1.5rem; }
    .contact-item { display: flex; align-items: flex-start; gap: 1rem; margin-bottom: 1.25rem; }
    .contact-icon {
      width: 40px; height: 40px; flex-shrink: 0;
      background: var(--white); border: 1px solid var(--border);
      border-radius: 10px; display: flex; align-items: center; justify-content: center;
    }
    .contact-icon svg { width: 18px; color: var(--accent-text); }
    .contact-label { font-size: .75rem; font-weight: 700; text-transform: uppercase; letter-spacing: .08em; color: var(--muted); margin-bottom: .2rem; }
    .contact-value { font-size: .95rem; color: var(--navy); font-weight: 500; }
    .contact-value, .contact-value a, .about-link { overflow-wrap: anywhere; }
    .contact-value a { color: var(--accent-text); text-decoration: none; }
    .contact-form {
      background: var(--white); border: 1px solid var(--border);
      border-radius: var(--radius); padding: 2rem; box-shadow: var(--shadow);
    }
    .contact-form h3 { font-size: 1.1rem; font-weight: 700; color: var(--navy); margin-bottom: 1.25rem; }
    .flash {
      background: #e8f8f0; border: 1px solid #27ae60; color: #1e8449;
      border-radius: 8px; padding: .7rem 1rem; font-size: .85rem; margin-bottom: 1rem;
    }
    .form-group { margin-bottom: 1rem; }
    .form-group label { display: block; font-size: .82rem; font-weight: 600; color: var(--text); margin-bottom: .4rem; }
    .form-group input, .form-group textarea, .form-group select {
      width: 100%; padding: .65rem .9rem;
      border: 1.5px solid #7d848b; border-radius: 8px;      /* 3.8:1 on white (WCAG 1.4.11) */
      font-family: 'Inter', sans-serif; font-size: .9rem; color: var(--text);
      background: var(--white); transition: border-color .2s;
    }
    .form-group input:focus, .form-group textarea:focus, .form-group select:focus { border-color: var(--navy); }
    .form-group input:focus-visible, .form-group textarea:focus-visible, .form-group select:focus-visible {
      outline: 2px solid var(--navy); outline-offset: 2px;
    }
    .req { color: var(--accent-text); font-weight: 700; }
    .form-required { margin: -.25rem 0 1rem; }
    .form-group textarea { resize: vertical; min-height: 110px; }
    .form-row { display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; }
    .btn-submit {
      width: 100%; background: var(--navy); color: var(--white);
      padding: .8rem; border-radius: 8px; font-size: .92rem; font-weight: 600;
      border: none; cursor: pointer; transition: all .22s; font-family: 'Inter', sans-serif;
    }
    .btn-submit:hover { background: var(--blue); transform: translateY(-1px); box-shadow: 0 4px 16px rgba(13,27,42,.35); }

    .form-note { margin-top: .85rem; font-size: .78rem; color: var(--muted); line-height: 1.55; }
    .form-note a { color: var(--accent-text); }

    /* RESPONSIVE */
    @media (max-width: 768px) {
      .about-grid { grid-template-columns: minmax(0, 1fr); gap: 2rem; }
      .contact-grid { grid-template-columns: minmax(0, 1fr); }
      .form-row { grid-template-columns: 1fr; }
      .stream, .essay { padding: 1.35rem 1.25rem; }
    }
    @media (max-width: 480px) {
      section { padding: 4rem 1.25rem; }
      #cv { padding: 3.5rem 1.25rem; }
      .institution-timeline, .ready-list { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>

{{ nav_html | safe }}

<main id="main">
<section id="hero">
  <div class="hero-content">
    <h1>{{ site.hero_name_before_dot }}<span class="drop-dot">.</span>{{ site.hero_name_after_dot }}</h1>
    {% if site.hero_line or site.defense_line %}
    <p class="hero-institution">{{ site.hero_line }}{% if site.hero_line and site.defense_line %}<br/>{% endif %}{{ site.defense_line }}</p>
    {% endif %}
    {% if site.research_statement %}<p class="hero-statement">{{ site.research_statement }}</p>{% endif %}
    {% if job_market %}<p class="hero-market">{{ job_market }}</p>{% endif %}
    <div class="hero-ctas">
      <a href="{{ site.cv_url }}" class="btn btn-primary">
        <svg width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v12m0 0l-4-4m4 4l4-4M4 17v2a2 2 0 002 2h12a2 2 0 002-2v-2"/></svg>
        CV (PDF)
      </a>
      <a href="#research" class="btn btn-outline">Research</a>
      <a href="portfolio" class="btn btn-outline">Data portfolio</a>
    </div>
  </div>
</section>

<section id="about">
  <div class="container">
    <div class="about-grid">
      <div>
        <div class="about-card">
          {% if portrait_sized %}<picture>
            <source type="image/webp" srcset="static/img/headshot-330.webp 1x, static/img/headshot-660.webp 2x" />
            <img src="static/img/headshot-330.jpg" srcset="static/img/headshot-660.jpg 2x" width="330" height="330" alt="{{ about.portrait_alt }}" class="about-photo" decoding="async" />
          </picture>{% else %}<img src="{{ portrait_url }}" alt="{{ about.portrait_alt }}" class="about-photo" />{% endif %}
          <div class="about-name">{{ site.name }}</div>
          {% if about_card.role %}<div class="about-role">{{ about_card.role }}</div>{% endif %}
          {% if about_card.school %}<div class="about-school">{{ about_card.school }}</div>{% endif %}
          {% if about_card.secondary_role %}<div class="about-second-role">{{ about_card.secondary_role }}</div>{% endif %}
          {% if about_card.school_logos %}
          <div class="school-logos">
            {% for l in about_card.school_logos %}<a href="{{ l.href }}" class="school-logo-link"><img src="{{ l.src }}" srcset="{{ l.src2x }} 2x" width="{{ l.width }}" height="{{ l.height }}" alt="{{ l.alt }}" class="school-logo" loading="lazy" decoding="async" /></a>{% endfor %}
          </div>
          {% endif %}
          {% if stats %}
          <div class="about-stat-row">
            {% for s in stats %}
            <div class="about-stat"><strong>{{ s.value }}</strong><span>{{ s.label }}</span></div>
            {% endfor %}
          </div>
          {% endif %}
          <div class="about-links">
            <a href="{{ site.links.scholar }}" target="_blank" rel="me noopener" class="about-link">
              <svg fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 14l9-5-9-5-9 5 9 5z"/><path d="M12 14l6.16-3.422a12.083 12.083 0 01.665 6.479A11.952 11.952 0 0012 20.055a11.952 11.952 0 00-6.824-2.998 12.078 12.078 0 01.665-6.479L12 14z"/></svg>
              Google Scholar Profile
            </a>
            {% if orcid_url %}
            <a href="{{ orcid_url }}" target="_blank" rel="me noopener" class="about-link">
              <svg fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="M8 10v7M8 7v.01M12 10v7h2.5a3.5 3.5 0 000-7H12z"/></svg>
              {{ orcid_label }}
            </a>
            {% endif %}
            <a href="{{ site.links.linkedin }}" target="_blank" rel="me noopener" class="about-link">
              <svg fill="currentColor" viewBox="0 0 24 24" aria-hidden="true"><path d="M20.447 20.452h-3.554v-5.569c0-1.328-.027-3.037-1.852-3.037-1.853 0-2.136 1.445-2.136 2.939v5.667H9.351V9h3.414v1.561h.046c.477-.9 1.637-1.85 3.37-1.85 3.601 0 4.267 2.37 4.267 5.455v6.286zM5.337 7.433a2.062 2.062 0 11.001-4.124 2.062 2.062 0 01-.001 4.124zM7.114 20.452H3.558V9h3.556v11.452z"/></svg>
              {{ site.links.linkedin_label }}
            </a>
            <a href="mailto:{{ primary_email }}" class="about-link">
              <svg fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 4h16c1.1 0 2 .9 2 2v12c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2z"/><polyline points="22,6 12,13 2,6"/></svg>
              {{ primary_email }}
            </a>
          </div>
        </div>
      </div>

      <div class="about-bio">
        <div class="section-label">About</div>
        <h2 class="section-title">{{ about.heading }}</h2>
        <div class="divider"></div>
        {% for p in about.paragraphs %}<p>{{ p }}</p>{% endfor %}
        {% if about.keywords %}
        <div class="tags">
          {% for k in about.keywords %}<span class="tag">{{ k }}</span>{% endfor %}
        </div>
        {% endif %}
        {% if education %}
        <h3 class="sub-title" id="education">Education</h3>
        <ul class="edu-list">
          {% for e in education %}
          <li>
            <div class="edu-degree">{{ e.degree }}</div>
            <div class="edu-meta">{{ [e.school, e.year] | select | join(' · ') }}</div>
          </li>
          {% endfor %}
        </ul>
        {% endif %}
      </div>
    </div>
  </div>
</section>

{% if essays or dissertation_title %}
<section id="dissertation">
  <div class="container">
    <div class="section-label">Doctoral research</div>
    <h2 class="section-title">{{ dissertation_title or "Dissertation" }}</h2>
    {% if dissertation_chair or site.defense_line %}
    <p class="diss-meta">
      {% if dissertation_chair %}<span>Chair: {{ dissertation_chair }}</span>{% endif %}
      {% if site.defense_line %}<span>{{ site.defense_line }}</span>{% endif %}
    </p>
    {% endif %}
    <div class="divider"></div>
    <p class="essay-asof">Abstracts as of December 2026; results may change before the January 2027 defense.</p>
    <div class="essay-list">
      {% for e in essays %}
      <article class="essay{% if e.featured %} essay-featured{% endif %}" id="essay-{{ e.number }}">
        <div class="essay-head">
          <span class="essay-num">Essay {{ e.number }}</span>
          {% if e.featured %}<span class="jmp-tag">Job market paper</span>{% endif %}
        </div>
        <h3 class="essay-title">{% if e.url %}<a href="{{ e.url }}">{{ e.title }}</a>{% else %}{{ e.title }}{% endif %}</h3>
        {% if e.abstract %}<p class="essay-abstract">{{ e.abstract }}</p>{% endif %}
      </article>
      {% endfor %}
    </div>
  </div>
</section>
{% endif %}

{% if streams %}
<section id="research">
  <div class="container">
    <div class="section-label">Scholarship</div>
    <h2 class="section-title">Research</h2>
    {% if research.intro %}<p class="section-desc">{{ research.intro }}</p>{% endif %}
    {% if research_statement_pdf %}<p style="margin:-1.5rem 0 1.5rem"><a href="{{ research_statement_pdf }}" class="btn btn-accent">Research statement (PDF)</a></p>{% endif %}
    <div class="divider"></div>
    <div class="streams">
      {% for s in streams %}
      <div class="stream">
        <h3 class="stream-title">{{ s.title }}</h3>
        <ul class="paper-list">
          {% for p in s.papers %}
          <li class="paper">
            <div class="paper-title">{% if p.url %}<a href="{{ p.url }}" target="_blank" rel="noopener">{{ p.title }}</a>{% else %}{{ p.title }}{% endif %}</div>
            <div class="paper-meta">{{ p.authors_line }}{% if p.authors_line and p.year %} · {% endif %}{{ p.year }}</div>
            {% if p.venue %}<div class="pub-journal">{{ p.venue }}</div>{% endif %}
            {% if p.essay_number %}<p class="paper-abstract"><a href="#essay-{{ p.essay_number }}">Essay {{ p.essay_number }} of the dissertation: abstract above &uarr;</a></p>
            {% elif p.abstract %}<p class="paper-abstract">{{ p.abstract }}</p>{% endif %}
            <div class="paper-tags">
              {% if p.featured %}<span class="jmp-tag">Job market paper</span>{% endif %}
              {% if p.kind_label %}<span class="pub-type">{{ p.kind_label }}</span>{% endif %}
              {% if p.status_label %}<span class="pub-type">{{ p.status_label }}</span>{% endif %}
            </div>
          </li>
          {% endfor %}
        </ul>
        {% for r in s.related or [] %}
        <p class="stream-related">{{ r.text }} <a href="{{ r.href }}">{{ r.label }} &rarr;</a></p>
        {% endfor %}
      </div>
      {% endfor %}
    </div>
  </div>
</section>
{% endif %}

{% if teaching.institutions or teaching.lists | selectattr('entries') | list %}
<section id="teaching">
  <div class="container">
    <div class="teaching-header">
      <div>
        <div class="section-label">Classroom</div>
        <h2 class="section-title">Teaching</h2>
        <p class="section-desc" style="margin-bottom:0">{{ teaching.intro }}</p>
        <div class="divider" style="margin-bottom:0"></div>
      </div>
      {% if teaching.photo %}
      <div>
        <img src="{{ teaching.photo }}" alt="{{ teaching.photo_alt }}" class="teaching-photo" loading="lazy" />
      </div>
      {% endif %}
    </div>
    {% if teaching.institutions %}
    <h3 class="sub-title">Courses taught</h3>
    <div class="institution-timeline">
      {% for inst in teaching.institutions %}
      <div class="institution-block">
        <div class="institution-name">{{ inst.institution }}</div>
        {% if inst.role %}<div class="institution-role">{{ inst.role }}</div>{% endif %}
        {% if inst.years %}<div class="institution-years">{{ inst.years }}</div>{% endif %}
        <div class="institution-courses">
          {% for c in inst.courses %}<span>{{ c }}</span>{% endfor %}
        </div>
      </div>
      {% endfor %}
    </div>
    {% endif %}
    {% for lst in teaching.lists if lst.entries %}
    <div class="course-list" id="teaching-{{ lst.id }}">
      <h3 class="sub-title">{{ lst.title }}</h3>
      {% if lst.intro %}<p class="list-intro">{{ lst.intro }}</p>{% endif %}
      <ul class="ready-list">
        {% for t in lst.entries %}
        <li>
          <div class="ready-course">{{ t.course }}</div>
          {% if t.basis %}<div class="ready-basis">{{ t.basis }}</div>{% endif %}
        </li>
        {% endfor %}
      </ul>
    </div>
    {% endfor %}
    {% if teaching_statement %}
    <p class="teaching-statement"><a href="{{ teaching_statement }}" class="btn btn-accent">Teaching statement (PDF)</a></p>
    {% endif %}
  </div>
</section>
{% endif %}



{% if service.review or service.affiliations %}
<section id="service">
  <div class="container">
    <div class="section-label">Scholarship</div>
    <h2 class="section-title">Service &amp; Affiliations</h2>
    <div class="divider"></div>
    <div class="service-grid">
      {% if service.review %}
      <div class="service-card">
        <h3>Editorial &amp; Review Service</h3>
        {% for r in service.review %}
        <div class="service-item">
          <div class="service-role">{{ r.role }} · <em>{{ r.journal }}</em></div>
        </div>
        {% endfor %}
      </div>
      {% endif %}
      {% if service.affiliations %}
      <div class="service-card">
        <h3>Professional Affiliations</h3>
        {% for a in service.affiliations %}
        <div class="service-item">
          <div class="service-role">{{ a.name }}</div>
        </div>
        {% endfor %}
      </div>
      {% endif %}
    </div>
  </div>
</section>
{% endif %}

{% if talks %}
<section id="talks">
  <div class="container">
    <div class="section-label">Scholarship</div>
    <h2 class="section-title">Talks</h2>
    <div class="divider"></div>
    <ul class="paper-list">
      {% for t in talks %}
      <li class="paper">
        <div class="paper-title">{% if t.url %}<a href="{{ t.url }}" target="_blank" rel="noopener">{{ t.title }}</a>{% else %}{{ t.title }}{% endif %}</div>
        <div class="paper-meta">{{ [t.event, t.location, t.date] | select | join(' · ') }}</div>
      </li>
      {% endfor %}
    </ul>
  </div>
</section>
{% endif %}

{% if awards %}
<section id="awards">
  <div class="container">
    <div class="section-label">Recognition</div>
    <h2 class="section-title">Awards</h2>
    <div class="divider"></div>
    <ul class="paper-list">
      {% for a in awards %}
      <li class="paper">
        <div class="paper-title">{{ a.title }}</div>
        <div class="paper-meta">{{ [a.organization, a.year | string if a.year else ''] | select | join(' · ') }}</div>
      </li>
      {% endfor %}
    </ul>
  </div>
</section>
{% endif %}

{% if references %}
<section id="references">
  <div class="container">
    <div class="section-label">Job market</div>
    <h2 class="section-title">References</h2>
    <div class="divider"></div>
    <div class="ref-grid">
      {% for r in references %}
      <div class="ref-card">
        <div class="edu-degree">{{ r.name }}</div>
        {% if r.role %}<div class="essay-num">{{ r.role }}</div>{% endif %}
        <div class="edu-meta">{{ [r.title, r.institution] | select | join(', ') }}</div>
        {% if r.email %}<div class="edu-meta"><a href="mailto:{{ r.email }}">{{ r.email }}</a></div>{% endif %}
      </div>
      {% endfor %}
    </div>
  </div>
</section>
{% endif %}

<section id="cv">
  <h2>Download Full Curriculum Vitae</h2>
  <p>Academic history, complete publication list, applied work, and service record.</p>
  <div class="cv-buttons">
    <a href="{{ site.cv_url }}" class="btn btn-primary">
      <svg width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v12m0 0l-4-4m4 4l4-4M4 17v2a2 2 0 002 2h12a2 2 0 002-2v-2"/></svg>
      Download CV (PDF)
    </a>
  </div>
</section>

<section id="contact">
  <div class="container">
    <div class="section-label">Connect</div>
    <h2 class="section-title">Get in Touch</h2>
    <p class="section-desc">{{ contact.intro }}</p>
    <div class="divider"></div>
    <div class="contact-grid">
      <div class="contact-info">
        <h3>Contact Information</h3>
        {% for label, addr in contact_rows %}
        <div class="contact-item">
          <div class="contact-icon">
            <svg fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 4h16c1.1 0 2 .9 2 2v12c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2z"/><polyline points="22,6 12,13 2,6"/></svg>
          </div>
          <div>
            <div class="contact-label">{{ label }}</div>
            <div class="contact-value">{{ addr }}</div>
          </div>
        </div>
        {% endfor %}
        <div class="contact-item">
          <div class="contact-icon">
            <svg fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path d="M17.657 16.657L13.414 20.9a1.998 1.998 0 01-2.827 0l-4.244-4.243a8 8 0 1111.314 0z"/><path d="M15 11a3 3 0 11-6 0 3 3 0 016 0z"/></svg>
          </div>
          <div>
            <div class="contact-label">Location</div>
            <div class="contact-value">{{ site.location_lines | join('<br/>') | safe }}</div>
          </div>
        </div>
      </div>

      <div class="contact-form">
        <h3>Send a Message</h3>
        <p class="form-note form-required">Fields marked <span class="req" aria-hidden="true">*</span> are required.</p>
        {% with messages = get_flashed_messages() %}
          {% for m in messages %}<div class="flash">{{ m }}</div>{% endfor %}
        {% endwith %}
        <form method="post" action="{{ form_action }}">
          {% if site.contact_endpoint %}
          <input type="hidden" name="_subject" value="Message from timothydspivey.com" />
          <input type="hidden" name="_captcha" value="false" />
          <input type="hidden" name="_next" value="https://timothydspivey.com/thanks.html" />
          <input type="text" name="_honey" style="display:none" tabindex="-1" autocomplete="off" />
          {% endif %}
          <div class="form-row">
            <div class="form-group">
              <label for="f-first">First Name <span class="req" aria-hidden="true">*</span></label>
              <input id="f-first" type="text" name="first_name" placeholder="Jane" autocomplete="given-name" required />
            </div>
            <div class="form-group">
              <label for="f-last">Last Name <span class="req" aria-hidden="true">*</span></label>
              <input id="f-last" type="text" name="last_name" placeholder="Smith" autocomplete="family-name" required />
            </div>
          </div>
          <div class="form-group">
            <label for="f-email">Email <span class="req" aria-hidden="true">*</span></label>
            <input id="f-email" type="email" name="email" placeholder="jane@example.com" autocomplete="email" required />
          </div>
          <div class="form-group">
            <label for="f-topic">Subject</label>
            <select id="f-topic" name="topic">
              <option value="">Select a topic&hellip;</option>
              {% for t in contact.topics %}<option>{{ t }}</option>{% endfor %}
            </select>
          </div>
          <div class="form-group">
            <label for="f-message">Message <span class="req" aria-hidden="true">*</span></label>
            <textarea id="f-message" name="message" placeholder="Your message&hellip;" required></textarea>
          </div>
          <button class="btn-submit" type="submit">Send Message</button>
          <p class="form-note"><a href="privacy">How form messages are handled</a></p>
        </form>
      </div>
    </div>
  </div>
</section>
</main>

""" + FOOTER + r"""

<script>
  const sections = document.querySelectorAll('section[id]');
  const navLinks = document.querySelectorAll('.nav-links a');
  const observer = new IntersectionObserver(entries => {
    entries.forEach(e => {
      if (e.isIntersecting) {
        const active = document.querySelector('.nav-links a[href="#' + e.target.id + '"]');
        navLinks.forEach(a => a.classList.toggle('active', a === active));
      }
    });
  }, { threshold: 0.4 });
  sections.forEach(s => observer.observe(s));
</script>
</body>
</html>
"""


# --- Blog templates -----------------------------------------------------------
# Blog pages live at /blog/, so links back to the main page are root-absolute
# ("/#about") and links within the blog are relative — both work on the Flask
# dev server and on the static deploy.

_BLOG_HEAD = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{{ page_title }}</title>
  <meta name="description" content="{{ page_desc }}" />
  <meta property="og:title" content="{{ page_title }}" />
  <meta property="og:description" content="{{ page_desc }}" />
  <meta property="og:type" content="{{ og_type or 'article' }}" />
  <meta property="og:url" content="{{ canonical or page_url }}" />
  <meta property="og:site_name" content="{{ site.name }}" />
  <meta property="og:image" content="{{ site.base_url }}/{{ og_image or 'static/home-card.png' }}" />
  <meta property="og:image:width" content="1200" />
  <meta property="og:image:height" content="630" />
  <meta property="og:image:alt" content="{{ og_image_alt if og_image else site.name ~ ', ' ~ site.title }}" />
  <meta name="twitter:card" content="summary_large_image" />
{% if noindex %}  <meta name="robots" content="noindex" />
{% else %}  <link rel="canonical" href="{{ canonical or page_url }}" />
{% endif %}{% if post_json_ld %}  <script type="application/ld+json">
{{ post_json_ld | safe }}
  </script>
{% endif %}  <link rel="alternate" type="application/rss+xml" title="{{ blog.name }}" href="/blog/feed.xml" />
""" + HEAD_COMMON + r"""
  <style>
""" + BASE_CSS + r"""{{ nav_css | safe }}
    /* BLOG HEADER BAND */
    .blog-hero {
      background: linear-gradient(135deg, var(--navy) 0%, #16293d 60%, var(--blue) 100%);
      padding: 9.5rem 2rem 4.5rem;
      text-align: center;
      position: relative; overflow: hidden;
    }
    .blog-hero::before {
      content: '';
      position: absolute; inset: 0;
      background: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='60' height='60'%3E%3Ccircle cx='30' cy='30' r='1' fill='rgba(255,255,255,.06)'/%3E%3C/svg%3E") repeat;
      pointer-events: none;
    }
    .blog-hero-inner { position: relative; z-index: 1; max-width: 760px; margin: 0 auto; }
    .blog-kicker {
      font-size: .72rem; font-weight: 700; letter-spacing: .14em;
      text-transform: uppercase; color: var(--accent-lit); margin-bottom: .75rem;
    }
    .blog-hero h1 {
      font-family: 'Playfair Display', serif;
      font-size: clamp(2.2rem, 5.5vw, 3.6rem); font-weight: 700;
      color: var(--white); line-height: 1.12; margin-bottom: 1rem;
    }
    .blog-tagline { font-size: 1.02rem; color: rgba(255,255,255,.72); max-width: 620px; margin: 0 auto; }
    .blog-hero-meta {
      display: flex; gap: .9rem; justify-content: center; align-items: center; flex-wrap: wrap;
      font-size: .82rem; color: rgba(255,255,255,.6); margin-top: 1.25rem;
    }
    .blog-hero-meta a { color: var(--accent-lit); text-decoration: none; }
    .blog-hero-meta a:hover { text-decoration: underline; }
    .back-link {
      display: inline-flex; align-items: center; gap: .4rem;
      font-size: .82rem; font-weight: 600; letter-spacing: .04em;
      color: var(--accent-lit); text-decoration: none; margin-bottom: 1.25rem;
    }
    .back-link:hover { text-decoration: underline; }

    /* POST LIST */
    .wrap { max-width: 780px; margin: 0 auto; padding: 4rem 2rem 5rem; }
    .post-list { display: flex; flex-direction: column; gap: 1.5rem; }
    .post-card {
      background: var(--white); border: 1px solid var(--border);
      border-radius: var(--radius); padding: 1.9rem 2rem;
      transition: all .22s; position: relative; overflow: hidden;
    }
    .post-card::before {
      content: ''; position: absolute; top: 0; left: 0; right: 0; height: 3px;
      background: linear-gradient(90deg, var(--accent), var(--accent-lit));
      transform: scaleX(0); transform-origin: left; transition: transform .3s;
    }
    .post-card:hover { box-shadow: var(--shadow-lg); transform: translateY(-3px); }
    .post-card:hover::before { transform: scaleX(1); }
    .post-card-meta {
      display: flex; align-items: center; gap: .75rem; flex-wrap: wrap;
      font-size: .78rem; color: var(--muted); margin-bottom: .6rem;
    }
    .post-date {
      font-size: .75rem; font-weight: 700; letter-spacing: .05em;
      color: var(--accent-text); background: var(--light);
      padding: .25rem .7rem; border-radius: 6px;
    }
    .post-card h2 { font-family: 'Playfair Display', serif; font-size: 1.35rem; line-height: 1.25; margin-bottom: .55rem; }
    .post-card h2 a { color: var(--navy); text-decoration: none; }
    .post-card h2 a:hover { color: var(--accent-text); }
    .post-card p { font-size: .92rem; color: var(--muted); line-height: 1.7; }
    .post-card-foot { display: flex; align-items: center; justify-content: space-between; margin-top: 1.1rem; flex-wrap: wrap; gap: .75rem; }
    .tags { display: flex; flex-wrap: wrap; gap: .5rem; }
    .tag {
      background: var(--light); color: var(--blue); font-size: .74rem; font-weight: 600;
      padding: .25rem .8rem; border-radius: 999px; border: 1px solid rgba(184,151,10,.3);
    }
    .empty-note { text-align: center; color: var(--muted); font-size: .95rem; }

    /* ARTICLE */
    .post-header-meta {
      display: flex; gap: .9rem; justify-content: center; align-items: center; flex-wrap: wrap;
      font-size: .84rem; color: rgba(255,255,255,.65); margin-top: 1.1rem;
    }
    .post-header-meta .tag { background: rgba(255,255,255,.1); color: rgba(255,255,255,.85); border-color: rgba(255,255,255,.25); }
    article { max-width: 720px; margin: 0 auto; padding: 3.5rem 2rem 4rem; }
    .post-body { font-size: 1.03rem; line-height: 1.8; }
    .post-body p { margin-bottom: 1.3rem; }
    .post-body h2 {
      font-family: 'Playfair Display', serif;
      font-size: 1.55rem; color: var(--navy); line-height: 1.25;
      margin: 2.4rem 0 .8rem;
    }
    .post-body h3 { font-size: 1.12rem; font-weight: 700; color: var(--navy); margin: 1.9rem 0 .6rem; }
    .post-body a { color: var(--accent-text); text-decoration: none; border-bottom: 1px solid rgba(184,151,10,.45); }
    .post-body a:hover { border-bottom-color: var(--accent); }
    .post-body blockquote {
      border-left: 3px solid var(--accent);
      padding: .3rem 0 .3rem 1.3rem; margin: 1.6rem 0;
      color: var(--muted); font-style: italic;
    }
    .post-body ul, .post-body ol { margin: 0 0 1.3rem 1.5rem; }
    .post-body li { margin-bottom: .45rem; }
    .post-body code {
      background: var(--sand); border: 1px solid var(--border); border-radius: 4px;
      padding: .1rem .4rem; font-size: .87em;
    }
    .post-body pre {
      background: var(--navy); color: #dbe7f3;
      padding: 1.25rem 1.4rem; border-radius: 8px;
      overflow-x: auto; margin-bottom: 1.3rem; font-size: .88rem; line-height: 1.6;
    }
    .post-body pre code { background: none; border: none; color: inherit; padding: 0; font-size: inherit; }
    .post-body img { max-width: 100%; border-radius: 8px; display: block; margin: 1.6rem auto; }
    .post-body figcaption { text-align: center; font-size: .8rem; color: var(--muted); margin-top: -1rem; margin-bottom: 1.6rem; }
    .post-body hr { border: none; border-top: 1px solid var(--border); margin: 2.2rem 0; }
    .editor-note {
      background: var(--light); border: 1px solid rgba(184,151,10,.35);
      border-left: 4px solid var(--accent); border-radius: 8px;
      padding: 1rem 1.25rem; margin-bottom: 2rem;
      font-size: .92rem; line-height: 1.65; color: var(--blue);
    }
    .editor-note strong {
      display: block; font-size: .7rem; letter-spacing: .12em;
      text-transform: uppercase; color: var(--accent-text); margin-bottom: .3rem;
    }
    .post-end {
      margin-top: 3rem; padding-top: 1.75rem; border-top: 1px solid var(--border);
      display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 1rem;
    }
    .post-end a { font-size: .88rem; font-weight: 600; color: var(--accent-text); text-decoration: none; }
    .post-end a:hover { text-decoration: underline; }
    .employer-note { margin-top: 2.5rem; font-size: .88rem; color: var(--muted); font-style: italic; }

    @media (max-width: 768px) {
      .blog-hero { padding: 8rem 1.5rem 3.5rem; }
      .wrap, article { padding-left: 1.5rem; padding-right: 1.5rem; }
    }
    @media (prefers-reduced-motion: reduce) {
      html { scroll-behavior: auto; }
    }
{% if page_css %}{{ page_css | safe }}{% endif %}  </style>
</head>
<body>

{{ nav_html | safe }}
"""

_BLOG_FOOT = "\n" + FOOTER + r"""
</body>
</html>
"""

BLOG_TEMPLATE = _BLOG_HEAD + r"""
<main id="main">
<header class="blog-hero">
  <div class="blog-hero-inner">
    <div class="blog-kicker">{{ blog.label }}</div>
    <h1>{{ blog.name }}</h1>
    <p class="blog-tagline">{{ blog.tagline }}</p>
    <div class="blog-hero-meta">
      <span>by {{ site.name }}</span>
      <span>&middot;</span>
      <a href="feed.xml">RSS feed</a>
    </div>
  </div>
</header>

<div class="wrap">
  <div class="post-list">
  {% for post in posts %}
    <div class="post-card">
      <div class="post-card-meta">
        <span class="post-date">{{ post.display_date }}</span>
        <span>{{ post.minutes }} min read</span>
      </div>
      <h2><a href="{{ post.href }}">{{ post.title }}</a></h2>
      <p>{{ post.summary }}</p>
      <div class="post-card-foot">
        <div class="tags">
          {% for tag in post.tags %}<span class="tag">{{ tag }}</span>{% endfor %}
        </div>
      </div>
    </div>
  {% else %}
    <p class="empty-note">Nothing here yet — the first post is on its way.</p>
  {% endfor %}
  </div>
</div>
</main>
""" + _BLOG_FOOT

POST_TEMPLATE = _BLOG_HEAD + r"""
<main id="main">
<header class="blog-hero">
  <div class="blog-hero-inner">
    <a href="./" class="back-link">&larr; {{ blog.name }}</a>
    <h1>{{ post.title }}</h1>
    <div class="post-header-meta">
      <span>{{ post.display_date }}</span>
      <span>&middot;</span>
      <span>{{ post.minutes }} min read</span>
      {% if post.tags %}<span>&middot;</span>{% for tag in post.tags %}<span class="tag">{{ tag }}</span>{% endfor %}{% endif %}
    </div>
  </div>
</header>

<article>
  <div class="post-body">
{% if post.note %}<aside class="editor-note" role="note"><strong>Editor's note</strong>{{ post.note }}</aside>{% endif %}
{{ post.body | safe }}
{% if post.sources %}
<h2>Sources</h2>
<ul class="sources">
{% for s in post.sources %}  <li>{% if s.url %}<a href="{{ s.url }}">{{ s.name }}</a>{% else %}{{ s.name }}{% endif %}{% if s.publisher %} — {{ s.publisher }}{% endif %}{% if s.date %}, {{ s.date }}{% endif %}</li>
{% endfor %}</ul>
{% endif %}
{% if post.number %}
<hr />
<p class="source-line"><em>No. {{ '%03d' % post.number }} in the Threshold Effects series. First published on LinkedIn, {{ post.display_date }}{% if post.maintained_elsewhere %}; the maintained version is at <a href="{{ post.canonical }}">Threshold Data Sciences</a>{% endif %}.</em></p>
{% endif %}
  </div>
  <p class="employer-note">{{ site.employer_note }}</p>
  <div class="post-end">
    <a href="./">&larr; All posts</a>
    <a href="/#contact">Get in touch &rarr;</a>
  </div>
</article>
</main>
""" + _BLOG_FOOT


# --- Privacy page ---------------------------------------------------------------------------------------------------
# What the site collects and who handles it. Facts about this site only; update it when a service changes.
PRIVACY_UPDATED = "15 December 2026"
PRIVACY_UPDATED_ISO = "2026-12-15"

PRIVACY_TEMPLATE = _BLOG_HEAD + r"""
<main id="main">
<header class="blog-hero">
  <div class="blog-hero-inner">
    <div class="blog-kicker">{{ site.name }}</div>
    <h1>Privacy</h1>
    <p class="blog-tagline">What this site collects, who handles it, and how to opt out.</p>
  </div>
</header>

<article>
  <div class="post-body">
    <h2>Visit statistics (Google Analytics)</h2>
    {% if site.ga_measurement_id %}
    <p>Google Analytics runs only if you accept it. Until you choose "Accept analytics" in the banner, no analytics
    script loads and nothing is sent to Google. Your choice is kept in your browser's local storage, so the banner
    doesn't come back; to change it, use "Cookie settings" at the foot of any page.</p>
    <p>If you accept, the site uses Google Analytics 4 to count visits. It sets first-party cookies (named <code>_ga</code> and
    <code>_ga_</code> followed by an ID) so that repeat visits can be told apart. Google collects the pages you view,
    the page that sent you here, your browser, device and screen size, and an approximate location derived from your
    IP address, and processes that data on its own servers. I see only totals: how many visits, to which pages, from
    where in broad terms.</p>
    <p>The data are kept for two months (Google Analytics' data retention setting for this site). How Google uses
    them is explained in
    <a href="https://policies.google.com/technologies/partner-sites">How Google uses information from sites or apps
    that use its services</a>.</p>
    <p>To opt out, choose "Decline" (or change your choice under "Cookie settings"), block cookies for this site in
    your browser, or install Google's
    <a href="https://tools.google.com/dlpage/gaoptout">Analytics opt-out browser add-on</a>.</p>
    {% else %}
    <p>This site does not use analytics.</p>
    {% endif %}

    <h2>Hosting</h2>
    <p>The site is hosted on GitHub Pages; GitHub records visitors' IP addresses for security under its own
    <a href="https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement">privacy
    statement</a>.</p>

    <h2>Fonts</h2>
    <p>Pages load their fonts from Google Fonts, so your browser sends Google a request, including your IP address,
    when a page opens.</p>

    <h2>The contact form</h2>
    <p>The form on the home page sends your name, email address, chosen topic and message through
    <a href="https://formsubmit.co">FormSubmit</a>, a third-party service, which delivers them to my email. FormSubmit
    handles the message under its own terms. I use what you send only to reply to you; I don't add you to any list or
    pass your message on. I keep messages in my email only as long as the conversation needs them; to have yours
    deleted, email me.</p>

    <h2>Nothing else</h2>
    <p>The site has no accounts, comments, advertising or tracking beyond what is listed here.</p>

    <h2>Questions</h2>
    <p>Email <a href="mailto:{{ contact_email }}">{{ contact_email }}</a>.</p>
    <p><em>Last updated {{ updated }}.</em></p>
  </div>
</article>
</main>
""" + _BLOG_FOOT


# --- Thanks and 404 pages -------------------------------------------------------------------------------------------
# Both from the subpage template (root-absolute links, so 404.html works at any URL depth on GitHub Pages); noindex.
THANKS_TEMPLATE = _BLOG_HEAD + r"""
<main id="main">
<header class="blog-hero">
  <div class="blog-hero-inner">
    <div class="blog-kicker">Contact</div>
    <h1>Message sent</h1>
    <p class="blog-tagline">Thank you for reaching out. Your message is on its way, and I'll get back to you as soon as I can.</p>
  </div>
</header>
<article>
  <div class="post-end" style="margin-top:0; border-top:none">
    <a href="/">&larr; Back to the home page</a>
    <a href="/portfolio">Data portfolio &rarr;</a>
  </div>
</article>
</main>
""" + _BLOG_FOOT

NOT_FOUND_TEMPLATE = _BLOG_HEAD + r"""
<main id="main">
<header class="blog-hero">
  <div class="blog-hero-inner">
    <div class="blog-kicker">404</div>
    <h1>Page not found</h1>
    <p class="blog-tagline">The page you asked for isn't here. It may have moved, or the link may be mistyped.</p>
  </div>
</header>
<article>
  <div class="post-body">
    <ul>
      <li><a href="/">Home</a>: research, teaching and contact</li>
      <li><a href="/portfolio">Data portfolio</a></li>
      <li><a href="/blog/">Writing</a>: Threshold Effects</li>
      <li><a href="/timothy-spivey-cv.pdf">CV (PDF)</a></li>
    </ul>
  </div>
</article>
</main>
""" + _BLOG_FOOT


def _render_simple(template, title, desc, path):
    return render_template_string(
        template, site=SITE, nav_html=nav_html(on_blog=True), nav_css=NAV_CSS, blog=BLOG,
        og_type="website", noindex=True, page_title=f"{title} | {SITE['name']}", page_desc=desc,
        page_url=f"{SITE['base_url']}{path}")


def render_thanks():
    return _render_simple(THANKS_TEMPLATE, "Message sent", "Your message is on its way.", "/thanks.html")


def render_not_found():
    return _render_simple(NOT_FOUND_TEMPLATE, "Page not found", "The page you asked for isn't here.", "/404.html")


# --- Portfolio page -------------------------------------------------------------------------------------------------
# /portfolio is rendered from static/data/portfolio.json, which tools/build_portfolio_data.py writes from each
# project's results files. Every number on the page comes from that file. Its styles are the .pf-* classes below,
# added to the subpage stylesheet (_BLOG_HEAD) on this page only, so the blog's HTML does not change.

PORTFOLIO_CSS = r"""
    /* PORTFOLIO (.pf-*) */
    .pf-hero {
      background: linear-gradient(135deg, var(--navy) 0%, #16293d 60%, var(--blue) 100%);
      padding: 9.5rem 2rem 4.5rem; position: relative; overflow: hidden;
    }
    .pf-hero::before {
      content: ''; position: absolute; inset: 0; pointer-events: none;
      background: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='60' height='60'%3E%3Ccircle cx='30' cy='30' r='1' fill='rgba(255,255,255,.06)'/%3E%3C/svg%3E") repeat;
    }
    .pf-hero-inner { position: relative; z-index: 1; max-width: 1100px; margin: 0 auto; }
    .pf-hero .blog-kicker { margin-bottom: 1rem; }
    .pf-hero h1 {
      font-family: 'Playfair Display', serif; font-size: clamp(2.2rem, 5.5vw, 3.25rem); font-weight: 700;
      color: var(--white); line-height: 1.12; max-width: 820px; margin-bottom: 1rem;
    }
    .pf-intro { font-size: 1.06rem; line-height: 1.6; color: rgba(255,255,255,.78); max-width: 720px; }
    .pf-skills { display: flex; flex-wrap: wrap; gap: .5rem; margin-top: 1.5rem; list-style: none; }
    .pf-skills li {
      font-size: .8rem; padding: .35rem .8rem; border-radius: 999px;
      border: 1px solid rgba(226,200,75,.5); color: #f8f2dc;
    }
    .pf-wrap { background: var(--sand); padding: 4rem 2rem 5rem; }
    .pf-grid {
      max-width: 1100px; margin: 0 auto;
      display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1.5rem; align-items: start;
    }
    .pf-card {
      background: var(--white); border: 1px solid var(--border); border-radius: var(--radius);
      padding: 1.75rem; display: flex; flex-direction: column; gap: 1rem; min-width: 0;
    }
    .pf-card--pending { border-style: dashed; border-color: #c9c2ad; }
    .pf-eyebrow {
      font-size: .78rem; font-weight: 700; letter-spacing: .12em; text-transform: uppercase;
      color: var(--accent-text);
    }
    .pf-card h2 { font-family: 'Playfair Display', serif; font-size: 1.6rem; line-height: 1.2; color: var(--navy); }
    .pf-question { font-size: .95rem; line-height: 1.55; color: #3f4d59; }
    .pf-text { font-size: .95rem; line-height: 1.55; }
    .pf-small { font-size: .82rem; line-height: 1.55; color: var(--muted); }
    .pf-toggle { display: flex; flex-wrap: wrap; gap: .5rem; }
    .pf-btn {
      font: inherit; font-size: .875rem; cursor: pointer; min-height: 44px; padding: .6rem 1rem;
      border-radius: 8px; border: 1px solid var(--border); background: var(--white); color: var(--text);
    }
    .pf-btn[aria-pressed="true"] { background: var(--navy); border-color: var(--navy); color: var(--white); font-weight: 600; }
    .pf-btn:focus-visible { outline: 3px solid var(--accent-text); outline-offset: 2px; }   /* 5.8:1 on white */
    .pf-panel { display: flex; flex-direction: column; gap: .6rem; }
    .pf-panel[hidden] { display: none; }
    .pf-stack { display: flex; height: 36px; border-radius: 6px; overflow: hidden; }
    .pf-seg-power { background: #a8870a; }
    .pf-seg-transport { background: var(--blue); }
    .pf-seg-damage { background: #2b2f36; }
    .pf-seg-unattributed { background: #c9ccd1; }
    .pf-legend { font-size: .875rem; line-height: 1.6; color: #3f4d59; }
    .pf-legend .pf-key-power { color: var(--accent-text); }
    .pf-legend .pf-key-transport { color: var(--blue); }
    .pf-row { display: flex; align-items: center; gap: .75rem; font-size: .875rem; }
    .pf-row-label { flex: 0 0 9.5rem; }
    .pf-track { flex: 1; background: #efece4; height: 22px; border-radius: 4px; min-width: 0; }
    .pf-fill { height: 22px; background: var(--blue); border-radius: 4px; }
    .pf-row-value { flex: 0 0 3.6rem; text-align: right; font-weight: 700; font-variant-numeric: tabular-nums; }
    .pf-diverge { display: flex; flex-direction: column; gap: .25rem; }
    .pf-drow { display: flex; align-items: center; gap: .5rem; font-size: .8rem; }
    .pf-drow-name { flex: 0 0 4.6rem; }
    .pf-dtrack { flex: 1; position: relative; height: 14px; background: var(--sand); min-width: 0; }
    .pf-dtrack::before { content: ''; position: absolute; left: 50%; top: 0; bottom: 0; width: 1px; background: #8a8a8a; }
    .pf-dbar { position: absolute; top: 2px; height: 10px; border-radius: 2px; }
    .pf-dbar--gain { background: var(--blue); left: 50%; }
    .pf-dbar--loss { background: #a8870a; right: 50%; }
    .pf-drow-value { flex: 0 0 3.2rem; text-align: right; font-variant-numeric: tabular-nums; }
    .pf-picker { display: flex; align-items: center; flex-wrap: wrap; gap: .5rem; }
    .pf-picker-label { flex: 0 0 100%; font-size: .875rem; }
    .pf-result {
      background: var(--light); border-radius: 8px; padding: 1rem;
      display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: .75rem;
    }
    .pf-result span { font-size: .875rem; color: #3f4d59; }
    .pf-result output { font-family: 'Playfair Display', serif; font-size: 1.75rem; font-weight: 700; color: var(--navy); }
    .pf-chart { width: 100%; height: auto; display: block; }
    .pf-chart text { font-family: 'Inter', sans-serif; fill: var(--muted); }
    .pf-chart--wide text { font-size: 13px; }       /* user units: >= 11 px on screen with >= 440 px of card */
    .pf-chart--narrow text { font-size: 12px; }     /* about 13 px at a 390 px phone */
    .pf-chart--narrow { display: none; }
    .pf-chartbox { container-type: inline-size; width: 100%; }   /* not on .pf-card: a contained grid item collapses */
    @container (max-width: 440px) {
      .pf-chart--wide { display: none; }
      .pf-chart--narrow { display: block; }
    }
    .pf-chart .pf-ci { stroke: var(--blue); stroke-width: 2; }
    .pf-chart .pf-pt { fill: var(--blue); }
    .pf-chart .pf-pt--ref { fill: var(--white); stroke: var(--blue); stroke-width: 2; }
    .pf-chart .pf-zero { stroke: #8a8a8a; stroke-width: 1; }
    .pf-chart .pf-grid-line { stroke: #efece4; stroke-width: 1; }
    .pf-chart .pf-sel { fill: rgba(184,151,10,.16); }
    .pf-years { display: grid; grid-template-columns: repeat(11, minmax(0, 1fr)); gap: .25rem; }
    .pf-years .pf-btn { min-width: 0; min-height: 44px; padding: .25rem 0; font-size: .78rem; font-variant-numeric: tabular-nums; }
    .pf-table { width: 100%; border-collapse: collapse; font-size: .875rem; font-variant-numeric: tabular-nums; }
    .pf-table caption { text-align: left; font-size: .82rem; color: var(--muted); padding-bottom: .4rem; }
    .pf-table th, .pf-table td { padding: .45rem .5rem; border-bottom: 1px solid var(--border); text-align: right; }
    .pf-table th:first-child { text-align: left; }
    .pf-table thead th { font-weight: 600; color: var(--navy); }
    .pf-table[hidden], .pf-picker[hidden], .pf-result[hidden] { display: none; }
    .pf-readout { font-size: .9rem; font-weight: 600; color: var(--navy); min-height: 1.5em; }
    .pf-flow { display: flex; align-items: center; gap: .75rem; flex-wrap: wrap; }
    .pf-flow-box { background: var(--light); border-radius: 8px; padding: .85rem 1.1rem; text-align: center; }
    .pf-flow-box strong { display: block; font-family: 'Playfair Display', serif; font-size: 1.75rem; color: var(--navy); line-height: 1.2; }
    .pf-flow-box span { font-size: .82rem; color: #3f4d59; }
    .pf-links { display: flex; flex-wrap: wrap; gap: 1rem; font-size: .9rem; font-weight: 500; }
    .pf-links a { color: var(--accent-text); text-decoration: none; border-bottom: 1px solid rgba(184,151,10,.45); }
    .pf-links a:hover { border-bottom-color: var(--accent); }
    .pf-foot {
      max-width: 1100px; margin: 2.5rem auto 0; padding-top: 1.25rem; border-top: 1px solid var(--border);
      font-size: .82rem; color: var(--muted); line-height: 1.6;
    }
    @media (max-width: 1000px) {
      .pf-grid { grid-template-columns: minmax(0, 1fr); }
    }
    @media (forced-colors: active) {
      .pf-btn[aria-pressed="true"] { border: 3px solid Highlight; text-decoration: underline; }
      .pf-card [role="img"], .pf-stack, .pf-track, .pf-dtrack { forced-color-adjust: none; }
    }
    @media (max-width: 760px) {
      .pf-hero { padding: 8rem 1.5rem 3.5rem; }
      .pf-wrap { padding: 3rem 1.25rem 4rem; }
      .pf-card { padding: 1.4rem; }
    }
    @media (max-width: 480px) {
      .pf-row { flex-wrap: wrap; row-gap: .3rem; }
      .pf-row-label { flex: 0 0 100%; }
      .pf-years { display: flex; flex-wrap: wrap; }
      .pf-years .pf-btn { flex: 1 0 44px; }
    }
"""

PORTFOLIO_TEMPLATE = _BLOG_HEAD + r"""
<main id="main">
<header class="pf-hero">
  <div class="pf-hero-inner">
    <div class="blog-kicker">Data portfolio</div>
    <h1>Public data, honest tests, decisions people can use</h1>
    <p class="pf-intro">Each project starts from messy public records and reports what it found, including when the answer was no. Where a project was pre-registered, the card says so. Each card links to the analysis, code or data where they are public.</p>
    <ul class="pf-skills" aria-label="Skills">
      <li>Data engineering</li><li>Survival analysis</li><li>Forecast evaluation</li><li>Causal inference</li><li>Decision analytics</li>
    </ul>
  </div>
</header>

<div class="pf-wrap">
  <div class="pf-grid">
{%- macro head(c) %}
    <p class="pf-eyebrow">{{ c.eyebrow }}</p>
    <h2>{{ c.title }}</h2>
    <p class="pf-question">{{ c.question }}</p>
{%- endmacro %}
{%- macro toggle(c, label) %}
    <div class="pf-toggle" role="group" aria-label="{{ label }}">
      {% for v in c.views %}<button type="button" class="pf-btn" data-pf-view="{{ v.id }}" aria-pressed="{{ 'true' if loop.first else 'false' }}">{{ v.label }}</button>{% endfor %}
    </div>
{%- endmacro %}
{%- macro foot(c) %}
    {% if c.shows %}<p class="pf-small">Shows: {{ c.shows }}</p>{% endif %}
    {% if c.links %}<p class="pf-links">{% for l in c.links %}<a href="{{ l.href }}">{{ l.label }}</a>{% endfor %}</p>{% elif c.links_note %}<p class="pf-small">{{ c.links_note }}</p>{% endif %}
{%- endmacro %}

{% set c = cards.breach %}
  <article class="pf-card" id="pf-{{ c.id }}">
{{ head(c) }}
    <div class="pf-flow">
      {% for f in c.flow %}<div class="pf-flow-box"><strong>{{ f.display }}</strong><span>{{ f.label }}</span></div>{% if not loop.last %}<svg width="28" height="16" viewBox="0 0 28 16" aria-hidden="true"><path d="M2 8h22M18 2l6 6-6 6" fill="none" stroke="#5a6a78" stroke-width="2"/></svg>{% endif %}{% endfor %}
    </div>
{{ foot(c) }}
  </article>

{% set c = cards.wtngd %}
  <article class="pf-card" id="pf-{{ c.id }}" data-pf-toggle>
{{ head(c) }}
{{ toggle(c, "Choose a view") }}
    <div class="pf-panel" data-pf-panel="causes">
      <div class="pf-stack" role="img" aria-label="Cell sites out by cause: {% for s in c.causes %}{{ s.label|lower }} {{ s.display }}{{ ', ' if not loop.last }}{% endfor %}">
        {% for s in c.causes %}<div class="pf-seg-{{ s.key }}" style="width: {{ '%.2f'|format(100 * s.value / c.causes_total) }}%"></div>{% endfor %}
      </div>
      <p class="pf-legend">{% for s in c.causes %}{% if s.key in ('power', 'transport') %}<strong class="pf-key-{{ s.key }}">{{ s.label }} {{ s.display }}</strong>{% elif s.key == 'damage' %}<strong>{{ s.label }} {{ s.display }}</strong>{% else %}{{ s.label }} {{ s.display }}{% endif %}{{ ' &middot; '|safe if not loop.last }}{% endfor %}</p>
      <p class="pf-small">{{ c.causes_note }}</p>
    </div>
    <div class="pf-panel" data-pf-panel="zones" hidden>
      {% set zmax = c.zones|map(attribute='value')|max %}
      {% for z in c.zones %}<div class="pf-row"><span class="pf-row-label">{{ z.label }}</span><div class="pf-track"><div class="pf-fill" style="width: {{ '%.2f'|format([92 * z.value / zmax, 1.5]|max) }}%"></div></div><span class="pf-row-value">{{ z.display }}</span></div>{% endfor %}
      <p class="pf-small">{{ c.zones_note }}</p>
    </div>
    <p class="pf-text"><strong>{{ c.takeaway_label or "Takeaway" }}:</strong> {{ c.takeaway }}</p>
    {% if c.timing_note %}<p class="pf-small">{{ c.timing_note }}</p>{% endif %}
{{ foot(c) }}
    {% if c.cite %}<p class="pf-small">{{ c.cite }}</p>{% endif %}
  </article>

{% set c = cards.fiber %}
  <article class="pf-card pf-card--pending" id="pf-{{ c.id }}">
{{ head(c) }}
    <p class="pf-small">{{ c.note }}</p>
    {% if c.sample_note %}<p class="pf-small">{{ c.sample_note }}</p>{% endif %}
    {% if c.plan_record %}<p class="pf-small">{{ c.plan_record }}</p>{% endif %}
  </article>

{% set c = cards.btngd %}
  <article class="pf-card" id="pf-{{ c.id }}" data-pf-toggle>
{{ head(c) }}
    <p class="pf-text">{{ c.rule }}</p>
{{ toggle(c, "Choose which winds") }}
    {% for v in c.views %}
    <div class="pf-panel" data-pf-panel="{{ v.id }}"{% if not loop.first %} hidden{% endif %}>
      <div class="pf-diverge" role="img" aria-label="{{ c.summary[v.id] }}">
        {% for s in c.storms %}{% set g = s[v.id] %}
        <div class="pf-drow"><span class="pf-drow-name">{{ s.name }}</span><div class="pf-dtrack">{% if g != 0 %}<div class="pf-dbar pf-dbar--{{ 'gain' if g > 0 else 'loss' }}" style="width: {{ '%.2f'|format(48 * (g|abs) / c.scale) }}%"></div>{% endif %}</div><span class="pf-drow-value">{{ s[v.id ~ '_display'] }}</span></div>
        {% endfor %}
      </div>
    </div>
    {% endfor %}
    <p class="pf-small">{{ c.axis_note }}</p>
    <p class="pf-text"><strong>Result ({{ c.verdict }}):</strong> {{ c.result }}</p>
    {% if c.plan_record %}<p class="pf-small">{{ c.plan_record }}</p>{% endif %}
{{ foot(c) }}
  </article>

{% set c = cards.medicaid %}
  <article class="pf-card" id="pf-{{ c.id }}" data-pf-years>
{{ head(c) }}
    <div class="pf-chartbox">
    {% for g in med.layouts %}
    <svg class="pf-chart pf-chart--{{ g.layout }}" viewBox="0 0 {{ g.w }} {{ g.h }}" role="img" aria-label="Event-study estimates by year relative to expansion, with 95% intervals">
      {% for t in g.ticks %}<line class="pf-grid-line" x1="{{ g.left }}" x2="{{ g.w - g.right }}" y1="{{ t.y }}" y2="{{ t.y }}"/><text x="{{ g.left - 6 }}" y="{{ t.y + 4 }}" text-anchor="end">{{ t.display }}</text>{% endfor %}
      {% for p in g.points %}<rect class="pf-sel" data-pf-sel="{{ p.t }}" x="{{ p.x - g.step / 2 }}" y="{{ g.top }}" width="{{ g.step }}" height="{{ g.h - g.top - g.bottom }}"{% if p.t != med.default %} visibility="hidden"{% endif %}/>{% endfor %}
      <line class="pf-zero" x1="{{ g.left }}" x2="{{ g.w - g.right }}" y1="{{ g.zero }}" y2="{{ g.zero }}"/>
      {% for p in g.points %}<line class="pf-ci" x1="{{ p.x }}" x2="{{ p.x }}" y1="{{ p.ylo }}" y2="{{ p.yhi }}"/><circle class="pf-pt{{ ' pf-pt--ref' if p.t == -1 }}" cx="{{ p.x }}" cy="{{ p.y }}" r="{{ 4.5 if g.layout == 'wide' else 3.5 }}"/>{% if p.label %}<text x="{{ p.x }}" y="{{ g.h - g.bottom + 16 }}" text-anchor="middle">{{ p.t_display }}</text>{% endif %}{% endfor %}
    </svg>
    {% endfor %}
    </div>
    <div class="pf-years" role="group" aria-label="Choose a year relative to expansion">
      {% for p in c.points %}<button type="button" class="pf-btn" data-pf-year="{{ p.t }}" data-pf-readout="{{ p.readout }}" aria-pressed="{{ 'true' if p.t == med.default else 'false' }}">{{ p.t_display }}</button>{% endfor %}
    </div>
    <p class="pf-readout" aria-live="polite">{{ med.default_readout }}</p>
    <p class="pf-small">{{ c.chart_note }}</p>
    <p class="pf-text"><strong>{{ c.takeaway_label or "Takeaway" }}:</strong> {{ c.takeaway }}</p>
    {% if c.design %}<p class="pf-small">{{ c.design }}</p>{% endif %}
    {% if c.data_note %}<p class="pf-small">{{ c.data_note }}</p>{% endif %}
{{ foot(c) }}
  </article>

{% set c = cards.retention %}
  <article class="pf-card" id="pf-{{ c.id }}" data-pf-sim data-pf-annual="{{ c.annual_discount }}">
{{ head(c) }}
    {% for f in c.findings %}<p class="pf-text">{{ f }}</p>{% endfor %}
    <div class="pf-picker" role="group" aria-label="Monthly margin" data-pf-js hidden><span class="pf-picker-label">Monthly margin (illustrative margins)</span>
      {% for m in c.margins %}<button type="button" class="pf-btn" data-pf-margin="{{ m.value }}" aria-pressed="{{ 'true' if m.value == c.default.margin else 'false' }}">{{ m.display }}</button>{% endfor %}
    </div>
    <div class="pf-picker" role="group" aria-label="Monthly churn" data-pf-js hidden><span class="pf-picker-label">Monthly churn</span>
      {% for k in c.churns %}<button type="button" class="pf-btn" data-pf-churn="{{ k.value }}" aria-pressed="{{ 'true' if k.value == c.default.churn else 'false' }}">{{ k.display }}</button>{% endfor %}
    </div>
    <div class="pf-result" data-pf-js hidden><span id="pf-save-label">{{ c.value_label }}</span><output aria-labelledby="pf-save-label" aria-live="polite">{{ c.grid[c.default.margin ~ '|' ~ c.default.churn].display }}</output></div>
    <table class="pf-table" data-pf-nojs>
      <caption>{{ c.table_caption }}</caption>
      <thead><tr><th scope="col">Margin (illustrative)</th>{% for k in c.churns %}<th scope="col">{{ k.display }} churn</th>{% endfor %}</tr></thead>
      <tbody>{% for m in c.margins %}<tr><th scope="row">{{ m.display }}</th>{% for k in c.churns %}<td>{{ c.grid[m.value ~ '|' ~ k.value].display }}</td>{% endfor %}</tr>{% endfor %}</tbody>
    </table>
    <p class="pf-small">{{ c.note }}</p>
    {% if c.data_note %}<p class="pf-small">{{ c.data_note }}</p>{% endif %}
{{ foot(c) }}
  </article>

{% set c = cards.mlb %}
  <article class="pf-card" id="pf-{{ c.id }}" data-pf-toggle>
{{ head(c) }}
{{ toggle(c, "Show as") }}
    <div class="pf-panel" role="img" aria-label="{{ c.aria }}">
      {% for o in c.outcomes %}<div class="pf-row"><span class="pf-row-label">{{ o.label }}</span><div class="pf-track"><div class="pf-fill" style="width: {{ '%.2f'|format(o.share) }}%"></div></div><span class="pf-row-value"><span data-pf-show="count">{{ o.n }}</span><span data-pf-show="share" hidden>{{ o.share_display }}</span></span></div>{% endfor %}
    </div>
    <p class="pf-text"><strong>{{ c.takeaway_label }}:</strong> {{ c.takeaway }}</p>
    {% if c.data_link %}<p class="pf-small"><a href="{{ c.data_link.href }}">{{ c.data_link.label }}</a></p>{% endif %}
{{ foot(c) }}
  </article>
  </div>
  <p class="pf-foot">Each card names its data source; linked projects give full sources and licences.</p>
</div>
</main>

<script src="static/js/retention-sim.js"></script>
<script>
(function () {
  function press(btns, on) { btns.forEach(function (b) { b.setAttribute('aria-pressed', b === on ? 'true' : 'false'); }); }
  document.querySelectorAll('[data-pf-toggle]').forEach(function (card) {
    var btns = Array.prototype.slice.call(card.querySelectorAll('[data-pf-view]'));
    btns.forEach(function (b) {
      b.addEventListener('click', function () {
        var v = b.getAttribute('data-pf-view');
        press(btns, b);
        card.querySelectorAll('[data-pf-panel]').forEach(function (p) { p.hidden = p.getAttribute('data-pf-panel') !== v; });
        card.querySelectorAll('[data-pf-show]').forEach(function (s) { s.hidden = s.getAttribute('data-pf-show') !== v; });
      });
    });
  });
  document.querySelectorAll('[data-pf-sim]').forEach(function (card) {
    if (typeof SIM === 'undefined') { return; }              // no script: the table stays
    var annual = parseFloat(card.getAttribute('data-pf-annual')), out = card.querySelector('output');
    var ms = Array.prototype.slice.call(card.querySelectorAll('[data-pf-margin]'));
    var cs = Array.prototype.slice.call(card.querySelectorAll('[data-pf-churn]'));
    function cur(list, attr) { return parseFloat(list.filter(function (b) { return b.getAttribute('aria-pressed') === 'true'; })[0].getAttribute(attr)); }
    function update() {
      var v = Math.round(SIM.customerValue(cur(ms, 'data-pf-margin'), cur(cs, 'data-pf-churn'), annual) / 10) * 10;
      out.textContent = '$' + v.toLocaleString('en-US');
    }
    ms.forEach(function (b) { b.addEventListener('click', function () { press(ms, b); update(); }); });
    cs.forEach(function (b) { b.addEventListener('click', function () { press(cs, b); update(); }); });
    card.querySelectorAll('[data-pf-js]').forEach(function (el) { el.hidden = false; });
    card.querySelectorAll('[data-pf-nojs]').forEach(function (el) { el.hidden = true; });
    update();
  });
  document.querySelectorAll('[data-pf-years]').forEach(function (card) {
    var btns = Array.prototype.slice.call(card.querySelectorAll('[data-pf-year]')), out = card.querySelector('.pf-readout');
    btns.forEach(function (b) {
      b.addEventListener('click', function () {
        var t = b.getAttribute('data-pf-year');
        press(btns, b);
        out.textContent = b.getAttribute('data-pf-readout');
        card.querySelectorAll('[data-pf-sel]').forEach(function (r) {
          r.setAttribute('visibility', r.getAttribute('data-pf-sel') === t ? 'visible' : 'hidden');
        });
      });
    });
  });
})();
</script>
""" + _BLOG_FOOT


if __name__ == "__main__":
    if "--build" in sys.argv:
        build()
    else:
        app.run(debug=True)
