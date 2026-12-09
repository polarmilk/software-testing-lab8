#!/usr/bin/env python3
"""
Builds the one-page test dashboard shown at the top of every pipeline run.

Usage:  test_dashboard.py <results-dir> <backend-pom>   (markdown -> stdout)

<results-dir> holds the downloaded workflow artifacts, one folder per
artifact (backend-unit-results, frontend-unit-results, e2e-results,
backend-coverage-report, frontend-coverage-report, e2e-screenshots).
Job results come from environment variables set by the workflow.
"""
import csv
import glob
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

RESULTS = sys.argv[1] if len(sys.argv) > 1 else "results"
POM = sys.argv[2] if len(sys.argv) > 2 else "backend/pom.xml"
env = os.environ.get

ICON = {"success": "✅", "failure": "❌", "cancelled": "🚫", "skipped": "⏭️"}
WORD = {"success": "Passed", "failure": "**FAILED**", "cancelled": "Cancelled", "skipped": "Not run"}


# ---------------------------------------------------------------- JUnit XML --
def read_junit(pattern):
    """Return totals and a list of failures from JUnit XML files (Surefire or Vitest)."""
    totals = {"tests": 0, "failed": 0, "skipped": 0, "time": 0.0}
    failures = []
    files = sorted(glob.glob(os.path.join(RESULTS, pattern)))
    if not files:
        return None, []
    for path in files:
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError:
            continue
        suites = [root] if root.tag == "testsuite" else root.iter("testsuite")
        for suite in suites:
            for case in suite.iter("testcase"):
                totals["tests"] += 1
                totals["time"] += float(case.get("time") or 0)
                problem = case.find("failure")
                if problem is None:
                    problem = case.find("error")
                if case.find("skipped") is not None:
                    totals["skipped"] += 1
                elif problem is not None:
                    totals["failed"] += 1
                    detail = (problem.text or "").strip()
                    failures.append({
                        "where": case.get("classname") or suite.get("name") or "",
                        "test": case.get("name") or "",
                        "message": (problem.get("message") or detail.splitlines()[0:1] or ["(no message)"]),
                        "type": problem.get("type") or problem.tag,
                        "detail": detail,
                    })
    for f in failures:
        if isinstance(f["message"], list):
            f["message"] = f["message"][0] if f["message"] else "(no message)"
    return totals, failures


# ------------------------------------------------------------------ Coverage --
def jacoco_threshold():
    """Read counter and minimum from the 'check-line-coverage' execution in pom.xml."""
    try:
        pom = open(POM, encoding="utf-8").read()
    except OSError:
        return None, None
    pom = re.sub(r"<!--.*?-->", "", pom, flags=re.S)
    block = re.search(r"<id>check-line-coverage</id>(.*?)</execution>", pom, re.S)
    if not block:
        return None, None
    counter = re.search(r"<counter>\s*(\w+)\s*</counter>", block.group(1))
    minimum = re.search(r"<minimum>\s*([\d.]+)\s*</minimum>", block.group(1))
    return (counter.group(1) if counter else "LINE",
            float(minimum.group(1)) if minimum else None)


def jacoco_coverage():
    path = os.path.join(RESULTS, "backend-coverage-report", "jacoco.csv")
    if not os.path.exists(path):
        return None, []
    totals = {}
    classes = []
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            for c in ("INSTRUCTION", "BRANCH", "LINE", "METHOD"):
                m, cov = int(row[f"{c}_MISSED"]), int(row[f"{c}_COVERED"])
                t = totals.setdefault(c, [0, 0])
                t[0] += m
                t[1] += cov
            classes.append(row)
    pct = {c: (cov / (m + cov) * 100 if m + cov else 100.0) for c, (m, cov) in totals.items()}
    return pct, classes


def vitest_coverage():
    path = os.path.join(RESULTS, "frontend-coverage-report", "coverage-summary.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        total = json.load(fh).get("total", {})
    return {k: total[k]["pct"] for k in ("statements", "branches", "functions", "lines") if k in total}


def bar(pct, width=10):
    filled = round(pct / 100 * width)
    return "█" * filled + "░" * (width - filled)


# --------------------------------------------------------------------- Main --
def main():
    out = []
    w = out.append

    results = {
        "backend": env("BACKEND_RESULT", "skipped"),
        "coverage": env("COVERAGE_RESULT", "skipped"),
        "frontend": env("FRONTEND_RESULT", "skipped"),
        "e2e": env("E2E_RESULT", "skipped"),
    }
    backend, backend_fail = read_junit("backend-unit-results/TEST-*.xml")
    frontend, frontend_fail = read_junit("frontend-unit-results/*.xml")
    e2e, e2e_fail = read_junit("e2e-results/TEST-*.xml")
    jpct, jclasses = jacoco_coverage()
    counter, minimum = jacoco_threshold()
    vcov = vitest_coverage()

    event = env("GITHUB_EVENT_NAME", "")
    ref = env("GITHUB_REF_NAME", "")
    default_branch = env("DEFAULT_BRANCH", "main")
    full_run = event in ("pull_request", "schedule", "workflow_dispatch") or (
        event == "push" and ref == default_branch)
    tier = "Full run (unit + coverage + E2E)" if full_run else "Fast run (unit + coverage; E2E runs on PRs, the default branch and nightly)"

    failed_stages = [k for k, v in results.items() if v == "failure"]
    if failed_stages:
        w(f"# ❌ Pipeline failed: {len(failed_stages)} stage(s) need attention")
    elif "cancelled" in results.values():
        w("# 🚫 Pipeline cancelled")
    else:
        w("# ✅ All tests passed")
    sha = env("GITHUB_SHA", "")[:7]
    w(f"**Trigger:** `{event}` on `{ref}` by {env('GITHUB_ACTOR', '?')} · **Commit:** `{sha}` · **Cadence:** {tier}\n")

    # Stage table ------------------------------------------------------------
    def counts(t):
        if not t:
            return "", "", "", ""
        passed = t["tests"] - t["failed"] - t["skipped"]
        return str(passed), str(t["failed"]), str(t["skipped"]), f"{t['time']:.1f}s"

    def build_note(key, t):
        if results[key] == "failure" and not t:
            return "Build failed before any tests ran (e.g. a compile or startup error). Open this job's log."
        return ""

    def e2e_note():
        if results["e2e"] != "skipped":
            return ""
        if "failure" in (results["backend"], results["frontend"]):
            return "Skipped because unit tests failed. Fix those first."
        return "Not scheduled for this trigger (see Cadence in README)."

    cov_note = ""
    if jpct and counter:
        key = counter.upper()
        actual = jpct.get(key)
        if actual is not None and minimum is not None:
            cov_note = f"{key.title()} coverage **{actual:.1f}%** (minimum {minimum * 100:.0f}%)"

    w("| Stage | Status | ✅ Passed | ❌ Failed | ⏭️ Skipped | Time | Notes |")
    w("|---|---|---:|---:|---:|---:|---|")
    rows = [
        ("1 · Backend unit tests (JUnit/Mockito)", "backend", backend, build_note("backend", backend)),
        ("2 · Backend coverage gate (JaCoCo)", "coverage", None, cov_note),
        ("3 · Frontend unit tests (Vitest)", "frontend", frontend, build_note("frontend", frontend)),
        ("4 · End-to-end UI tests (Selenium)", "e2e", e2e, e2e_note() or build_note("e2e", e2e)),
    ]
    for name, key, t, note in rows:
        r = results[key]
        p, f, s, tm = counts(t)
        w(f"| {name} | {ICON.get(r, '❔')} {WORD.get(r, r)} | {p} | {f} | {s} | {tm} | {note} |")
    w("| API tests (Postman/RestAssured) | ➖ Not in project | | | | | The project has no API tests; per the instructor, none were to be added. |")
    w("")

    # Failures ---------------------------------------------------------------
    all_fail = [("Backend unit", f) for f in backend_fail] + \
               [("Frontend unit", f) for f in frontend_fail] + \
               [("End-to-end", f) for f in e2e_fail]
    if all_fail:
        w(f"## ❌ Failing tests ({len(all_fail)})")
        w("| Stage | Test | Where | Error |")
        w("|---|---|---|---|")
        for stage, f in all_fail:
            msg = f["message"].replace("|", "\\|").replace("\n", " ")
            if len(msg) > 160:
                msg = msg[:157] + "..."
            w(f"| {stage} | **{f['test']}** | `{f['where']}` | {msg} |")
        w("")
        w("<details><summary>Stack traces</summary>\n")
        for stage, f in all_fail:
            w(f"**{stage} › {f['where']} › {f['test']}**")
            w("```")
            w("\n".join(f["detail"].splitlines()[:25]) or f["message"])
            w("```")
        w("</details>\n")
        w("Failing tests are also marked on the source line in the *Annotations* list above, and each job's own summary below has the full report.\n")
    elif results["coverage"] == "failure":
        w("## ❌ Coverage below threshold")
        w("All tests passed, but backend coverage is under the minimum set in `backend/pom.xml`. "
          "The classes with the most missed branches are listed below.\n")

    # Coverage ---------------------------------------------------------------
    if jpct or vcov:
        w("## 📊 Coverage")
    if jpct:
        w("**Backend (JaCoCo)**\n")
        w("| Counter | Coverage | |")
        w("|---|---:|---|")
        for c in ("LINE", "BRANCH", "METHOD", "INSTRUCTION"):
            if c in jpct:
                mark = " ← gate" if counter and c == counter.upper() else ""
                w(f"| {c.title()} | {jpct[c]:.1f}% | `{bar(jpct[c])}`{mark} |")
        worst = sorted(jclasses, key=lambda r: int(r["BRANCH_MISSED"]) + int(r["LINE_MISSED"]), reverse=True)
        worst = [r for r in worst if int(r["BRANCH_MISSED"]) + int(r["LINE_MISSED"]) > 0][:5]
        if worst:
            w("\n<details><summary>Least-covered backend classes</summary>\n")
            w("| Class | Missed lines | Missed branches |")
            w("|---|---:|---:|")
            for r in worst:
                w(f"| `{r['PACKAGE']}.{r['CLASS']}` | {r['LINE_MISSED']} | {r['BRANCH_MISSED']} |")
            w("</details>\n")
    if vcov:
        w("**Frontend (Vitest v8, report only, no gate)**\n")
        w("| Counter | Coverage | |")
        w("|---|---:|---|")
        for k, v in vcov.items():
            w(f"| {k.title()} | {v:.1f}% | `{bar(v)}` |")
        w("")

    # Where to look ----------------------------------------------------------
    w("## 📁 Reports to download")
    w(f"Under **Artifacts** at the bottom of [this run's page]({env('RUN_URL', '')}):")
    w("- `backend-coverage-report`, `frontend-coverage-report`: HTML coverage reports (open `index.html`)")
    w("- `*-results`: raw JUnit XML; `e2e-results` also has the container logs")
    w("- `e2e-screenshots`: Selenium screenshots, including the page at the moment a test failed")
    print("\n".join(out))


if __name__ == "__main__":
    main()
