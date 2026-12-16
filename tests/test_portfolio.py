"""Checks for /portfolio. Standard library only:

    python -m unittest discover -s tests

1. The values checked when the page was designed are the values in static/data/portfolio.json.
2. Every number shown on the built page (portfolio.html, inside <main>) exists in portfolio.json.
3. The page names no employer, carrier or AI tool, and the data file stays under 30 KB with a source per card.
"""
from __future__ import annotations

import hashlib
import json
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "static" / "data" / "portfolio.json"
PAGE = ROOT / "portfolio.html"

NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def numbers_in(text: str) -> set[float]:
    """Numbers as written, sign and thousands separators dropped (signs are checked in the expected-value tests)."""
    return {round(float(m.replace(",", "")), 4) for m in NUMBER.findall(text)}


def json_numbers(obj) -> set[float]:
    out: set[float] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            out |= json_numbers(v)
    elif isinstance(obj, list):
        for v in obj:
            out |= json_numbers(v)
    elif isinstance(obj, bool):
        pass
    elif isinstance(obj, (int, float)):
        out.add(round(abs(float(obj)), 4))
    elif isinstance(obj, str):
        out |= numbers_in(obj)
    return out


class _MainText(HTMLParser):
    """Visible text inside <main>: element text, SVG <text>, aria-labels. Skips <script> and <style>."""

    def __init__(self):
        super().__init__()
        self.depth_main = 0
        self.skip = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "main":
            self.depth_main += 1
        if tag in ("script", "style"):
            self.skip += 1
        if self.depth_main and not self.skip:
            for k, v in attrs:
                if k in ("aria-label", "data-pf-readout") and v:
                    self.parts.append(v)

    def handle_endtag(self, tag):
        if tag == "main":
            self.depth_main -= 1
        if tag in ("script", "style"):
            self.skip -= 1

    def handle_data(self, data):
        if self.depth_main and not self.skip:
            self.parts.append(data)


def page_text() -> str:
    p = _MainText()
    p.feed(PAGE.read_text(encoding="utf-8"))
    return "\n".join(p.parts)


def load():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    return data, {c["id"]: c for c in data["cards"]}


class ExpectedValues(unittest.TestCase):
    def setUp(self):
        self.data, self.cards = load()

    def test_wtngd(self):
        c = self.cards["wtngd"]
        self.assertEqual({s["key"]: s["value"] for s in c["causes"]},
                         {"power": 58.0, "transport": 30.1, "damage": 6.4, "unattributed": 5.9})
        self.assertEqual([s["label"] for s in c["causes"]], ["Power", "Transport", "Damage", "Unattributed"])
        self.assertEqual({z["key"]: z["value"] for z in c["zones"]}, {"inside 64 kt": 32.4, "outside 34 kt": 0.7})
        # every count is tied to the 22, with the data's own reason (review, 15 Dec 2026)
        self.assertIn("Across 20 of the 22 storms, the median time for half of a storm's peak outages to clear was "
                      "2 days (Nate and Nicole had no report after their peak, so no recovery could be observed)",
                      c["takeaway"])
        self.assertIn("22 hurricanes and tropical storms, 2017\u20132026", c["eyebrow"])
        self.assertIn("17 of the 22 storms (2019\u20132026), pooled; the reports for the other 5 (2017\u20132018) "
                      "print no cause columns", c["causes_note"])
        self.assertIn({"label": "Data (DOI)", "href": "https://doi.org/10.5281/zenodo.24477809"}, c["links"])
        self.assertIn("Shares sum to 100.4% because some sites are reported under more than one cause", c["causes_note"])
        self.assertIn("pooled across storms", c["zones_note"])
        self.assertIn("Disaster Information Reporting System (DIRS)", c["shows"])
        self.assertIn("recovery-time summary", c["shows"])
        self.assertNotIn("survival analysis", c["shows"].lower())
        self.assertIn("version 4.0.1. Data CC BY 4.0; code MIT. https://doi.org/10.5281/zenodo.24477809", c["cite"])
        self.assertIn("(64 kt+), 22 storms", c["zones_note"])
        self.assertIn("(under 34 kt), the 18 storms with such counties", c["zones_note"])

    def test_btngd(self):
        c = self.cards["btngd"]
        self.assertEqual(len(c["storms"]), 13)

        def tally(key):
            v = [s[key] for s in c["storms"]]
            return sum(x > 0 for x in v), sum(x == 0 for x in v), sum(x < 0 for x in v)

        self.assertEqual(tally("forecast"), (7, 1, 5))
        self.assertEqual(tally("observed"), (12, 1, 0))
        for s in c["storms"]:
            for key in ("forecast", "observed"):
                self.assertEqual(s[key], round(s[key], 1), "gains are points to 1 decimal")
        self.assertEqual(c["result"], "Failed the pass/fail test set before scoring (it needed 10 of 13); it won 7, "
                                      "tied 1 and lost 5; none of the three conditions held. Median gain 4.3 points, "
                                      "against a 5-point bar; 90% interval for the mean gain \u22128.1 to 13.8 points "
                                      "(resampling whole storms, 5,000 draws, percentile interval). Exploratory: with "
                                      "actual winds in place of the forecast, it won 12, tied 1 and lost 0.")
        self.assertIn("commit 312cab0", c["plan_record"])
        self.assertIn("at least 10 wins of 13 storms (ties count as losses)", c["rule"])
        self.assertIn("ranks counties by expected outages", c["rule"])
        self.assertNotIn("track error", json.dumps(c))
        # Milton's forecast and observed gains are equal in scores_by_storm.csv (checked 15 Dec 2026), not a copy error
        milton = next(s for s in c["storms"] if s["name"] == "Milton")
        self.assertEqual((milton["forecast"], milton["observed"]), (16.9, 16.9))
        self.assertEqual(c["storms"][-1]["name"], "Isaias (2026)", "in order of arrival: Isaias is the 2026 storm")

    def test_medicaid(self):
        c = self.cards["medicaid"]
        self.assertEqual([p["t"] for p in c["points"]], list(range(-5, 6)))
        ref = next(p for p in c["points"] if p["t"] == -1)
        self.assertEqual((ref["estimate"], ref["lo"], ref["hi"]), (0.0, 0.0, 0.0))
        self.assertEqual(c["takeaway"], "Uninsured rates among low-income adults fell by 7.2 percentage points more "
                                        "in expansion states than in comparison states (95% interval 4.6 to 9.7 "
                                        "points), averaged over the expansion year and the five years after.")
        self.assertEqual(c["takeaway"].count("7.2"), 1, "the figure once")
        self.assertIn("already falling relative to the comparison states", c["design"])
        self.assertIn("Callaway\u2013Sant'Anna estimator", c["design"])
        self.assertIn("clustered by state", c["design"])
        self.assertIn("without them the estimate is \u22127.2 points (95% interval \u221210.3 to \u22124.1", c["design"])
        self.assertIn("Year +5 rests on the 2014 states only.", c["design"])
        self.assertNotIn("leaves the result unchanged", c["design"])
        self.assertTrue(all(p["estimate"] < 0 for p in c["points"] if p["t"] >= 0), "chart and takeaway agree in sign")
        self.assertIn("low-income adults", c["question"])
        self.assertIn("parallel", c["design"])
        self.assertTrue(c["data_note"].startswith("Data: U.S. Census Bureau, American Community Survey"))

    def test_mlb(self):
        c = self.cards["mlb"]
        self.assertEqual(c["of"], 54)
        self.assertEqual({o["key"]: o["n"] for o in c["outcomes"]}, {"field": 5, "byes": 13, "seeds": 34})
        self.assertTrue(c["source"][0].get("constants"), "MLB numbers are flagged as constants until a file exists")

    def test_breach(self):
        c = self.cards["breach"]
        self.assertEqual([f["display"] for f in c["flow"]], ["1,054", "489"])
        self.assertEqual([f["label"] for f in c["flow"]], ["notification records", "breach events"])
        self.assertIn("publicly reported breach notices, compiled in the licensed Privacy Rights Clearinghouse "
                      "chronology", c["question"])
        self.assertIn("terms do not allow redistribution", c["shows"])

    def test_phase1_wording(self):
        self.assertEqual(self.cards["fiber"]["eyebrow"], "Working paper \u00b7 2026")
        self.assertNotIn("disclosure", self.cards["fiber"], "the employer disclosure is page-level")
        self.assertEqual(self.cards["fiber"]["note"], "Status: in progress (December 2026).")
        b = self.cards["btngd"]
        self.assertEqual(b["verdict_plain"], "the rule failed the pass/fail test set before scoring")
        self.assertIn("Of the 22 storms, 16 are eligible (30 or more counties and at least 4 earlier storms); "
                      "scored: 13 of the 16, those with a National Hurricane Center advisory 48 hours before arrival "
                      "(Barry, Nicole, Debby had none)", b["axis_note"])
        self.assertEqual(b["links_note"], "Status: write-up and code in progress (December 2026).")
        self.assertEqual(self.cards["medicaid"]["takeaway_label"], "Takeaway")
        r = self.cards["retention"]
        self.assertEqual(r["headline"]["value"], 1660)
        self.assertTrue(r["note"].startswith("Steady-churn scenario"))
        self.assertIn("$1,660", r["note"])

    def test_retention_is_a_methods_card(self):
        """Owner decision P1 (15 Dec 2026): how to test a campaign before scaling it; no carrier, no advice."""
        c = self.cards["retention"]
        self.assertEqual(c["question"], "How do you test a retention campaign before rolling it out to every customer?")
        text = " ".join(c["findings"])
        for s in ("pre-registered", "\u22120.25 percentage points", "(95% interval \u22121.67 to 1.12)",
                  "includes zero", "inconclusive", "2,557 customers per group", "9,720 over three months"):
            self.assertIn(s, text)
        self.assertEqual(c["value_label"], "Lifetime value of a kept customer (rounded)")
        for s in ("over the two months after the campaign", "a chosen target (not an estimate) of 0.25 points",
                  "\u03b1 0.045", "tag plan-v2, commit 1f27d89"):
            self.assertIn(s, text)
        self.assertEqual(c["links"], [], "R1: the archive is promoted nowhere")
        blob = json.dumps(c, ensure_ascii=False) + PAGE.read_text(encoding="utf-8")
        self.assertNotRegex(blob, r"(?i)so what|charter|comcast|optimum|cable one|frontier|verizon")

    def test_retention_values(self):
        """Nine values of a save from the playbook's formula (sim.js customerValue), nearest $10."""
        c = self.cards["retention"]
        self.assertEqual([m["value"] for m in c["margins"]], [35, 50, 65])
        self.assertEqual([k["display"] for k in c["churns"]], ["1.0%", "1.25%", "1.5%"])
        self.assertEqual(c["default"], {"margin": 50, "churn": 0.0125})
        i = (1 + c["annual_discount"]) ** (1 / 12) - 1
        for m in c["margins"]:
            for k in c["churns"]:
                r = 1 - k["value"]
                want = round(m["value"] * r / (1 + i - r) / 10) * 10
                cell = c["grid"][f"{m['value']}|{k['value']}"]
                self.assertEqual(cell["value"], want)
                self.assertEqual(cell["display"], f"${want:,}")
        self.assertEqual(c["grid"]["50|0.0125"]["value"], 2410)
        src = c["source"][0]
        self.assertEqual(src["path"], "docs/simulator/sim.js")
        self.assertTrue(src["committed"])
        copy = ROOT / c["script"]["path"]
        # hashes are of LF text (tools/build_portfolio_data.py), whatever this checkout's line endings are
        self.assertEqual(hashlib.sha256(copy.read_bytes().replace(b"\r\n", b"\n")).hexdigest(), src["sha256"],
                         "static/js/retention-sim.js is a byte-for-byte copy of the playbook's sim.js")


class PageAndFile(unittest.TestCase):
    def setUp(self):
        self.data, self.cards = load()

    def test_every_number_on_the_page_is_in_the_json(self):
        shown = numbers_in(page_text())
        missing = sorted(shown - json_numbers(self.data))
        self.assertEqual(missing, [], f"numbers on the page that are not in portfolio.json: {missing}")

    def test_page_shows_the_headline_numbers(self):
        text = page_text()
        for s in ("58.0%", "30.1%", "6.4%", "5.9%", "32.4%", "0.7%", "1,054", "489", "$2,410"):
            self.assertIn(s, text)

    def test_cards_and_sources(self):
        order = ["breach", "wtngd", "fiber", "btngd", "medicaid", "retention", "mlb"]     # owner decision R3
        self.assertEqual([c["id"] for c in self.data["cards"]], order)
        page = PAGE.read_text(encoding="utf-8")
        self.assertEqual(sorted(order, key=lambda k: page.index(f'id="pf-{k}"')), order, "page order")
        for c in self.data["cards"]:
            self.assertTrue(c["source"], c["id"])
            self.assertRegex(c["built_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
            for s in c["source"]:
                if "path" in s:
                    self.assertRegex(s["sha256"], r"^[0-9a-f]{64}$")
                    self.assertFalse(re.match(r"^[A-Za-z]:|^/", s["path"]), "paths stay inside their repository")

    def test_charts_read_out(self):
        """Round 3, Step 8: the BTNGD rows are a captioned list and the MLB values are read out (no role=img)."""
        page = PAGE.read_text(encoding="utf-8")
        for cid in ("btngd", "mlb"):
            card = page[page.index(f'id="pf-{cid}"'):]
            card = card[:card.index("</article>")]
            self.assertNotIn('role="img"', card, cid)
        btngd = page[page.index('id="pf-btngd"'):]
        for view in ("forecast", "observed"):
            self.assertIn(f'<ul class="pf-diverge" aria-labelledby="pf-btngd-{view}">', btngd)
            self.assertRegex(btngd, rf'<p class="pf-small pf-caption" id="pf-btngd-{view}">Gain by storm with [^<]*wins')
        self.assertIn("Bars right of the centre line (+): the rule did better; left (\u2212): worse.", page)
        self.assertIn("scroll-padding-top: 80px", page)

    def test_size(self):
        self.assertLess(DATA.stat().st_size, 30 * 1024)

    def test_no_employer_carrier_or_ai_names(self):
        text = PAGE.read_text(encoding="utf-8") + DATA.read_text(encoding="utf-8")
        banned = r"\b(AI|A\.I\.|artificial intelligence|Claude|ChatGPT|Anthropic|OpenAI|Mediacom|Comcast|Xfinity|" \
                 r"Charter|Spectrum|Cox|AT&amp;T|AT&T|Verizon|T-Mobile|Frontier|Altice|Optimum|Lumen|CenturyLink|" \
                 r"Windstream|Orange|KKBox)\b"
        self.assertEqual(re.findall(banned, text), [])

    def test_nav_and_sitemap(self):
        self.assertIn('<a href="/portfolio" class="active" aria-current="page">Portfolio</a>',
                      PAGE.read_text(encoding="utf-8"))
        self.assertIn("<loc>https://timothydspivey.com/portfolio</loc>",
                      (ROOT / "sitemap.xml").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
