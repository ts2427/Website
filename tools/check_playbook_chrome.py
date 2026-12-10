"""Fail if retention-playbook.html's nav, footer or common head differ from what site.py renders now (review 11, E1).

    python tools/check_playbook_chrome.py

The playbook page is prerendered in another repository and fitted into this site by scripts/build_playbook_page.py,
which takes these three pieces from site.py. When site.py changes them (a nav item, the degree wording at the
January switch, the footer), the page must be rebuilt; this check says so instead of letting the page drift.
"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    builder = load("build_playbook_page", ROOT / "scripts" / "build_playbook_page.py")
    nav, foot, common = builder.site_chrome(builder.load_site())
    page = (ROOT / "retention-playbook.html").read_text(encoding="utf-8")
    problems = [name for name, part in (("nav", nav), ("footer", foot), ("common head", common))
                if part not in page]
    if problems:
        print("retention-playbook.html is out of date with site.py (" + ", ".join(problems) + "). Rebuild it:\n"
              "  python scripts/build_playbook_page.py --source <retention-playbook>/docs/review_draft/index.html "
              "--charts <retention-playbook>/results/figures/svg")
        return 1
    print("OK: retention-playbook.html nav, footer and common head match site.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
