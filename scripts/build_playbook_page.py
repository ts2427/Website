"""Build retention-playbook.html from the playbook repository's prerendered page, fitted into this site.

    python scripts/build_playbook_page.py --source <retention-playbook>/docs/review_draft/index.html \
        --charts <retention-playbook>/results/figures/svg

The playbook repository owns the page's content and numbers (its template is prerendered from results.json).
This script adds only what belongs to this site: the site's nav and footer (from site.py, so they match the other
pages), Google Analytics (site.py's measurement ID), the canonical link, favicon, share card and Article JSON-LD,
and it copies the charts the page uses, and its PDF, to static/retention-playbook/. Rerun it after the page is rebuilt.
The archived first version stays at retention-playbook-v1.html (from tag playbook-v1).
"""
from __future__ import annotations

import argparse
import html
import importlib.util
import json
import re
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
OUT = HERE / "retention-playbook.html"
CHART_DIR = HERE / "static" / "retention-playbook"
CHART_URL = "/static/retention-playbook/"
PUBLISHED = "2026-12-07"
MODIFIED = "2026-12-10"
STANDALONE_NAME = "Who-leaves-who-to-save-v2.html"   # offline copy, published beside the PDF
# Archived since 15 Dec 2026 (owner decision P1): reachable at its URL, not indexed, promoted nowhere but the
# portfolio card, and left out of the sitemap. The banner replaces the page's own version bar (the version stays in
# the hero byline, so the page no longer shows it twice).
ARCHIVE_ROBOTS = '<meta name="robots" content="noindex,follow">'
ARCHIVE_BANNER = ('<style>.archive-note{background:var(--navy);color:#9fb7cf;font-size:14px;'
                  'padding:8px max(5vw,16px);line-height:1.4;border-bottom:1px solid #2c4560}</style>\n'
                  '<aside class="archive-note" aria-label="Archive status">Archived research demonstration '
                  '(December 2026). Kept for reference; not maintained.</aside>')


def load_site():
    """Import site.py under another name (a module called `site` would collide with Python's own)."""
    spec = importlib.util.spec_from_file_location("spivey_site", HERE / "site.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# Site chrome, scoped so it cannot restyle the page's own elements. Values are the site's (blog pages).
CHROME_CSS = """
<style>
.site-nav, .site-footer, .skip-link {
  --s-navy:#0d1b2a; --s-accent:#b8970a; --s-accent-text:#7a6304; --s-sand:#f4f2ed; --s-text:#16222d;
  --s-muted:#5a6a78; --s-border:#ddd9cd; --s-white:#ffffff; --s-radius:12px; --s-shadow-lg:0 12px 48px rgba(13,27,42,.14);
}
body { padding-top: 64px; }
[id] { scroll-margin-top: 120px; }
nav.nav { top: 64px; }                     /* the page's sticky chapter bar sits below the fixed site nav;
                                              nav.nav outranks the page's own later .nav{top:0} */
.skip-link { position:absolute; left:1rem; top:-3rem; z-index:200; background:var(--s-navy); color:var(--s-white);
  padding:.6rem 1rem; border-radius:8px; font:600 .875rem 'Inter',sans-serif; text-decoration:none; }
.skip-link:focus { top:.75rem; }
nav.site-nav { position:fixed; top:0; left:0; right:0; z-index:100; backdrop-filter:blur(14px) saturate(160%);
  background:#fff; border-bottom:1px solid var(--s-border); height:64px; display:flex; align-items:center;
  font-family:'Inter',sans-serif; line-height:1.65; }
.site-nav .nav-inner { max-width:1100px; margin:0 auto; padding:0 2rem; width:100%; display:flex; align-items:center;
  justify-content:space-between; }
.site-nav .nav-logo { font-family:'Playfair Display',serif; font-size:1.15rem; font-weight:700; color:var(--s-navy);
  text-decoration:none; }
.site-nav .nav-links { display:flex; gap:2rem; list-style:none; margin:0; padding:0; }
.site-nav .nav-links a { text-decoration:none; font-size:.875rem; font-weight:500; color:var(--s-muted); transition:color .2s; }
.site-nav .nav-links a:hover { color:var(--s-accent-text); }
.site-nav .nav-menu { display:none; position:relative; }
.site-nav .nav-menu summary { list-style:none; cursor:pointer; user-select:none; display:inline-flex; align-items:center;
  gap:.45rem; font-size:.875rem; font-weight:600; color:var(--s-navy); padding:.45rem .85rem;
  border:1px solid var(--s-border); border-radius:8px; background:var(--s-white); }
.site-nav .nav-menu summary::-webkit-details-marker { display:none; }
.site-nav .nav-menu summary::before { content:"\\2630"; font-size:1rem; line-height:1; }
.site-nav .nav-menu[open] summary { color:var(--s-accent-text); border-color:var(--s-accent); }
.site-nav .nav-menu[open] summary::before { content:"\\2715"; }
.site-nav .nav-menu ul { position:absolute; right:0; top:calc(100% + .5rem); min-width:200px; list-style:none;
  margin:0; padding:.4rem 0; background:var(--s-white); border:1px solid var(--s-border); border-radius:var(--s-radius);
  box-shadow:var(--s-shadow-lg); }
.site-nav .nav-menu a { display:block; padding:.7rem 1.2rem; font-size:.95rem; font-weight:500; color:var(--s-text);
  text-decoration:none; }
.site-nav .nav-menu a:hover, .site-nav .nav-menu a:focus { color:var(--s-accent-text); background:var(--s-sand); }
@media (max-width: 767px) {
  .site-nav .nav-links { display:none; }
  .site-nav .nav-menu { display:block; }
  .site-nav .nav-inner { padding:0 1.25rem; }
}
footer.site-footer { background:var(--s-navy); color:rgba(255,255,255,.5); text-align:center; padding:2rem;
  font:.82rem/1.65 'Inter',sans-serif; }
footer.site-footer p { margin:0 auto; max-width:none; }   /* the page's p{max-width:68ch} would left-align it */
@media print { .card img.fig-pic { max-height:7in!important; width:auto!important; max-width:100%!important;
  margin:0 auto!important } }
footer.site-footer strong { color:rgba(255,255,255,.8); }
footer.site-footer a { color:#e2c84b; text-decoration:underline; text-underline-offset:2px; }
footer.site-footer a:hover { text-decoration:underline; }
</style>
"""


PAIR = re.compile(r'<img class="fig-wide" src="figs/([^"]+\.svg)"([^>]*)>'
                  r'<img class="fig-narrow" src="figs/([^"]+\.svg)"[^>]*>')


def svg_size(path: Path) -> tuple[int, int]:
    m = re.search(r'viewBox="[\d.]+ [\d.]+ ([\d.]+) ([\d.]+)"', path.read_text(encoding="utf-8")[:2000])
    if not m:
        raise SystemExit(f"build_playbook_page: no viewBox in {path.name}")
    return round(float(m.group(1))), round(float(m.group(2)))


def chart_pictures(page: str, charts: Path) -> tuple[str, int]:
    """Each wide/narrow pair of <img> (one hidden by CSS, both downloaded) becomes one <picture>: the browser
    fetches only the file it shows. width/height from the wide SVG's viewBox reserve the space."""
    def one(m):
        wide, attrs, narrow = m.group(1), m.group(2), m.group(3)
        w, h = svg_size(charts / wide)
        return (f'<picture><source media="(max-width:600px)" srcset="figs/{narrow}">'
                f'<img class="fig-pic" src="figs/{wide}"{attrs} width="{w}" height="{h}" loading="lazy" '
                f'decoding="async"></picture>')
    return PAIR.subn(one, page)


def once(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise SystemExit(f"build_playbook_page: expected one match for {old[:60]!r}, found {text.count(old)}")
    return text.replace(old, new)


PERSON_ID = "https://timothydspivey.com/#person"   # same as site.py PERSON_ID


def head_extras(site: dict, page: str, common: str) -> str:
    base = site["base_url"]
    url = f"{base}/retention-playbook"
    title = re.search(r'<meta property="og:title" content="([^"]*)"', page).group(1)
    desc = re.search(r'<meta name="description" content="([^"]*)"', page).group(1)
    author = {"@type": "Person", "@id": PERSON_ID, "name": "Timothy D. Spivey", "url": base}   # = home Person
    pdf = re.search(r'href="([^"/:]+\.pdf)"', page)
    citation = (f'<meta name="citation_title" content="{title}">\n'
                '<meta name="citation_author" content="Spivey, Timothy D.">\n'
                f'<meta name="citation_publication_date" content="{PUBLISHED.replace("-", "/")}">\n'
                + (f'<meta name="citation_pdf_url" content="{base}{CHART_URL}{pdf.group(1)}">\n' if pdf else ""))
    # Article only. No Dataset node (review, 15 Dec 2026): there is no download, and a dataset licence would
    # conflict with KKBox's research-only terms.
    ld = {"@context": "https://schema.org", "@graph": [
        {"@type": "ScholarlyArticle", "@id": f"{url}#article", "headline": html.unescape(title),
         "description": html.unescape(desc), "image": f"{base}/static/retention-card.png",
         "datePublished": PUBLISHED, "dateModified": MODIFIED, "author": author, "mainEntityOfPage": url}]}
    return (f'<link rel="canonical" href="{url}">\n'
            f'{ARCHIVE_ROBOTS}\n'
            '<meta name="author" content="Timothy D. Spivey">\n'
            f'<meta property="og:site_name" content="{site["name"]}">\n'
            f'<meta property="og:image" content="{base}/static/retention-card.png">\n'
            '<meta property="og:image:width" content="1200">\n<meta property="og:image:height" content="630">\n'
            '<meta property="og:image:alt" content="Who leaves, who to save, and what it costs, by Timothy D. Spivey">\n'
            '<meta name="twitter:card" content="summary_large_image">\n'
            + citation +
            f'<script type="application/ld+json">\n{json.dumps(ld, indent=2, ensure_ascii=False)}\n</script>\n'
            + common)          # favicon, theme colour, fonts and analytics: site.py HEAD_COMMON


def site_chrome(mod) -> tuple[str, str, str]:
    """The site's nav, footer and common head, rendered from site.py exactly as this page uses them.
    tools/check_playbook_chrome.py compares the built page against this, so the page cannot drift from site.py."""
    site = mod.SITE
    with mod.app.test_request_context():
        nav = mod.nav_html(on_blog=True)
        foot = mod.render_template_string(mod._BLOG_FOOT, site=site)   # year: site.py COPYRIGHT_YEAR
        common = mod.render_template_string(mod.HEAD_COMMON, site=site)
    nav = once(nav, '<nav aria-label="Main">', '<nav aria-label="Main" class="site-nav">')
    # the footer and what follows it (the analytics consent banner and its script), up to </body>
    foot = re.search(r"<footer>.*?(?=\s*</body>)", foot, re.S).group(0).replace("<footer>", '<footer class="site-footer">', 1)
    return nav, foot, common.strip() + "\n"


def build(source: Path, charts: Path) -> dict:
    mod = load_site()
    site = mod.SITE
    page = source.read_text(encoding="utf-8")
    for bad in ("TODO", "claude:viewport", "<!--"):
        if bad in page:
            raise SystemExit(f"build_playbook_page: the source page contains {bad!r}; fix it in the playbook repo")
    if f'<meta property="og:url" content="{site["base_url"]}/retention-playbook">' not in page:
        raise SystemExit("build_playbook_page: og:url must be the main page URL")

    nav, foot, common = site_chrome(mod)

    page = once(page, '<meta name="viewport" content="width=device-width, initial-scale=1">\n',
                '<meta name="viewport" content="width=device-width, initial-scale=1">\n' + head_extras(site, page, common))
    page = once(page, "</head>", CHROME_CSS + "</head>")
    # Site rules applied to the playbook's own text (site review, Dec 2026), so a rebuild never brings the old
    # wording back: one disclaimer sentence site-wide; the employment disclosure, the playbook's AI-use statement
    # and its dataset terms stay as written.
    disclaimer = site["disclaimer"]
    page = once(page, "  <li>Disclosure: The author works for a US cable operator. This is independent work on public "
                      "data only; no employer data or input. The author's employer is excluded from every comparison.</li>",
                "  <li>Disclosure: The author works for a US cable operator, and the author's employer is excluded "
                f"from every comparison. {disclaimer}</li>")
    # The page's closing line repeated the site footer's disclaimer and copyright; the footer keeps them (round 2).
    page = once(page, ' <p style="color:var(--mute);font-size:14px">Analysis built in Python from public data; no employer '
                      'data. © 2026 Timothy D. Spivey.</p>\n', "")
    # HEAD_COMMON already preconnects to Google Fonts; drop the page's own copy.
    page = once(page, '<link rel="preconnect" href="https://fonts.googleapis.com">\n', "")
    page = once(page, " </table></div>\n <h3 style=\"font-size:18px;margin:26px 0 6px\">The confirmatory family",
                " </table></div>\n"
                " <p style=\"font-size:14.5px;color:var(--mute);margin:10px 0 0\">This page is non-commercial research; "
                "results from KKBox and Orange Belgium data are not offered or used for consulting.</p>\n"
                " <h3 style=\"font-size:18px;margin:26px 0 6px\">The confirmatory family")
    # the page's version bar becomes the archive banner (the hero byline keeps the version)
    i = page.index('<div class="draft">')
    if page.count('<div class="draft">') != 1:
        raise SystemExit("build_playbook_page: expected one version bar")
    j = page.index("</div>", i) + len("</div>")
    if "config.release.current" not in page[i:j]:
        raise SystemExit("build_playbook_page: the version bar no longer holds the version")
    page = page[:i] + ARCHIVE_BANNER + page[j:]
    # the page brings its own <main id="main"> and skip link (§10 D47); keep the site's skip link only
    page = once(page, '<a class="skip-link" href="#main">Skip to content</a>\n', '')
    page = once(page, "<body>\n", "<body>\n" + nav + "\n")
    page = once(page, "</body>", foot + "\n</body>")

    used = sorted(set(re.findall(r'src="figs/([^"]+\.svg)"', page)))
    missing = [n for n in used if not (charts / n).exists()]
    if missing:
        raise SystemExit(f"build_playbook_page: charts not found in {charts}: {missing}")
    # `used` (above) already lists the narrow charts: it is read before the pairs become <picture>s
    page, n_pictures = chart_pictures(page, charts)
    if 'class="fig-narrow"' in page:
        raise SystemExit("build_playbook_page: a narrow chart is left outside a <picture>")
    pdfs = sorted(set(re.findall(r'href="([^"/:]+\.pdf)"', page)))     # the page's PDF, built beside it
    for name in pdfs:
        if not (source.parent / name).exists():
            raise SystemExit(f"build_playbook_page: {name} not found beside the source page (rebuild the page)")
        page = page.replace(f'href="{name}"', f'href="{CHART_URL}{name}"')
    page = page.replace('src="figs/', f'src="{CHART_URL}')
    page = page.replace('srcset="figs/', f'srcset="{CHART_URL}')
    page = page.replace('href="figs/', f'href="{CHART_URL}')      # "Open full size" links to the same SVGs
    if 'figs/' in page:
        raise SystemExit("build_playbook_page: a figs/ path was left unrewritten")
    if CHART_DIR.exists():
        shutil.rmtree(CHART_DIR)
    CHART_DIR.mkdir(parents=True)
    for n in used:
        shutil.copy2(charts / n, CHART_DIR / n)
    for name in pdfs:
        shutil.copy2(source.parent / name, CHART_DIR / name)
    standalone = source.parent / "standalone.html"            # single-file offline copy (playbook §10 D52)
    if not standalone.exists():
        raise SystemExit("build_playbook_page: standalone.html not found beside the source page (rebuild the page)")
    shutil.copy2(standalone, CHART_DIR / STANDALONE_NAME)
    OUT.write_text(page, encoding="utf-8")
    return {"page": str(OUT.relative_to(HERE)), "charts": len(used), "pdf": pdfs, "standalone": STANDALONE_NAME, "pictures": n_pictures}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", type=Path, required=True, help="the playbook repo's docs/review_draft/index.html")
    ap.add_argument("--charts", type=Path, required=True, help="the playbook repo's results/figures/svg")
    a = ap.parse_args()
    print(build(a.source, a.charts))
