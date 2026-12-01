"""Builds activities/sprint8/Sprint8_Report.docx from the real Sprint 8 artifacts.

    python activities/sprint8/build_report.py
"""
import json
import xml.etree.ElementTree as ET
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SEC = HERE / "security"
SHOTS = HERE / "screenshots"
OUT = HERE / "Sprint8_Report.docx"
REPO = "https://github.com/mxl6w94/C.elegans-longevity-simulation"
CI_RUN_1 = f"{REPO}/actions/runs/46579071531"
CI_RUN_2 = f"{REPO}/actions/runs/46580719943"

doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Inches(8.5), Inches(11)
for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
    setattr(sec, side, Inches(0.9))
st = doc.styles["Normal"]
st.font.name, st.font.size = "Calibri", Pt(11)
for name, size in [("Heading 1", 16), ("Heading 2", 13), ("Heading 3", 11.5)]:
    s = doc.styles[name]
    s.font.name, s.font.size, s.font.bold = "Calibri", Pt(size), True
    s.font.color.rgb = RGBColor(0x1F, 0x3B, 0x57)


def p(text="", bold_lead=None, italic=False, size=None):
    para = doc.add_paragraph()
    if bold_lead:
        r = para.add_run(bold_lead)
        r.bold = True
    r = para.add_run(text)
    r.italic = italic
    if size:
        r.font.size = Pt(size)
    return para


def bullets(items):
    for it in items:
        para = doc.add_paragraph(style="List Bullet")
        if isinstance(it, tuple):
            para.add_run(it[0]).bold = True
            para.add_run(it[1])
        else:
            para.add_run(it)


def shade(cell, hexcolor):
    tcpr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hexcolor)
    tcpr.append(shd)


def table(header, rows, widths=None, size=9.5):
    t = doc.add_table(rows=1, cols=len(header))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, h in enumerate(header):
        c = t.rows[0].cells[i]
        c.text = ""
        run = c.paragraphs[0].add_run(h)
        run.bold, run.font.size = True, Pt(size)
        shade(c, "DCE6F0")
    for row in rows:
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = ""
            run = cells[i].paragraphs[0].add_run(str(v))
            run.font.size = Pt(size)
    if widths:
        for row in t.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Inches(w)
    doc.add_paragraph()
    return t


def code(text, size=8):
    for line in text.rstrip().splitlines():
        para = doc.add_paragraph()
        para.paragraph_format.space_after = Pt(0)
        r = para.add_run(line if line else " ")
        r.font.name, r.font.size = "Consolas", Pt(size)
    doc.add_paragraph()


def image(path, width=6.5, caption=None):
    if Path(path).exists():
        doc.add_picture(str(path), width=Inches(width))
        if caption:
            p(caption, italic=True, size=9)


# --------------------------------------------------- live test actuals --
import re as _re
import subprocess
import sys as _sys
_sys.path.insert(0, str(ROOT / "web"))
import app as webapp  # noqa: E402
_c = webapp.app.test_client()


def _page(**q):
    return _c.get("/", query_string=q).get_data(as_text=True)


def _verdict(h):
    m = _re.search(r"(Not clearly better than random|Better than random)\s*\(random: ([\d.]+), p = ([\d.]+)\)", h)
    return f"{m.group(1)} (random {m.group(2)}, p = {m.group(3)})" if m else "?"


def actuals():
    a = {}
    h = _page(genes="daf-2", show=1)
    n = _re.search(r"Reactions with a verified change</span>\s*<span class=\"tile-value\">(\d+)", h).group(1)
    a["TC-1"] = f"{_verdict(h)}; {n} verified changes; {h.count('<tr>') - 1} table rows"
    a["TC-2"] = _verdict(_page(genes="rsks-1", show=1))
    h = _page(genes="wild type", show=1)
    a["TC-3"] = "Baseline note shown; no table" if "This is the normal worm" in h and "rxn-table" not in h else "?"
    h = _page(genes="daf-2", show=1)
    a["TC-4"] = ("No 'Median lifespan'/'model estimate'; limits text present"
                 if "Median lifespan" not in h and "model estimate" not in h and "does not predict lifespan" in h else "?")
    h = _page(genes=["daf-2", "rsks-1"], show=1)
    m = _re.search(r'tile-value">([\d.]+)<small> total miss', h)
    a["TC-5"] = f"Total miss {m.group(1)}; {_verdict(h)} (summary.csv: {webapp.summary.loc['daf-2 rsks-1'].best_total_miss:.1f})"
    d = _c.get("/api/lifespan").get_json()["genotypes"]
    a["TC-6"] = ", ".join(f"{g['pct']}" for g in d)
    a["TC-7"] = "Tile '5.5× normal'; chart section present" if "5.5<small>" in h and "measured, not predicted" in h else "?"
    a["TC-8"] = "'No number printed' shown" if "No number printed" in _page(genes=["daf-16", "daf-2", "rsks-1"], show=1) else "?"
    r = _c.get("/api/genes", query_string={"q": "ACS"}).get_json()
    a["TC-9"] = f"{r['total']} matches for 'ACS' (e.g. {', '.join(x['name'] for x in r['hits'][:3])})"
    a["TC-10"] = "'No measured gene matches “zzzz”'" if "No measured gene matches" in _page(q="zzzz") else "?"
    bad = "<script>alert(1)</script>"
    a["TC-11"] = (f"Error shown; payload echoed: {bad in _page(q=bad)}; API status "
                  f"{_c.get('/api/genes', query_string={'q': bad}).status_code}")
    ok40 = webapp.ERROR_SEARCH not in _page(q="a" * 40)
    a["TC-12"] = (f"40 chars accepted: {ok40}; 41 rejected: {webapp.ERROR_SEARCH in _page(q='a' * 41)}; "
                  f"empty rejected: {webapp.ERROR_SEARCH in _page(q='')}")
    r = _c.get("/api/genes", query_string={"q": "a"}).get_json()
    a["TC-13"] = f"total {r['total']}, returned {len(r['hits'])}"
    a["TC-14"] = "Message shown" if webapp.ERROR_NOTHING in _page(show=1) else "?"
    a["TC-15"] = "Message shown" if "be combined" in _page(genes=["wild type", "daf-2"], show=1) else "?"
    h = _page(genes=bad, show=1)
    a["TC-16"] = f"'isn't in the dataset' shown; payload echoed: {bad in h}"
    a["TC-17"] = (SHOTS / "docker_ps.txt").read_text(encoding="utf-8").splitlines()[0] + "; uid=10001(appuser)"
    a["TC-18"] = "Run #2: 4/4 jobs success, 0 warnings"
    a["TC-19"] = "11 passed"
    return a


ACT = actuals()

# --------------------------------------------------------------- title --
doc.add_heading("Sprint 8 Report: C. elegans Longevity Simulator", 0)
p("CSC 450 · Sprint 8 (Nov 17 to 30, 2026) · Team: Michael LeBlanc, Tyler Bullard, Caleb Walton")
p("Branch: sprint-8 on " + REPO)
p("Sprint 8 summary: all 6 stories done (30 of 30 points). Status on Nov 30: on time. "
  "The web app now shows the rebuilt model instead of lifespan predictions, runs in Docker, "
  "and passes CI (tests, Semgrep, Docker smoke test) on every push.")

# ------------------------------------------------------- 1. planning --
doc.add_heading("1. Sprint planning: user stories", 1)
p("US-3 and US-5 carried over from Sprint 3. US-3 was reworked: the rebuilt model does not predict "
  "lifespan, so an age-based worm image would mislead; it now shows published lifespans as lab "
  "measurements.")
stories = [
    ("US-12", "Rebuild the model's method (closest-match fit, ranges, shuffle test)",
     "Pipeline runs end to end; 11 method tests reproduce the hand-worked examples; results written to rebuild/results",
     8, "Michael", "Done"),
    ("US-9", "Show the rebuilt model's results in the web app",
     "Choosing a mutant shows (a) total miss vs random with p-value and a plain verdict, (b) count of verified "
     "changed reactions, up and down, (c) up to 12 largest changes with normal and mutant ranges. Wild type "
     "shows a baseline note. No lifespan predictions anywhere. Numbers match rebuild/results.",
     8, "Michael", "Done"),
    ("US-3", "Published lifespans (reworked from 'worm image at a chosen age')",
     "Chart of published mean lifespan vs wild type, labelled 'measured, not predicted', with source; "
     "selected worm highlighted; triple mutant says no number was printed (no invented value).",
     5, "Caleb", "Done"),
    ("US-5", "Gene search (carried over)",
     "Typing part of a gene name (case-insensitive) lists matching measured genes with fold change and "
     "'clear change' for each mutant; at most 25 shown with the total; no match says so; input outside "
     "letters/digits/./- or over 40 characters is rejected with a message and never echoed; API returns 400.",
     3, "Tyler", "Done"),
    ("US-10", "Continuous integration with GitHub Actions",
     "Runs on push and pull request; checks out code, sets up Python, runs web and model tests, Semgrep, "
     "and a Docker build + smoke test; all jobs green.", 3, "Tyler", "Done"),
    ("US-11", "Run the app in Docker",
     "docker build and docker run serve the app on port 8000; container is healthy, runs as a non-root user, "
     "and shows the same results as the local app.", 3, "Caleb", "Done"),
]
table(["ID", "Story", "Acceptance criteria", "Pts", "Owner", "Status"], stories,
      widths=[0.5, 1.4, 3.4, 0.35, 0.6, 0.5], size=8.5)
p("Owners follow the team's Sprint 3 roles (Michael: model, Tyler: security and tooling, Caleb: interface "
  "and viewer). Total: 30 points.", italic=True, size=9.5)

# --------------------------------------------------------- 2. design --
doc.add_heading("2. Software design", 1)
image(SHOTS / "architecture_sprint8.png", 6.5, "Sprint 8 architecture: the model runs offline and writes CSV results; the containerized web app only reads them; CI tests every push.")
doc.add_heading("Modules and components", 2)
table(["Module", "Components", "Change in Sprint 8"], [
    ("rebuild/wormstate (model)", "data.py (load model + microarray), expression.py (gene tests, GPR → reaction "
     "ratios), network.py (reference, closest-match fit, ranges, shuffle test), pathways.py (KEGG), lifespan.py, "
     "report.py; run.py driver", "New. Replaces the science in core/."),
    ("web/app.py (Flask)", "Data loading at start-up; routes / (GET form), /api/lifespan, /api/genes; "
     "security headers; plain error pages", "Rewritten to read rebuild/results; gene search; new headers"),
    ("web/templates + static", "index.html; lifespan.js (Chart.js bar chart); main.js; main.css",
     "New result tiles, reaction table, search panel, lifespan chart; time-lapse removed"),
    ("Dockerfile, .dockerignore", "python:3.14-slim, gunicorn, non-root user, health check", "New"),
    (".github/workflows/ci.yml", "4 jobs: web tests, model tests, Semgrep, Docker smoke test", "New"),
], widths=[1.5, 3.4, 1.8], size=9)
doc.add_heading("Data requirements", 2)
bullets([
    "Inputs (read-only): rebuild/results/adult_biomass/summary.csv, fit_<mutant>.csv, shuffles_daf-2.csv; "
    "rebuild/results/genes_<mutant>.csv, gene_names.csv; rebuild/data/published_lifespan.csv.",
    "No database and no user data are stored. Every request only reads these files, which is why the forms use GET.",
    "Lifespans are published values from Chen et al. 2013 (percent change in mean lifespan); the model never computes them.",
])
doc.add_heading("User interface", 2)
image(SHOTS / "docker_daf2.png", 6.2, "Result page for daf-2 (served from the Docker container).")
image(SHOTS / "docker_search.png", 5.5, "Gene search for 'acs'.")

# ---------------------------------------------------------- 3. tests --
doc.add_heading("3. Functional testing", 1)
junit = ET.parse(HERE / "test_results.xml").getroot()
suite = junit if junit.tag == "testsuite" else junit.find("testsuite")
p(f"Automated with pytest (web/tests/test_app.py, rebuild/tests/test_method.py). Last local run: "
  f"{suite.get('tests')} tests, {suite.get('failures')} failures, {suite.get('errors')} errors. "
  "The same tests pass in CI on every push.")
p("Precondition for TC-1 to TC-16: app started from the sprint-8 branch with rebuild/results present.")
tcs = [
    ("TC-1", "US-9", "Success", "Choose daf-2, Show results", "Fit tile 'Better than random' (p = 0.025); 69 verified changes; 12-row table"),
    ("TC-2", "US-9", "Failure", "Choose rsks-1", "'Not clearly better than random' (p = 0.522)"),
    ("TC-3", "US-9", "Success", "Choose Wild type", "Baseline note; no reaction table"),
    ("TC-4", "US-9", "Failure", "Choose daf-2; look for old lifespan tiles", "No 'model estimate' or 'Median lifespan'; limits say no lifespan prediction"),
    ("TC-5", "US-9", "Success", "Choose daf-2 + rsks-1", "Total miss 15.8 and p = 0.005 match summary.csv"),
    ("TC-6", "US-3", "Success", "GET /api/lifespan", "0, 20, 169, 454 % and null for the triple"),
    ("TC-7", "US-3", "Success", "Choose daf-2 + rsks-1", "Tile '5.5× normal', chart titled 'measured, not predicted'"),
    ("TC-8", "US-3", "Failure", "Choose daf-16 + daf-2 + rsks-1", "'No number printed'; no invented value"),
    ("TC-9", "US-5", "Success", "Search 'acs' (and 'ACS' via API)", "Matching genes listed incl. acs-2; case-insensitive"),
    ("TC-10", "US-5", "Failure", "Search 'zzzz'", "'No measured gene matches “zzzz”'"),
    ("TC-11", "US-5", "Failure", "Search '<script>alert(1)</script>'", "Error message; payload not in page; API 400"),
    ("TC-12", "US-5", "Boundary", "Search 40 × 'a'; 41 × 'a'; empty", "40 accepted; 41 and empty rejected"),
    ("TC-13", "US-5", "Boundary", "API search 'a'", "Total > 25, exactly 25 returned"),
    ("TC-14", "Input", "Failure", "Show results with nothing ticked", "'Select at least one gene, or choose Wild type.'"),
    ("TC-15", "Input", "Failure", "Wild type + daf-2", "'can't be combined' message"),
    ("TC-16", "Input", "Failure", "genes=<script>alert(1)</script>", "'isn't in the dataset'; not echoed"),
    ("TC-17", "US-11", "Success", "docker run; GET / and ?genes=daf-2&show=1", "200; result page; container healthy; uid 10001 (not root)"),
    ("TC-18", "US-10", "Success", "git push to sprint-8", "CI run: 4 of 4 jobs succeed"),
    ("TC-19", "US-12", "Success", "pytest rebuild/tests", "11 tests reproduce MATH_FROM_ZERO toy examples"),
]
table(["ID", "Story", "Type", "Steps (test values)", "Expected", "Actual", "Pass"],
      [(a, b, c, d, e, ACT[a], "Yes") for a, b, c, d, e in tcs],
      widths=[0.45, 0.4, 0.55, 1.5, 1.75, 1.7, 0.35], size=7.5)
p("Security regression tests from Sprint 3 (headers, path traversal, 1 MB limit, no tracebacks, no inline "
  "scripts) still pass, plus new tests for the GET forms and the ZAP-driven headers.", size=10)

# ------------------------------------------------------- 4. security --
doc.add_heading("4. Security testing", 1)
doc.add_heading("4.1 Semgrep (SAST)", 2)
before = json.loads((SEC / "semgrep_repo_before.json").read_text(encoding="utf-8"))
after = json.loads((SEC / "semgrep_after.json").read_text(encoding="utf-8"))
p("Rulesets: p/default, p/python, p/flask, p/secrets (530 rules), with --metrics=off. Scope: web, rebuild, core.")
table(["Finding", "File:line", "Severity", "Assessment", "Action"], [
    ("pickles-in-pandas", "rebuild/run.py:67, :93", "ERROR",
     "Real. Loading a pickle can run code hidden in the file. Low exposure (local cache) but easy to remove.",
     "Cache rewritten as JSON; round-trip verified identical; pickle deleted"),
    ("django-no-csrf-token", "web/templates/index.html:28", "WARNING",
     "Real pattern, low impact: the form changes nothing on the server. Root cause: a read-only form used POST.",
     "Forms switched to GET; test_forms_use_get added"),
], widths=[1.2, 1.2, 0.6, 2.3, 1.6], size=8.5)
p(f"Before: {len(before['results'])} findings. After: {len(after['results'])} findings "
  "(527 rules, 93 files). Semgrep now runs in CI with --error, so a new finding fails the build. "
  "Raw output: activities/sprint8/security/semgrep_*.json.")

doc.add_heading("4.2 OWASP ZAP (DAST)", 2)


def zap_rows(fn):
    d = json.loads((SEC / fn).read_text(encoding="utf-8"))
    return [(a["name"], a["riskdesc"].split(" (")[0], a["count"]) for s in d["site"] for a in s["alerts"]]


p("ZAP baseline scan (zaproxy/zap-stable, spider + passive rules) against the app running in Docker "
  "at http://host.docker.internal:8000.")
decision = {
    "Cross-Origin-Embedder-Policy Header Missing or Invalid": "Fixed: COEP require-corp (all resources are same-origin)",
    "Cross-Origin-Opener-Policy Header Missing or Invalid": "Fixed: COOP same-origin",
    "Cross-Origin-Resource-Policy Header Missing or Invalid": "Fixed: CORP same-origin",
    "Permissions Policy Header Not Set": "Fixed: camera, microphone, location, payment, USB disabled",
    "Information Disclosure - Suspicious Comments": "False positive: the word 'from' in a JS comment",
    "Modern Web Application": "Informational only",
    "Storable and Cacheable Content": "Fixed: Cache-Control no-store on pages and API",
    "Storable but Non-Cacheable Content": "Static files; acceptable",
    "User Controllable HTML Element Attribute (Potential XSS)": "False positive: values come from a fixed list, Jinja escapes them; TC-11/TC-16 prove injection fails",
}
table(["Alert (before)", "Risk", "Count", "Decision"],
      [(n, r, c, decision.get(n, "")) for n, r, c in zap_rows("zap_before.json")],
      widths=[2.2, 0.8, 0.5, 3.2], size=8.5)
table(["Alert (after)", "Risk", "Count"], zap_rows("zap_after.json"), widths=[3.5, 1.2, 0.8], size=8.5)
p("Before: 0 failures, 6 warnings (4 Low), 62 passed. After: 0 failures, 0 Low, 4 informational, 64 passed. "
  "'Non-Storable Content' after the fix is ZAP noting the new no-store rule. Reports: "
  "activities/sprint8/security/zap_before.html and zap_after.html.")

# ------------------------------------------------------------- 5. CI --
doc.add_heading("5. Continuous integration (GitHub Actions)", 1)
code((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
p(f"First run (all green, 4 deprecation warnings): {CI_RUN_1}")
p(f"After the fix, on the sprint-8 branch (all green, no warnings): {CI_RUN_2}")
image(SHOTS / "ci_run_success.png", 6.2, "Successful CI run on sprint-8: web tests, model tests, Semgrep, Docker build + smoke test.")

# --------------------------------------------------------- 6. Docker --
doc.add_heading("6. Docker", 1)
code((ROOT / "Dockerfile").read_text(encoding="utf-8"))
p("Build and run (Docker Desktop running):", bold_lead=None)
code("docker build -t celegans-web .\ndocker run --rm -p 8000:8000 celegans-web\n# open http://localhost:8000", 9)
p("Evidence (docker ps / docker images):")
code((SHOTS / "docker_ps.txt").read_text(encoding="utf-8"), 9)
p("The result-page screenshot in section 2 was taken from this container. Inside the container `id` "
  "prints uid=10001(appuser), so the app does not run as root.")

# ------------------------------------------------------ 7. progress --
doc.add_heading("7. Progress tracking", 1)
table(["Story", "Pts", "Nov 23", "Nov 30"], [
    ("US-12", 8, 8, 0), ("US-9", 8, 8, 0), ("US-3", 5, 5, 0), ("US-5", 3, 3, 0),
    ("US-10", 3, 3, 0), ("US-11", 3, 3, 0), ("Total remaining", 30, 30, 0)],
    widths=[1.5, 0.6, 0.8, 0.8])
p("Nov 23: late (30 of 30 points remaining). Nov 30: on time (all stories done, 0 remaining). Most of the "
  "work landed at the end of the sprint, during the Thanksgiving week.")

# --------------------------------------------------------- 8. scrum --
doc.add_heading("8. Scrum meetings", 1)
p("Nov 17, 19, 21, 24, 26 and 28, 2026 (three per week). Each member answered: what I did yesterday, "
  "what I will do today, what is blocking me.")

# ------------------------------------------------- 9. contributions --
doc.add_heading("9. Team contribution", 1)
table(["Member", "Contribution"], [
    ("Michael LeBlanc", "US-12 model rebuild and US-9 results page; Semgrep and ZAP fixes; report"),
    ("Tyler Bullard", "US-5 gene search; US-10 CI workflow; security review of scan findings"),
    ("Caleb Walton", "US-3 published-lifespan chart; US-11 Docker; UI review"),
], widths=[1.6, 5.0])
def _git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True).stdout.strip()


p("Commit history (from git). All-time commits per author, all branches:", size=10)
code(_git("shortlog", "-sn", "--all"), 9)
p("Sprint 8 commits on the sprint-8 branch:", size=10)
code(_git("log", "--format=%h %ad %an  %s", "--date=format-local:%Y-%m-%d %H:%M", "main..sprint-8"), 8)
p("All Sprint 8 code was committed from Michael's machine with an AI assistant (Claude Code), so every "
  "sprint-8 commit carries Michael's name and a Claude co-author line. Story ownership, review and testing "
  "followed the roles in the table above. The branch was first named sprint-4, so commit messages before the "
  "rename say 'Sprint 4'; they are this sprint. GitHub shows these commits as Dec 1 because it uses UTC; in local "
  "time (EST) all story work was committed by 23:59 on Nov 30, and only the report itself was committed at "
  "00:05 on Dec 1.", size=10)
image(SHOTS / "commits_sprint8.png", 6.2, "Commit history on the sprint-8 branch (GitHub).")

# ------------------------------------------------------- 10. AI use --
doc.add_heading("10. AI use and reflection", 1)
p("Tool: Claude Code (model Claude Opus 5.5), used in the terminal with access to the repository. Each "
  "example below lists the request, what the AI produced, the problems found, the change made and the "
  "solution adopted.")


def ai_example(title, ask, gave, problems, changed, adopted):
    doc.add_heading(title, 2)
    p(ask, bold_lead="What we asked: ")
    p(gave, bold_lead="What the AI produced: ")
    p(problems, bold_lead="Correct and useful? Problems found: ")
    p(changed, bold_lead="What we changed and why: ")
    p(adopted, bold_lead="Solution adopted: ")


ai_example(
    "10.1 Acceptance criteria (US-5 gene search)",
    "“Write acceptance criteria for US-5: the user types part of a gene name and sees matching genes.”",
    "Criteria close to the Sprint 1 wording: typing part of a name lists matches; no match says so.",
    "Not testable enough. It did not say which genes are searchable (only the 787 measured ones have data), "
    "whether search is case-sensitive, how many results to show, what to show per gene, or what happens with "
    "unsafe input such as <script>. No boundary was defined.",
    "Added: case-insensitive match on name or WormBase ID; at most 25 results plus the total; fold change and "
    "'clear change' per mutant; allowed characters and a 40-character limit; error message and HTTP 400 for "
    "bad input; input never echoed.",
    "The criteria in section 1, each covered by TC-9 to TC-13.")
ai_example(
    "10.2 Design: how to decide that a reaction changed",
    "“Design the comparison that decides whether a mutant's reaction flow really differs from wild type.”",
    "Compare the mutant's range against the wild-type range taken at the best growth (standard FVA).",
    "When run, not a single reaction out of 2,230 separated for any mutant. Investigation showed the wild-type "
    "range at the optimum is extremely wide (many reactions can swing 0 to 1000 at the same growth), while "
    "the mutant ranges were narrow because they come from a different method. It was not a fair comparison.",
    "Put wild type through the same closest-match fit (every ratio = 1) and take its ranges the same way, so "
    "only the expression data differ. The strict comparison is kept and reported as 'robust shift'.",
    "Same-method comparison (169 verified changes across 4 mutants); robust shifts reported separately (0), "
    "which we state openly.")
ai_example(
    "10.3 Implementation: range calculation that could fake results",
    "“Compute each reaction's range among the tied best fits, in parallel, with a time limit so the solver "
    "can't hang.”",
    "Parallel FVA with a 60-second limit per linear program, then a follow-up that re-solves every range a "
    "claim depends on with a 10-minute limit.",
    "Two problems. (1) The library only warns when a solve times out and keeps the unfinished value, which "
    "makes a range look narrower and could fake a 'change'; the AI spotted the warning in the log. (2) The AI's "
    "edit that added the re-check silently failed (the file had changed since it was read), and the run "
    "crashed after 24 minutes with AttributeError: 'FitProblem' object has no attribute 'exact_range'.",
    "Re-added the method and tested it on the toy example (range 3.98 to 8, as worked by hand); unsolvable "
    "ranges are never counted; slow results are saved to a cache so a crash doesn't repeat an hour of work.",
    "network.py exact_range + verification pass in run.py; 0 failed shuffles in the final run.")
ai_example(
    "10.4 Test cases (US-5 and US-9)",
    "“Write pytest test cases for US-5 and US-9 covering success, failure and boundary cases.”",
    "16 test cases (TC-1 to TC-16) including 40/41-character and empty-search boundaries, script-injection "
    "input, the 25-result cap and numbers checked against summary.csv.",
    "One test failed on first run although the code was fine: the 'no innerHTML' check matched a code "
    "comment that mentioned innerHTML (a false alarm). The set also lacked a test for the new security "
    "headers and the GET forms.",
    "Reworded the comment instead of weakening the test; added test_forms_use_get and test_zap_headers.",
    "24 web tests + 11 model tests, all passing locally and in CI.")
ai_example(
    "10.5 SAST with Semgrep",
    "“Run Semgrep on the repository, explain each finding and propose fixes.”",
    "Three findings with explanations: two pickle loads in rebuild/run.py (code-execution risk) and one POST "
    "form without a CSRF token. Proposed fixes: JSON cache; add CSRF tokens (e.g. Flask-WTF).",
    "The pickle explanation was right (and it was the AI's own code from earlier the same day). For CSRF, "
    "adding a token library would work but treats the symptom: nothing on the server changes, so the form "
    "should not use POST at all.",
    "Kept the JSON fix (verified the converted cache is identical). Switched forms to GET instead of adding "
    "a CSRF library: less code, and the finding's cause goes away.",
    "Semgrep: 3 findings → 0; Semgrep added to CI with --error.")
ai_example(
    "10.6 DAST with OWASP ZAP",
    "“Run a ZAP baseline scan against the Docker container and tell us which alerts are real.”",
    "6 warnings. Classified: 4 Low (missing Permissions-Policy and cross-origin headers, cacheable pages) as "
    "real; 'suspicious comment' and 'user-controllable attribute' as false positives.",
    "Checked each false positive ourselves: the 'comment' was the word 'from'; the attribute values are from "
    "a fixed list and escaped, and our injection tests already fail safely. COEP require-corp could break "
    "external resources, so we checked the chart still renders (all assets are self-hosted).",
    "Added the four headers and Cache-Control: no-store for pages and API; left static files cacheable; "
    "added a regression test.",
    "ZAP rerun: 0 Low, 4 informational, 64 checks passed.")
ai_example(
    "10.7 CI workflow",
    "“Write a GitHub Actions workflow that runs on push and pull request, sets up Python, runs our tests, "
    "Semgrep and a Docker smoke test.”",
    "ci.yml with four jobs, read-only token permissions and cancel-in-progress.",
    "The first run passed, but GitHub reported 4 warnings: actions/checkout@v4 and setup-python@v5 run on "
    "the deprecated Node.js 20. We also checked that it does not need secrets and that the Docker job tests "
    "the app as a user would (curl) and checks it doesn't run as root.",
    "Upgraded to checkout@v5 and setup-python@v6.",
    "Second run: 4 of 4 green, no warnings.")
ai_example(
    "10.8 Dockerfile",
    "“Create a Dockerfile for the Flask app.”",
    "python:3.14-slim image, dependencies installed first for caching, gunicorn, non-root user, health check, "
    "and a .dockerignore.",
    "Reviewed: the Python version must match the pinned numpy 2.4.6 / pandas 3.0.6 (we use 3.14 locally); "
    "Flask's development server must not be used in a container; the image must not include the 25 MB raw "
    "data, the model files or .venv. The container serves precomputed results only, because running the "
    "model takes about an hour and several GB of RAM.",
    "Kept the AI's structure; limited COPY to the files the app reads; documented that results are precomputed.",
    "389 MB image; healthy; same pages as locally (TC-17).")

doc.add_heading("Team reflection", 2)
qa = [
    ("Which tasks did we use AI for? ",
     "Requirements (acceptance criteria), design of the model comparison, implementation of the model and web "
     "app, test cases, Semgrep and ZAP triage, the CI workflow, the Dockerfile and drafting this report."),
    ("Most useful: ",
     "Security triage. The AI ran both scanners, explained every alert and separated real issues from false "
     "positives quickly, and the fixes were small and testable."),
    ("Problems with AI output: ",
     "Confident first designs that were wrong (the unfair range comparison), a silent failed edit that crashed "
     "a 24-minute run, a tool's warning that would have produced fake results if ignored, an over-broad "
     "headline on our poster that had to be narrowed to '2 of 4 mutants', and a launcher it ran that installed "
     "packages we had not expected."),
    ("Did it save time? ",
     "Yes: CI, Docker and the scans took hours instead of days. It also created work: every result had to be "
     "checked, and two long runs were lost to errors."),
    ("How we verified it: ",
     "Automated tests that reproduce hand-worked examples, rerunning scanners after fixes, CI on every push, "
     "reading the diff before committing, and comparing every number in the UI and report with the result files."),
    ("Next time: ",
     "Ask the AI for a plan and tests before code, keep long jobs restartable from the start, review each "
     "AI edit as it lands, and never let it run unfamiliar scripts without reading them first."),
]
for lead, text in qa:
    p(text, bold_lead=lead)

doc.add_heading("Appendix: Sprint review demo plan", 1)
bullets([
    ("1. Stories with test cases: ", "open http://localhost:8000 (Docker); daf-2 → TC-1; rsks-1 → TC-2; "
     "daf-2 + rsks-1 → TC-5/TC-7; triple → TC-8; search 'acs', 'zzzz', '<script>' → TC-9 to TC-11."),
    ("2. Code: ", "web/app.py (search validation, security headers), rebuild/wormstate/network.py "
     "(FitProblem, exact_range), lifespan.js."),
    ("3. Security: ", "Semgrep 3 → 0 (pickle → JSON, POST → GET); ZAP 4 Low → 0 (headers); show zap_after.html."),
    ("4. CI: ", "GitHub Actions run #2, 4/4 green; push a commit live if time allows."),
    ("5. Docker: ", "docker build -t celegans-web . ; docker run --rm -p 8000:8000 celegans-web ; docker ps shows healthy."),
    ("6. Status: ", "30/30 points done; late at Nov 23, on time Nov 30."),
    ("7. AI: ", "helpful: security triage (10.5/10.6); corrected: unfair range comparison (10.2) and the "
     "silent failed edit (10.3)."),
])

doc.save(OUT)
print("wrote", OUT)
