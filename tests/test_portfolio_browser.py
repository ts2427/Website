"""Browser checks for /portfolio in headless Chrome (or Edge). Standard library only; skipped if no browser is found.

    python -m unittest tests.test_portfolio_browser

The built page is loaded into two iframes, 375 px and 1280 px wide (headless Chrome will not make a window narrower
than about 500 px, and an iframe gives the page a true 375 px viewport, media queries included):

- at 375 px, the document's scrollWidth must not exceed the viewport;
- at 1280 px, the 11 Medicaid year buttons sit on one row;
- the retention card's script (the playbook's sim.js) gives the nine values in portfolio.json.

Analytics is stripped from the test copy, and the browser may reach only Google Fonts.
"""
from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "portfolio.html"
DATA = ROOT / "static" / "data" / "portfolio.json"
SIM = ROOT / "static" / "js" / "retention-sim.js"

CANDIDATES = [
    os.environ.get("PORTFOLIO_CHROME", ""),
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
]
BROWSER = next((c for c in CANDIDATES if c and Path(c).exists()), None)
# CI sets PORTFOLIO_REQUIRE_BROWSER=1: there a missing browser is a failure, not a skip.
REQUIRE = os.environ.get("PORTFOLIO_REQUIRE_BROWSER") == "1"

WRAPPER = """<!doctype html>
<html><head><meta charset="utf-8"></head>
<body style="margin:0">
<iframe id="narrow" src="portfolio.html" style="width:375px;height:900px;border:0;display:block"></iframe>
<iframe id="wide" src="portfolio.html" style="width:1280px;height:900px;border:0;display:block"></iframe>
<script>
var expected = __GRID__, results = {}, pending = 2;
function measure(frame) {
  var w = frame.contentWindow, d = frame.contentDocument, de = d.documentElement, r = {};
  r.viewport = w.innerWidth;
  r.scrollWidth = de.scrollWidth;
  r.overflowing = Array.prototype.slice.call(d.querySelectorAll('main *')).filter(function (el) {
    return el.getBoundingClientRect().right > w.innerWidth + 0.5;
  }).slice(0, 6).map(function (el) { return el.tagName.toLowerCase() + '.' + (el.className.baseVal !== undefined ? el.className.baseVal : el.className); });
  var years = Array.prototype.slice.call(d.querySelectorAll('[data-pf-year]'));
  r.yearButtons = years.length;
  r.yearRows = years.map(function (b) { return Math.round(b.getBoundingClientRect().top); })
                    .filter(function (v, i, a) { return a.indexOf(v) === i; }).length;
  r.yearMinHeight = Math.min.apply(null, years.map(function (b) { return b.getBoundingClientRect().height; }));
  r.yearMinWidth = Math.min.apply(null, years.map(function (b) { return b.getBoundingClientRect().width; }));
  r.cardWidths = Array.prototype.slice.call(d.querySelectorAll('.pf-card')).map(function (c) { return Math.round(c.getBoundingClientRect().width); });
  var svg = Array.prototype.slice.call(d.querySelectorAll('#pf-medicaid svg')).filter(function (x) { return x.getBoundingClientRect().width > 0; })[0];
  r.chartShown = svg ? svg.getAttribute('class') : null;
  r.axisTextPx = svg ? parseFloat(w.getComputedStyle(svg.querySelector('text')).fontSize) * svg.getBoundingClientRect().width / svg.viewBox.baseVal.width : 0;
  r.simLoaded = typeof w.SIM !== 'undefined';
  if (r.simLoaded) {
    r.simValues = {};
    Object.keys(expected).forEach(function (k) {
      var p = k.split('|');
      r.simValues[k] = Math.round(w.SIM.customerValue(parseFloat(p[0]), parseFloat(p[1]), 0.10) / 10) * 10;
    });
  }
  try {
  var card = d.getElementById('pf-retention');
  r.retentionOutput = card.querySelector('output').textContent;
  r.retentionTableHidden = card.querySelector('[data-pf-nojs]').hidden;
  r.retentionPickersShown = Array.prototype.slice.call(card.querySelectorAll('[data-pf-js]')).every(function (e) { return !e.hidden; });
  var btn = card.querySelector('[data-pf-margin="65"]'), btn2 = card.querySelector('[data-pf-churn="0.01"]');
  btn.click(); btn2.click();
  r.retentionAfterClick = card.querySelector('output').textContent;
  } catch (e) { r.retentionError = String(e); }
  return r;
}
['narrow', 'wide'].forEach(function (id) {
  var f = document.getElementById(id);
  f.addEventListener('load', function () {
    try { results[id] = measure(f); } catch (e) { results[id] = {error: String(e)}; }
    if (--pending === 0) { document.body.setAttribute('data-results', JSON.stringify(results)); }
  });
});
</script>
</body></html>
"""


def strip_analytics(page: str) -> str:
    # the head's Consent Mode default and the footer's consent banner, whose script is the only gtag.js loader
    out = re.sub(r"<!-- Google Analytics 4[^>]*-->\s*<script>.*?</script>", "", page, flags=re.S)
    out = re.sub(r'<div id="consent".*?</div>\s*</div>\s*<script>.*?</script>', "", out, flags=re.S)
    if "googletagmanager" in out:
        raise AssertionError("analytics block not stripped from the test copy")
    return out


@unittest.skipUnless(BROWSER or REQUIRE, "no Chrome or Edge found (set PORTFOLIO_CHROME)")
class PortfolioInBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not BROWSER:
            raise AssertionError("PORTFOLIO_REQUIRE_BROWSER=1 but no Chrome or Edge was found (set PORTFOLIO_CHROME)")
        data = json.loads(DATA.read_text(encoding="utf-8"))
        cls.retention = next(c for c in data["cards"] if c["id"] == "retention")
        grid = {k: v["value"] for k, v in cls.retention["grid"].items()}
        tmp = Path(tempfile.mkdtemp(prefix="pf-browser-"))
        try:
            (tmp / "static" / "js").mkdir(parents=True)
            shutil.copyfile(SIM, tmp / "static" / "js" / "retention-sim.js")
            (tmp / "portfolio.html").write_text(strip_analytics(PAGE.read_text(encoding="utf-8")), encoding="utf-8")
            (tmp / "wrapper.html").write_text(WRAPPER.replace("__GRID__", json.dumps(grid)), encoding="utf-8")
            # On CI runners (Ubuntu 24.04) Chrome's sandbox can be blocked by AppArmor; the page is a local test copy.
            sandbox = ["--no-sandbox"] if os.environ.get("CI") else []
            cmd = [BROWSER, *sandbox, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                   "--allow-file-access-from-files", f"--user-data-dir={tmp / 'profile'}",
                   "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE fonts.googleapis.com, EXCLUDE fonts.gstatic.com",
                   "--virtual-time-budget=8000", "--dump-dom", (tmp / "wrapper.html").as_uri()]
            dom = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=120).stdout
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        m = re.search(r'data-results="([^"]*)"', dom)
        if not m:
            raise AssertionError("the browser returned no measurements; output began: " + dom[:300])
        cls.results = json.loads(html.unescape(m.group(1)))

    def test_no_horizontal_overflow_at_375(self):
        r = self.results["narrow"]
        self.assertNotIn("error", r, r.get("error"))
        self.assertEqual(r["viewport"], 375)
        self.assertLessEqual(r["scrollWidth"], r["viewport"],
                             f"page is {r['scrollWidth']} px wide at 375 px; overflowing: {r['overflowing']}")

    def test_medicaid_years_one_row_at_desktop(self):
        r = self.results["wide"]
        self.assertEqual(r["yearButtons"], 11)
        self.assertEqual(r["yearRows"], 1, "all 11 years on one row at 1280 px")
        self.assertGreaterEqual(r["yearMinHeight"], 44)

    def test_medicaid_year_buttons_tall_enough_on_phones(self):
        self.assertGreaterEqual(self.results["narrow"]["yearMinHeight"], 44)

    def test_cards_fill_their_columns(self):
        for view, least in (("narrow", 300), ("wide", 450)):
            widths = self.results[view]["cardWidths"]
            self.assertEqual(len(widths), 7)
            self.assertGreaterEqual(min(widths), least, f"{view}: {widths}")

    def test_medicaid_chart_readable_and_buttons_wide_enough(self):
        for view, layout in (("narrow", "pf-chart pf-chart--narrow"), ("wide", "pf-chart pf-chart--wide")):
            r = self.results[view]
            self.assertEqual(r["chartShown"], layout)
            self.assertGreaterEqual(r["axisTextPx"], 11, view)
            self.assertGreaterEqual(r["yearMinWidth"], 24, view)

    def test_retention_uses_the_playbook_formula(self):
        for view in ("narrow", "wide"):
            r = self.results[view]
            self.assertNotIn("retentionError", r, r.get("retentionError"))
            self.assertTrue(r["simLoaded"], "static/js/retention-sim.js loaded")
            want = {k: v["value"] for k, v in self.retention["grid"].items()}
            self.assertEqual(r["simValues"], want)
            self.assertEqual(r["retentionOutput"], "$2,410")
            self.assertTrue(r["retentionTableHidden"])
            self.assertTrue(r["retentionPickersShown"])
            self.assertEqual(r["retentionAfterClick"], self.retention["grid"]["65|0.01"]["display"])


if __name__ == "__main__":
    unittest.main()
