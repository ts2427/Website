# timothydspivey.com

Personal and academic site of Timothy D. Spivey. Served by GitHub Pages from the
committed files in `main` (custom domain in `CNAME`).

## How it's built

`site.py` is a single-file generator (Flask + Jinja templates held as strings):

```
pip install -r requirements.txt
python site.py            # local preview at http://127.0.0.1:5000
python site.py --build    # writes index.html, blog/, threshold/ and sitemap.xml
```

Content lives in `content/*.yaml` (papers, courses, applied work, service, talks, awards…) and in the
settings block at the top of `site.py`. Values starting with `TODO` render nothing.

`retention-playbook.html` is a standalone page: `site.py` serves it but does not generate it. Its
analysis code and results live in a separate repository.

Its share card, `static/retention-card.png` (1200×630, used by `og:image`), comes from
`scripts/make_card.py`. Edit the title or byline there and rerun it if the page title changes:

```
pip install pillow
python scripts/make_card.py               # uses Georgia from C:/Windows/Fonts
python scripts/make_card.py --font path/to/serif.ttf   # on other systems
```

## Before you push

Commit the regenerated HTML with the change that caused it. The **Check generated pages** workflow
(`.github/workflows/check-build.yml`) rebuilds the site on every push and pull request and fails if the
committed HTML differs from what `site.py` produces (the footer's "Last updated" line excepted), or if a
published page contains an export tag or `TODO` text.

## Contact form

The form posts through FormSubmit to `FORM_EMAIL` in `site.py` (currently the school address). Switch it
before graduation, since university accounts can close. Changing the address sends a one-time activation
email to the new inbox; click it, or submissions are not delivered.

## Decisions

Dated decisions and corrections: `docs/decisions.md`.
