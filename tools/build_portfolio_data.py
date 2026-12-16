#!/usr/bin/env python3
"""Build static/data/portfolio.json, the data behind /portfolio.

    python tools/build_portfolio_data.py

Reads each project's results files (read only; nothing outside this repository is written) and writes ONE file,
static/data/portfolio.json. Every number the portfolio page shows is in that file; site.py renders the page from it,
so `python site.py --build` (and CI) never needs the other repositories.

Each card records its sources (repository, commit or tag, path, SHA-256) and when it was built. The script stops,
writing nothing, if a source value differs from the value checked when the page was designed (EXPECTED below).

Source locations default to the author's machine; override with environment variables:
    PORTFOLIO_PROJECTS   folder holding the project repositories (default: this repository's parent folder)
    PORTFOLIO_WTNGD      read-only clone of when-the-network-goes-dark-data at tag v4.0.1
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
OUT = HERE / "static" / "data" / "portfolio.json"
SIM_JS = HERE / "static" / "js" / "retention-sim.js"   # byte-for-byte copy of the playbook's sim.js
MAX_BYTES = 30 * 1024

PROJECTS = Path(os.environ.get("PORTFOLIO_PROJECTS", HERE.parent))
WTNGD = Path(os.environ.get("PORTFOLIO_WTNGD", "C:/Users/mcobp/data/before-network/wtngd-v4.0.1"))
BTNGD = PROJECTS / "before-the-network-goes-dark"
TDS = PROJECTS / "threshold-site"
RETENTION = PROJECTS / "retention-playbook"

# Values checked by hand when the page was designed (Dec 2026). A mismatch stops the build.
EXPECTED = {
    "wtngd_causes": {"power": 58.0, "transport": 30.1, "damage": 6.4, "unattributed": 5.9},
    "wtngd_zones": {"inside 64 kt": 32.4, "outside 34 kt": 0.7},
    "wtngd_median_days_to_50pct": 2.0,
    "btngd_storms": 13,
    "btngd_forecast": (7, 1, 5),    # wins, ties, losses
    "btngd_observed": (12, 1, 0),
    "mlb": {"field": 5, "byes": 13, "seeds": 34, "of": 54},
    "retention_default": 2410,     # value of a kept customer at $50 margin, 1.25% monthly churn, nearest $10
    "retention_headline": 1660,    # playbook headline: sBG cohort model's customer value at a $50 margin, nearest $10
    # methods card (15 Dec 2026): the registered campaign effect (pp, 95% interval) and its decision, and the
    # holdout needed to see a 0.25-point change in monthly churn (customers per group, 12 and 3 months)
    "retention_effect_pp": (-0.25, -1.67, 1.12),
    "retention_decision": "inconclusive",
    "retention_holdout": (2557, 9720),
}

MLB_SOURCE_NOTE = "MLB postseason analysis, Dec 2026 (file not yet in a repo)"
MLB_FILES = ("league_seasons.csv", "team_seasons.csv")

MINUS = "\u2212"
WORDS = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine"}


class Mismatch(SystemExit):
    pass


def check(label, got, want):
    if got != want:
        raise Mismatch(f"build_portfolio_data: {label} is {got!r}, expected {want!r}. Nothing written.")


def sha256(path: Path) -> str:
    """SHA-256 of a text source with LF line endings, as git stores it, so the hash is the same on every machine
    (a Windows checkout with core.autocrlf has CRLF in the working tree; CI's Linux checkout has LF)."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def git(repo: Path, *args) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def git_ref(repo: Path) -> str | None:
    """Short commit (and tag, if HEAD is tagged) of a repository, or None. Read only."""
    commit = git(repo, "rev-parse", "--short", "HEAD")
    if not commit:
        return None
    tag = git(repo, "describe", "--tags", "--exact-match")
    return f"{tag} ({commit})" if tag else commit


def source(repo_name: str, repo: Path, rel: str) -> dict:
    """A source record. Paths are given inside their repository, never as local folders. `committed` is False if
    this file differs from the commit named in `ref` (uncommitted edits elsewhere in the repository don't count)."""
    path = repo / rel
    if not path.exists():
        raise SystemExit(f"build_portfolio_data: source not found: {path}")
    return {"repository": repo_name, "ref": git_ref(repo), "path": rel, "sha256": sha256(path),
            "committed": not git(repo, "status", "--porcelain", "--", rel)}


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def num(x: float, places: int = 1, sign: bool = False) -> str:
    """Display form: fixed places, true minus sign, optional plus sign."""
    s = f"{x:.{places}f}"
    if s.startswith("-"):
        s = MINUS + s[1:]
    if s in ("0", "0.0", "0.00", MINUS + "0.0", MINUS + "0", MINUS + "0.00"):
        return f"{0:.{places}f}"
    return ("+" + s) if (sign and x > 0) else s


# --- When the Network Goes Dark -------------------------------------------------------------------------------------

def card_wtngd() -> tuple[dict, int]:
    rel = "data/analysis/results.json"
    res = json.loads((WTNGD / rel).read_text(encoding="utf-8"))
    pooled = res["chapter_5"]["headlines"]["pooled_all_storms"]
    # The data's own labels. "unattributed" is the remainder; "overattributed" (sites listed under more than one
    # cause) is why the four shares add to slightly more than 100%.
    causes = []
    for key, label in (("power", "Power"), ("transport", "Transport"), ("damage", "Damage"),
                       ("unattributed", "Unattributed")):
        v = round(pooled[key]["value"], 1)
        check(f"WTNGD pooled share '{key}'", v, EXPECTED["wtngd_causes"][key])
        causes.append({"key": key, "label": label, "value": v, "display": f"{num(v)}%"})
    total = round(sum(pooled[k]["value"] for k in ("power", "transport", "damage", "unattributed")), 1)
    over = round(pooled["overattributed"]["value"], 1)
    n_cause_storms = pooled["power"]["n"]

    zones_raw = res["chapter_7"]["by_wind_zone"]
    zones = []
    for key, label in (("inside 64 kt", "Inside 64-kt winds"), ("outside 34 kt", "Outside 34-kt winds")):
        v = round(zones_raw[key]["value"], 1)
        check(f"WTNGD peak share '{key}'", v, EXPECTED["wtngd_zones"][key])
        zones.append({"key": key, "label": label, "value": v, "display": f"{num(v)}%",
                      "n_storms": zones_raw[key]["n_storms"]})
        if not zones_raw[key]["method"].startswith("sum of county peak sites out / sum of sites served"):
            raise SystemExit("build_portfolio_data: the wind-zone shares are no longer pooled; reword the caption")

    days = res["chapter_4"]["headlines"]["median_time_to_50pct_restored"]["value"]
    n_days_storms = res["chapter_4"]["headlines"]["median_time_to_50pct_restored"]["n"]
    # Why storms are left out, in the data's own words: no report after the peak (recovery times); no cause
    # columns in the reports (causes).
    left_out = res["chapter_4"]["headlines"]["storms_left_out_of_time_summaries"]
    no_causes = res["chapter_5"]["headlines"]["not_collected"]
    no_causes_years = sorted(int(s["storm_key"].rsplit("_", 1)[1][:4]) for s in no_causes)
    cause_years = sorted(int(s["storm_key"].rsplit("_", 1)[1][:4]) for s in res["chapter_5"]["storms"])
    check("WTNGD storms with cause data", len(cause_years), pooled["power"]["n"])
    check("WTNGD median days to 50% restored", days, EXPECTED["wtngd_median_days_to_50pct"])
    n_reports = res["chapter_1"]["headlines"]["n_reports_in_scope"]["value"]

    import yaml
    cff = yaml.safe_load((WTNGD / "CITATION.cff").read_text(encoding="utf-8"))
    if cff["license"] != "CC-BY-4.0" or "code is MIT" not in cff["abstract"]:
        raise SystemExit("build_portfolio_data: WTNGD licences changed; update the Cite-as line")
    cite = (f"Cite as: {cff['authors'][0]['family-names']}, T. D. ({cff['date-released'][:4] if isinstance(cff['date-released'], str) else cff['date-released'].year}). "
            f"{cff['title']}, version {cff['version']}. Data CC BY 4.0; code MIT. "
            f"https://doi.org/{cff['doi']} (concept DOI, all versions).")
    storms_rel = "data/analysis/storms.csv"
    with open(WTNGD / storms_rel, encoding="utf-8", newline="") as fh:
        storms = list(csv.DictReader(fh))
    years = sorted(int(s["dirs_activation_date"][:4]) for s in storms)
    n_storms = len(storms)
    check("WTNGD storms with recovery times + storms left out", n_days_storms + len(left_out), n_storms)
    check("WTNGD storms with cause data + storms without", n_cause_storms + len(no_causes), n_storms)
    if not all("no report after its peak" in s["note"] for s in left_out):
        raise SystemExit("build_portfolio_data: a storm is left out of the recovery times for a new reason; "
                         "reword the takeaway")
    left_names = " and ".join(s["storm"] for s in left_out)

    return {
        "id": "wtngd",
        "eyebrow": (f"Open dataset \u00b7 {len(storms)} hurricanes and tropical storms, "
                    f"{years[0]}\u2013{years[-1]}"),
        "title": "When the Network Goes Dark",
        "question": "Why do cell sites go quiet in hurricanes, and how fast do they come back?",
        "views": [{"id": "causes", "label": "Causes"}, {"id": "zones", "label": "By wind zone"}],
        "causes": causes,
        "causes_total": total,
        "causes_note": (f"Share of cell sites out, by the cause the FCC reports give: {n_cause_storms} of the "
                        f"{n_storms} storms ({cause_years[0]}\u2013{cause_years[-1]}), pooled; the reports for the "
                        f"other {len(no_causes)} ({no_causes_years[0]}\u2013{no_causes_years[-1]}) print no cause "
                        f"columns. "
                        f"Shares sum to {num(total)}% because some sites are reported under more than one cause "
                        f"({num(over)}%)."),
        "zones": zones,
        "zones_note": (f"Peak share of cell sites out, pooled across storms (all sites out over all sites served): "
                       f"counties inside hurricane-force winds (64 kt+), {zones[0]['n_storms']} storms, vs. outside "
                       f"tropical-storm-force winds (under 34 kt), the {zones[1]['n_storms']} storms with such "
                       f"counties."),
        "takeaway": ("Towers mostly stand; they go quiet when they lose power or their network link. "
                     f"Across {n_days_storms} of the {n_storms} storms, the median time "
                     f"for half of a storm's peak outages to clear was {int(days)} days ({left_names} had no "
                     "report after their peak, so no recovery could be observed)."),
        # The storm-level median above is a summary across storms, not a Kaplan-Meier estimate (Nate and Nicole are
        # left out, not censored), so the chip says "recovery-time summary" (round 3).
        "shows": (f"Building a checked, versioned dataset from {n_reports} FCC reports: carrier-reported FCC "
                  "Disaster Information Reporting System (DIRS) data, county level; recovery-time summary."),
        "timing_note": ("Recovery times are read at FCC report dates, so each true time lies between two reports."),
        "cite": cite,
        "links": [
            {"label": "Full report", "href": "https://thresholddatasciences.com/analysis/when-the-network-goes-dark/"},
            {"label": "Code", "href": "https://github.com/ts2427/when-the-network-goes-dark-data"},
            # the concept DOI (always resolves to the latest version), as on the CV
            {"label": "Data (DOI)", "href": "https://doi.org/10.5281/zenodo.24477809"},
        ],
        "source": [source("when-the-network-goes-dark-data", WTNGD, rel),
                   source("when-the-network-goes-dark-data", WTNGD, storms_rel),
                   source("when-the-network-goes-dark-data", WTNGD, "CITATION.cff")],
        "built_at": now(),
    }, n_storms


# --- Before the Network Goes Dark -----------------------------------------------------------------------------------

def tally(values):
    return (sum(v > 0 for v in values), sum(v == 0 for v in values), sum(v < 0 for v in values))


def card_btngd(n_dataset: int) -> dict:
    """n_dataset: storms in When the Network Goes Dark v4.0.1, the panel this test is scored on (its plan says 22)."""
    rel = "results/scores_by_storm.csv"
    with open(BTNGD / rel, encoding="utf-8", newline="") as fh:
        rows_48 = [r for r in csv.DictReader(fh) if r["lead_h"] == "48"]
    rows = [r for r in rows_48 if r["status"] == "scored"]
    unscored = [r["storm"] for r in rows_48 if r["status"] == "no forecast available"]
    check("Before: every 48-h storm is scored or has no forecast", len(rows) + len(unscored), len(rows_48))
    check("Before: scored storms at 48 h", len(rows), EXPECTED["btngd_storms"])
    storms, fc, ob = [], [], []
    for r in rows:
        size = float(r["capture_size"])
        g = round((float(r["capture_zone"]) - size) * 100, 1)        # points
        o = round((float(r["capture_obs_full"]) - size) * 100, 1)
        g, o = g + 0.0, o + 0.0                                       # no negative zero
        fc.append(g)
        ob.append(o)
        storms.append({"name": r["storm"] + (f" ({r['advisory_issue_utc'][:4]})" if r is rows[-1] else ""),
                       "forecast": g, "observed": o,
                       "forecast_display": num(g, 1, sign=True), "observed_display": num(o, 1, sign=True)})
    check("Before: forecast wins/ties/losses", tally(fc), EXPECTED["btngd_forecast"])
    check("Before: observed wins/ties/losses", tally(ob), EXPECTED["btngd_observed"])
    w_fc, t_fc, l_fc = tally(fc)
    w_ob, t_ob, l_ob = tally(ob)
    n = len(rows)
    scale = max(abs(v) for v in fc + ob)
    metrics_rel = "src/metrics.py"
    top = re.search(r"top (\d+)% of counties", (BTNGD / metrics_rel).read_text(encoding="utf-8"))
    if not top:
        raise SystemExit("build_portfolio_data: could not read the top-share rule from metrics.py")
    verdict_rel = "results/verdict.json"
    verdict = json.loads((BTNGD / verdict_rel).read_text(encoding="utf-8"))
    check("Before: verdict wins/ties/losses", (verdict["wins"], verdict["ties"], verdict["losses"]), tally(fc))
    check("Before: verdict storms", verdict["n_storms"], len(rows))
    check("Before: verdict", verdict["verdict"], "NO-GO")
    held = [verdict["a_median_gain_ge_5pts"], verdict["b_sign_test"], verdict["c_ci90_above_zero"]]
    plan = (BTNGD / "docs" / "analysis_plan.md").read_text(encoding="utf-8")
    if "5,000 draws, seed 20261208, percentile" not in " ".join(plan.split()):
        raise SystemExit("build_portfolio_data: the plan's interval method changed; reword the card")
    for clause in ("median storm-by-storm gain in capture (zone rule minus size ranking) of at least 5 percentage "
                   "points", "ties counted as losses", "90% interval for the mean gain"):
        if clause not in " ".join(plan.split()):
            raise SystemExit(f"build_portfolio_data: the plan's go rule changed ({clause!r}); reword the card")
    rule_rel = "src/observed_checks.py"
    rule = re.search(r"^MIN_COUNTIES, MIN_EARLIER = (\d+), (\d+)$", (BTNGD / rule_rel).read_text(encoding="utf-8"), re.M)
    if not rule:
        raise SystemExit("build_portfolio_data: could not read the eligibility rule from observed_checks.py")
    arrival_years = [int(r["advisory_issue_utc"][:4]) for r in rows]
    if arrival_years != sorted(arrival_years):
        raise SystemExit("build_portfolio_data: scored storms are not in order of arrival")

    return {
        "id": "btngd",
        "eyebrow": "Forecast test \u00b7 rule fixed before scoring",
        "title": "Before the Network Goes Dark",
        "question": ("Two days before landfall, can the official forecast point to the counties that will lose "
                     "the most cell sites?"),
        "views": [{"id": "forecast", "label": "48-hour forecast"}, {"id": "observed", "label": "Actual winds"}],
        "lead_hours": 48,
        "storms": storms,
        "scale": scale,
        "summary": {
            "forecast": f"Gain by storm with the 48-hour forecast: {w_fc} wins, {t_fc} tie, {l_fc} losses",
            "observed": (f"Gain by storm with actual winds: {w_ob} wins, {t_ob} tie"
                         + (f", {l_ob} losses" if l_ob else "")),
        },
        # The rule and the pass test, from the pre-registered plan (docs/analysis_plan.md) and src/backtest.py.
        "rule": ("The rule ranks counties by expected outages: the share of cell sites out in earlier storms in the "
                 "wind zone the forecast puts the county in, times its number of cell sites. Pass test, set before "
                 f"scoring: a median gain of at least 5 points, at least {verdict['wins_needed']} wins of {n} storms "
                 "(ties count as losses), and a 90% interval for the mean gain above zero."),
        "axis_note": (f"Bars show how much more of a storm's outages its top {top.group(1)}% of counties caught under "
                      f"the rule than under a ranking by number of cell sites did, in percentage points. Bars right of "
                      f"the centre line (+): the rule did better; left (\u2212): worse. Storms in order of "
                      f"arrival, {rows[0]['storm']} ({arrival_years[0]}) to {rows[-1]['storm']} "
                      f"({arrival_years[-1]}). Of the {n_dataset} storms, {len(rows_48)} are eligible "
                      f"({rule.group(1)} or more counties and at least {rule.group(2)} earlier storms); scored: "
                      f"{n} of the {len(rows_48)}, those with a National Hurricane Center advisory 48 hours before "
                      f"arrival ({', '.join(unscored)} had none)."),
        "result": (f"Failed the pass/fail test set before scoring (it needed {verdict['wins_needed']} of {n}); it won "
                   f"{w_fc}, tied {t_fc} and lost {l_fc}"
                   + ("; none of the three conditions held" if not any(held) else "") + ". "
                   f"Median gain {num(100 * verdict['median_gain'])} points, against a {5}-point bar; 90% interval "
                   f"for the mean gain {num(100 * verdict['ci90_mean_gain_lo'])} to "
                   f"{num(100 * verdict['ci90_mean_gain_hi'])} points (resampling whole storms, 5,000 draws, "
                   f"percentile interval). Exploratory: with actual winds in place of the forecast, it won {w_ob}, "
                   f"tied {t_ob} and lost {l_ob}."),
        # The plan's record (round 3): approved and tagged before any forecast was scored; not registered publicly.
        "plan_record": ("Analysis plan approved and tagged plan-v1 on 9 December 2026 (commit 312cab0), before any "
                        "forecast was scored on 10 December; not registered publicly; available on request."),
        "verdict": "NO-GO",
        "verdict_plain": "the rule failed the pass/fail test set before scoring",
        "shows": "Pass/fail rule set in advance, leakage tests, reporting a negative result.",
        "links": [],
        "links_note": "Status: write-up and code in progress (December 2026).",
        "source": [source("before-the-network-goes-dark", BTNGD, rel),
                   source("before-the-network-goes-dark", BTNGD, metrics_rel),
                   source("before-the-network-goes-dark", BTNGD, rule_rel),
                   source("before-the-network-goes-dark", BTNGD, verdict_rel),
                   source("before-the-network-goes-dark", BTNGD, "docs/analysis_plan.md")],
        "built_at": now(),
    }


# --- Retention playbook ---------------------------------------------------------------------------------------------

def customer_value(margin: float, churn: float, annual: float) -> float:
    """Port of SIM.customerValue in the playbook's docs/simulator/sim.js (V = m\u00b7r / (1 + i \u2212 r), r = 1 \u2212 churn,
    i = (1 + annual)^(1/12) \u2212 1). The browser test checks the page's JS gives the same rounded values."""
    r, i = 1 - churn, (1 + annual) ** (1 / 12) - 1
    return margin * r / (1 + i - r)


def round10(v: float) -> int:
    return int(math.floor(v / 10 + 0.5) * 10)      # Math.round(v / 10) * 10, as on the page


def pct_label(rate: float) -> str:
    """1.0%, 1.25%, 1.5%: two places, one trailing zero dropped."""
    t = f"{100 * rate:.2f}"
    return (t[:-1] if t.endswith("0") else t) + "%"


def committed_json(repo_name: str, repo: Path, rel: str) -> tuple[dict, dict]:
    """Read a JSON file as committed at HEAD (never the working tree), with its source record."""
    r = subprocess.run(["git", "-C", str(repo), "show", f"HEAD:{rel}"], capture_output=True)
    if r.returncode != 0:
        raise SystemExit(f"build_portfolio_data: cannot read {rel} at HEAD in {repo_name}")
    src = {"repository": repo_name, "ref": git_ref(repo), "path": rel,
           "sha256": hashlib.sha256(r.stdout).hexdigest(), "committed": True, "read_from": "HEAD"}
    return json.loads(r.stdout.decode("utf-8")), src


def card_retention() -> dict:
    """A methods card (owner decision P1, 15 Dec 2026): how to test a retention campaign before scaling it. The full
    page is an archive; the card names no carrier and gives operators no advice."""
    sim_rel = "docs/simulator/sim.js"
    sim_src = source("retention-playbook", RETENTION, sim_rel)
    if not sim_src["committed"]:
        raise SystemExit(f"build_portfolio_data: {sim_rel} has uncommitted changes in the playbook repo. "
                         "Nothing written.")
    margins, churns, annual = [35, 50, 65], [0.01, 0.0125, 0.015], 0.10
    default = {"margin": 50, "churn": 0.0125}
    grid = {}
    for m in margins:
        for c in churns:
            v = round10(customer_value(m, c, annual))
            grid[f"{m}|{c}"] = {"margin": m, "churn": c, "value": v, "display": f"${v:,}"}
    check("Retention value of a kept customer at $50 and 1.25%", grid["50|0.0125"]["value"],
          EXPECTED["retention_default"])
    results, results_src = committed_json("retention-playbook", RETENTION, "results/results.json")
    headline = round10(results["synthesis"]["clv"]["clv_sbg"]["value"])
    check("Retention playbook headline value of a save", headline, EXPECTED["retention_headline"])

    # The registered campaign test (AIPW, test set): estimate and 95% interval, in percentage points.
    ate = results["ch7_orange"]["ate"]["aipw"]
    effect = tuple(round(100 * ate[k] + 0.0, 2) for k in ("est", "lo", "hi"))
    check("Retention campaign effect (pp)", effect, EXPECTED["retention_effect_pp"])
    decision = results["ch7_orange"]["hypotheses"]["H7a"]["decision"]
    check("Retention campaign decision", decision, EXPECTED["retention_decision"])
    if not effect[1] < 0 < effect[2]:
        raise SystemExit("build_portfolio_data: the campaign interval no longer includes zero; rewrite the card")
    det = results["x_detectability"]
    power = det["inputs"]["power"]
    n12, n3 = det["table"]["0.25pp"]["12m"]["pilot"], det["table"]["0.25pp"]["3m"]["pilot"]
    check("Retention holdout per group, 0.25 pp (12 and 3 months)", (n12, n3), EXPECTED["retention_holdout"])
    base = det["inputs"]["baseline_monthly_churn"]
    # The 1.25% base is S&P Global Market Intelligence (Kagan)'s industry estimate, as the playbook records it.
    bench_rel = "data/hand/us_churn_benchmarks.csv"
    r = subprocess.run(["git", "-C", str(RETENTION), "show", f"HEAD:{bench_rel}"], capture_output=True)
    kagan = [row for row in csv.DictReader(r.stdout.decode("utf-8").splitlines())
             if row["source"].startswith("S&P Global Market Intelligence (Kagan)")]
    if len(kagan) != 1 or float(kagan[0]["value"]) != round(100 * base, 2) or "verified" not in kagan[0]["status"]:
        raise SystemExit("build_portfolio_data: the Kagan benchmark row no longer matches the playbook's base churn")
    kagan_period = kagan[0]["period"]
    if 0.25 not in det["inputs"]["effects_pp"] or det["inputs"]["alpha"] != 0.045:
        raise SystemExit("build_portfolio_data: the playbook's detectability inputs changed; reword the card")
    rows = [x for x in results["x_experiments"]["rows"] if abs(x["effect_pp"] - 100 * ate["est"]) < 1e-9]
    if len(rows) != 1:
        raise SystemExit("build_portfolio_data: the campaign's outcome window is not in x_experiments")
    window = int(rows[0]["window_months"])
    return {
        "id": "retention",
        "eyebrow": "Experiment design \u00b7 customer retention",
        "title": "Testing a retention campaign before scaling it",
        "question": "How do you test a retention campaign before rolling it out to every customer?",
        "findings": [
            ("The analysis plan was pre-registered on 4 December 2026 (tag plan-v2, commit 1f27d89). In public data "
             f"from one telecom retention campaign, the campaign\u2019s estimated effect on churn over the "
             f"{WORDS[window]} months after the campaign was {num(effect[0], 2)} percentage points (95% interval "
             f"{num(effect[1], 2)} to {num(effect[2], 2)}). The interval includes zero, so the result is "
             f"{decision}."),
            (f"How large a holdout would need to be: to see a chosen target (not an estimate) of 0.25 points off a "
             f"{100 * base:g}% monthly churn rate (S&P Global Market Intelligence Kagan's US industry estimate for "
             f"{kagan_period}), held in every month of the test, with {100 * power:.0f}% power at \u03b1 "
             f"{det['inputs']['alpha']:g} takes about {n12:,} customers per group over a year, or {n3:,} over three "
             "months."),
        ],
        "margins": [{"value": m, "display": f"${m}"} for m in margins],
        "churns": [{"value": c, "display": pct_label(c)} for c in churns],
        "annual_discount": annual,
        "default": default,
        "grid": grid,
        # The page's value is rounded to the nearest $10 ($2,410 at the default; the write-up's exact value is $2,412).
        "value_label": "Lifetime value of a kept customer (rounded)",
        "table_caption": "Lifetime value of a kept customer (rounded), by monthly margin and monthly churn",
        "headline": {"value": headline, "display": f"${headline:,}"},
        "note": ("Steady-churn scenario: customer lifetime value if the monthly churn rate stays constant, at a "
                 "10% annual discount, using the playbook's formula. The playbook's headline value of a save, from "
                 f"its cohort model at a $50 margin, is ${headline:,}. Exploratory; the full analysis adds save "
                 "rates, contact costs and backfire."),
        # As the playbook records it (data/codebooks/orange_belgium.md; DATA_LICENSES.md), without the operator's
        # name (site rule: no carrier names; see the round-3 report).
        "data_note": ("Campaign data: OpenML dataset 45580, churn-uplift-mlg, version 1 (Verhelst et al. 2025, "
                      "doi:10.1007/978-3-031-74640-6_21), CC BY-NC-ND 4.0; aggregates only, non-commercial research "
                      "use."),
        "shows": "A pre-registered analysis plan, effects reported with their intervals, holdout sizing, lifetime value.",
        # No link (owner decision R1, 15 Dec 2026): the archive stays reachable at its URL but is promoted nowhere.
        "links": [],
        "script": {"path": SIM_JS.relative_to(HERE).as_posix(), "copied_from": sim_rel},
        "source": [sim_src, results_src],
        "built_at": now(),
    }, RETENTION / sim_rel


# --- Medicaid expansion ---------------------------------------------------------------------------------------------

MEDICAID_RESULT = re.compile(
    r"In expansion states, the uninsured rate among low-income adults fell\s+(?P<pp>\d+\.\d) percentage points more "
    r"than in comparison states \(\u2212(?P=pp) points, 95% interval \u2212(?P<far>\d+\.\d) to \u2212(?P<near>\d+\.\d)\)\.")


def card_medicaid() -> dict:
    rel = "content/data/medicaid-event-study.csv"
    with open(TDS / rel, encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    points = []
    for r in rows:
        t, est, lo, hi = (int(r["year_relative_to_expansion"]), float(r["estimate_pp"]),
                          float(r["ci95_low"]), float(r["ci95_high"]))
        points.append({
            "t": t, "t_display": num(t, 0, sign=True), "estimate": est, "lo": lo, "hi": hi,
            "readout": (f"Year {num(t, 0, sign=True)}: {num(est, 1)} pp (95% interval {num(lo, 1)} to {num(hi, 1)})"
                        if t != -1 else "Year \u22121: reference year (0 by construction)"),
        })
    page_rel = "content/analysis/medicaid-expansion-uninsured.md"
    text = (TDS / page_rel).read_text(encoding="utf-8")
    m = re.search(r"## Result\s+\*\*(.+?)\*\*", text, re.S)
    if not m:
        raise SystemExit("build_portfolio_data: no bold result line under '## Result' in the Medicaid page")
    r = MEDICAID_RESULT.fullmatch(" ".join(m.group(1).split()))
    if not r:
        raise SystemExit("build_portfolio_data: the Medicaid page's result line changed; update the card")
    post = [p["t"] for p in points if p["t"] >= 0]
    if post != list(range(0, max(post) + 1)) or any(p["estimate"] >= 0 for p in points if p["t"] >= 0):
        raise SystemExit("build_portfolio_data: post-expansion estimates are not all below zero; reword the card")
    years = re.search(r"Public Use Microdata Sample, (\d{4})\u2013(\d{4})", text)
    # the 2015 states' pre-period estimates are negative (already falling): e = -6: -4.3 points; e = -5: -3.3 points
    drift = re.search(r"2015 states \(Indiana, New Hampshire, Pennsylvania\) were\s+already drifting \(e = \u22126: "
                      r"\u2212(\d\.\d) points", text)
    if not drift:
        raise SystemExit("build_portfolio_data: the Medicaid page's pre-trend wording changed; reword the card")
    drop2015 = re.search(r"\| Drop the 2015 cohort \(IN, NH, PA\) \(added after seeing results\) \| \u2212(\d+\.\d) \| "
                         r"\u2212(\d+\.\d) to \u2212(\d+\.\d) \|", text)
    if not drop2015 or "year 5 is the 2014 states only" not in text or "doubly robust" not in text:
        raise SystemExit("build_portfolio_data: the Medicaid page's checks or captions changed; reword the card")
    if not years or "KFF" not in text or not re.search(r"states not yet treated\s+and never treated", text):
        raise SystemExit("build_portfolio_data: the Medicaid page's data or comparison wording changed")
    low = min(p["lo"] for p in points)
    ticks = list(range(0, int(low) - 5, -5))           # 0, -5, -10, ... below the lowest interval
    return {
        "id": "medicaid",
        "eyebrow": "Program evaluation \u00b7 \u201cDid it work?\u201d",
        "title": "Medicaid expansion and uninsured rates",
        "question": ("Did the uninsured rate among low-income adults fall more in states that expanded Medicaid "
                     "than in states that did not?"),
        "points": points,
        "y_ticks": [{"value": v, "display": num(v, 0)} for v in ticks],
        "chart_note": ("Change in the uninsured rate among low-income adults (19\u201364, under 138% of the poverty "
                       "line), expansion states compared with comparison states, in percentage points (pp), by year "
                       "relative to expansion, with 95% intervals. Below zero: fewer uninsured. Select a year for "
                       "its estimate."),
        "takeaway_label": "Takeaway",
        # Same sign as the chart: a fall is negative.
        "takeaway": (f"Uninsured rates among low-income adults fell by {r['pp']} percentage points more in "
                     f"expansion states than in comparison states (95% interval {r['near']} to {r['far']} points), "
                     f"averaged over the expansion year and the {WORDS[max(post)]} years after."),
        "design": ("Callaway\u2013Sant'Anna estimator (R package did), doubly robust, weighted by each state's "
                   "low-income adult population, with a multiplier bootstrap clustered by state. Comparison group: "
                   "states that had not yet expanded, or never did, over the same years. The estimate assumes "
                   "uninsured rates in the two groups would otherwise have moved in parallel; the years before "
                   "expansion are consistent with that overall. In the states that expanded in 2015, though, the "
                   f"uninsured rate was already falling relative to the comparison states before expansion; without "
                   f"them the estimate is \u2212{drop2015.group(1)} points (95% interval \u2212{drop2015.group(2)} to "
                   f"\u2212{drop2015.group(3)}; a check added after seeing the results). Year +{max(post)} rests "
                   "on the 2014 states only."),
        "data_note": (f"Data: U.S. Census Bureau, American Community Survey 1-year microdata, "
                      f"{years.group(1)}\u2013{years.group(2)}; expansion dates from KFF."),
        "shows": "Difference-in-differences with staggered adoption.",
        "links": [{"label": "Full analysis",
                   "href": "https://thresholddatasciences.com/analysis/medicaid-expansion-uninsured/"}],
        "source": [source("ThresholdDataSciences", TDS, rel), source("ThresholdDataSciences", TDS, page_rel)],
        "built_at": now(),
    }


# --- MLB postseason rules -------------------------------------------------------------------------------------------

def find_mlb_files() -> list[Path]:
    found = []
    for root, dirs, files in os.walk(PROJECTS):
        dirs[:] = [d for d in dirs if d not in (".git", ".venv", "node_modules", "__pycache__")]
        found += [Path(root) / f for f in files if f in MLB_FILES]
    return found


def card_mlb() -> dict:
    files = find_mlb_files()
    if files:
        # The counting rules live with the analysis; until they do, refuse rather than guess.
        raise SystemExit("build_portfolio_data: MLB season files found "
                         f"({', '.join(str(f) for f in files)}); add the computation before using them.")
    e = EXPECTED["mlb"]
    of = e["of"]
    outcomes = []
    for key, label in (("field", "Playoff field changes"), ("byes", "Byes move"), ("seeds", "Seeds change")):
        n = e[key]
        outcomes.append({"key": key, "label": label, "n": n, "share": round(100 * n / of, 1),
                         "share_display": f"{num(100 * n / of)}%"})
    return {
        "id": "mlb",
        "eyebrow": "Sports analytics \u00b7 in progress",
        "title": "What would a .500 rule change in MLB\u2019s playoffs?",
        "question": f"Replaying {of} league-seasons under a .500 minimum and record-only seeding.",
        "of": of,
        "views": [{"id": "count", "label": "League-seasons"}, {"id": "share", "label": "Share"}],
        "outcomes": outcomes,
        "aria": (f"Of {of} league-seasons: playoff field changes in {e['field']}, byes move in {e['byes']}, "
                 f"seeds change in {e['seeds']}"),
        # The rows count the two rules together, so the takeaway attributes no outcome to either rule.
        "takeaway": (f"With the two rules together, the playoff field changes in {e['field']} of the {of} "
                     f"league-seasons; seeding changes far more often, in {e['seeds']}."),
        "takeaway_label": "So far",
        "shows": "Policy simulation on historical data.",
        # Licence from the database's README (release of 10 Dec 2025): CC BY-SA 3.0 Unported.
        "data_link": {"label": "Data: Lahman Baseball Database (SABR), CC BY-SA 3.0",
                      "href": "https://sabr.org/lahman-database/"},
        "links": [],
        "source": [{"note": MLB_SOURCE_NOTE, "constants": True}],
        "built_at": now(),
    }


# --- Text-only cards ------------------------------------------------------------------------------------------------

def card_breach() -> dict:
    rel = "content/papers.yaml"
    text = (HERE / rel).read_text(encoding="utf-8")
    # one form everywhere (round 2): "1,054 notification records (489 breach events)"
    m = re.search(r"([\d,]+)\s+notification\s+records\s+\(([\d,]+)\s+breach\s+events\)", text)
    if not m:
        raise SystemExit("build_portfolio_data: breach counts not found in the job market paper's abstract")
    return {
        "id": "breach",
        "eyebrow": "Data engineering \u00b7 dissertation",
        "title": "Breach disclosure research pipeline",
        "question": ("Turning publicly reported breach notices, compiled in the licensed Privacy Rights "
                     "Clearinghouse chronology, into events a study can trust."),
        "flow": [{"display": m.group(1), "label": "notification records"},
                 {"display": m.group(2), "label": "breach events"}],
        "shows": ("Deduplication, entity linking, a Python and Snowflake pipeline. The chronology's terms do not "
                  "allow redistribution, so there is no public download."),
        "links": [],
        "source": [source("Website", HERE, rel)],
        "built_at": now(),
    }


def card_fiber() -> dict:
    return {
        "id": "fiber",
        "eyebrow": "Working paper \u00b7 2026",
        "title": "Competition Without Discipline?",
        "question": ("Does fiber entry push cable incumbents to improve service? Staggered "
                     "difference-in-differences on FCC complaint and broadband data."),
        # The plan's record (read from the project repository's README and plan v1; round 3).
        "plan_record": ("Analysis plan locked 27 October 2026 (commit 790bece, tag pre-analysis-plan-v1), before any "
                        "treatment effect was estimated; available on request."),
        "note": "Status: in progress (December 2026).",
        # Tim's wording, 15 Dec 2026 (replaces the T2 sample line, which the locked plan did not support)
        "sample_note": ("Disclosure: the author works for a US cable operator. The analysis uses only public FCC, "
                        "Census and HUD data."),
        # The employer disclosure is page-level now (site.py SITE["employer_note"], at the foot of the page).
        "links": [],
        "source": [{"note": "Text only; no results are shown."}],
        "built_at": now(),
    }


def build() -> dict:
    retention, sim_js = card_retention()
    wtngd, n_storms = card_wtngd()
    # Card order: owner decision R3 (15 Dec 2026).
    cards = [card_breach(), wtngd, card_fiber(), card_btngd(n_storms), card_medicaid(), retention, card_mlb()]
    data = {"version": 1, "generated_by": "tools/build_portfolio_data.py", "cards": cards}
    body = json.dumps(data, ensure_ascii=False, indent=1) + "\n"
    if len(body.encode("utf-8")) > MAX_BYTES:
        raise SystemExit(f"build_portfolio_data: portfolio.json would be {len(body.encode())} bytes "
                         f"(limit {MAX_BYTES}). Nothing written.")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    SIM_JS.parent.mkdir(parents=True, exist_ok=True)
    SIM_JS.write_bytes(sim_js.read_bytes().replace(b"\r\n", b"\n"))      # as git stores it
    if sha256(SIM_JS) != retention["source"][0]["sha256"]:
        raise SystemExit("build_portfolio_data: the copied retention-sim.js does not match its source")
    OUT.write_text(body, encoding="utf-8")
    return data


if __name__ == "__main__":
    d = build()
    size = OUT.stat().st_size
    print(f"Wrote {OUT.relative_to(HERE)} ({size:,} bytes, {len(d['cards'])} cards)")
    for c in d["cards"]:
        if any(s.get("constants") for s in c["source"]):
            print(f"  note: card '{c['id']}' uses constants: {c['source'][0]['note']}")
    sys.exit(0)
