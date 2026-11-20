"""Update everything from the latest CBN releases in one command.

    python scripts/run_pipeline.py            # download; rebuild only if any source changed
    python scripts/run_pipeline.py --force    # rebuild even if nothing changed (needed after editing data/raw/manual)
    python scripts/run_pipeline.py --commit   # also commit the updated data and dashboard to git
    python scripts/run_pipeline.py --no-publish  # skip updating the online dashboard

Steps
  1. Download every source (01_fetch_cbn.py) and compare file checksums with the previous run.
  2. If nothing changed (and no --force): stop.
  3. Clean, import the hand-compiled series (data/raw/manual), build the monthly panel, run the Python analysis, export dashboard files (02-05).
  4. Re-run the R replication and require Python and R to agree.
  5. Check that the paper's results (estimation window in config/pipeline.json) did not change.
  6. Rebuild the standalone dashboard (dashboard/Nigeria_Election_Macro_Monitor.html).
  7. List the files the online dashboard needs (scripts/publish_dashboard.py); upload them with /publish-dashboard.
  8. Write data/results/update_report.md and a log in logs/.
A change to a hand-compiled file in data/raw/manual/ also triggers a rebuild.

Exit code 0 = success or nothing new; 1 = a step failed (see the log).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT / "config" / "pipeline.json").read_text(encoding="utf-8"))
LOG_DIR = ROOT / "logs"
LOG_DIR.mkdir(exist_ok=True)
STAMP = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
LOG = LOG_DIR / f"pipeline_{STAMP}.log"
DOWNLOAD_LOG = ROOT / "data" / "raw" / "cbn" / "_download_log.csv"
PAPER_RESULTS = ["window_summary.csv", "table5_counterfactual.csv", "event_paths.csv"]
MANUAL_DIR = ROOT / "data" / "raw" / "manual"
MANUAL_FINGERPRINT = ROOT / "data" / "results" / "_manual_sources.sha"


def manual_fingerprint() -> str:
    h = hashlib.sha256()
    for f in sorted(MANUAL_DIR.glob("*")):
        if f.is_file():
            h.update(f.name.encode()); h.update(f.read_bytes())
    return h.hexdigest()[:16]


def say(msg: str) -> None:
    line = f"[{dt.datetime.now():%H:%M:%S}] {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def child_env() -> dict[str, str]:
    """Environment for every step. Started from PowerShell or Task Scheduler, R does not always look in the user's
    package folder (%LOCALAPPDATA%/R/win-library/<x.y>), where bsvars and bsvarSIGNs are installed, so it is passed
    explicitly. Git for Windows' tool folders are added to PATH for pdftotext (DMO reports)."""
    import os
    import re as _re
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    m = _re.search(r"R-(\d+\.\d+)", str(CFG.get("rscript", "")))
    lib = Path(os.environ.get("LOCALAPPDATA", "")) / "R" / "win-library" / (m.group(1) if m else "")
    if m and lib.is_dir():
        env["R_LIBS_USER"] = str(lib)
    extra = [p for p in (r"C:\Program Files\Git\ucrt64\bin", r"C:\Program Files\Git\mingw64\bin") if Path(p).is_dir()]
    env["PATH"] = os.pathsep.join([env.get("PATH", ""), *extra])
    return env


def run(label: str, cmd: list[str]) -> None:
    say(f"-> {label}")
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=child_env())
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(r.stdout + r.stderr + "\n")
    if r.returncode != 0:
        say(f"FAILED: {label} (exit {r.returncode}). Last lines:\n" + "\n".join((r.stdout + r.stderr).strip().splitlines()[-15:]))
        sys.exit(1)


def checksums() -> dict[str, str]:
    if not DOWNLOAD_LOG.exists():
        return {}
    with open(DOWNLOAD_LOG, encoding="utf-8") as f:
        return {r["file"]: r["sha256_16"] for r in csv.DictReader(f)}


def editions() -> dict[str, str]:
    with open(DOWNLOAD_LOG, encoding="utf-8") as f:
        return {r["file"]: r.get("edition", "") for r in csv.DictReader(f)}


def fingerprint(files: list[str]) -> str:
    h = hashlib.sha256()
    for name in files:
        p = ROOT / "data" / "results" / name
        if p.exists():
            df = pd.read_csv(p)
            h.update(df.round(3).to_csv(index=False).encode())
    return h.hexdigest()[:16]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="rebuild even if no source changed")
    ap.add_argument("--commit", action="store_true", help="git-commit updated data and dashboard")
    ap.add_argument("--no-publish", action="store_true", help="do not update the online dashboard")
    args = ap.parse_args()
    py = sys.executable
    say(f"Pipeline start. Estimation window {CFG['estimation_start']}..{CFG['estimation_end']}; log {LOG.name}")

    before = checksums()
    run("Download CBN sources", [py, "scripts/python/01_fetch_cbn.py"])
    after = checksums()
    changed = sorted(f for f in after if before.get(f) != after[f])
    # DMO quarterly public debt (monitoring only). A failure here (site down, new layout) must not stop the run.
    dmo = ROOT / "data" / "interim" / "dmo_public_debt_quarterly.csv"
    dmo_before = hashlib.sha256(dmo.read_bytes()).hexdigest() if dmo.exists() else ""
    say("-> Download DMO public debt reports")
    r = subprocess.run([py, "scripts/python/01b_fetch_dmo.py"], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=child_env())
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(r.stdout + r.stderr + "\n")
    if r.returncode != 0:
        tail = (r.stdout + r.stderr).strip().splitlines()
        say("DMO download failed; the dashboard keeps the last debt figures. " + (tail[-1] if tail else ""))
    elif dmo.exists() and hashlib.sha256(dmo.read_bytes()).hexdigest() != dmo_before:
        changed.append("DMO public debt")
    manual_now = manual_fingerprint()
    if not MANUAL_FINGERPRINT.exists() or MANUAL_FINGERPRINT.read_text().strip() != manual_now:
        changed.append("data/raw/manual (hand-compiled files)")
    if changed:
        say("Changed sources: " + ", ".join(changed))
    else:
        say("No source changed since the last run.")
        if not args.force:
            say("Nothing to rebuild. Done.")
            return

    paper_before = fingerprint(PAPER_RESULTS)
    run("Clean sources", [py, "scripts/python/02_clean_native.py"])
    run("Import hand-compiled series", [py, "scripts/python/02b_import_manual_series.py"])
    run("Build monthly panel", [py, "scripts/python/03_build_panel.py"])
    run("Python analysis", [py, "scripts/python/04_election_analysis.py"])
    run("Export dashboard data", [py, "scripts/python/05_export_dashboard.py"])
    run("Projection to the next vote (paper specification)", [py, "scripts/python/06_projection.py", "paper"])
    run("Projection to the next vote (test: pre/post-vote indices)", [py, "scripts/python/06_projection.py", "prepost"])

    rscript = CFG.get("rscript", "Rscript")
    if Path(rscript).exists() or shutil.which(rscript):
        run("R replication", [rscript, "scripts/R/04_election_analysis.R"])
        run("Compare R with Python", [rscript, "scripts/R/compare_with_python.R"])
        cmp_ = pd.read_csv(ROOT / "data" / "results" / "R" / "comparison_with_python.csv")
        bad = cmp_[cmp_.verdict == "MISMATCH"]
        if len(bad):
            say("FAILED: R and Python disagree on:\n" + bad.to_string(index=False))
            sys.exit(1)
        say("R and Python agree on all point estimates.")
        run("Bayesian projection (bsvars, bsvarSIGNs, two specifications; about 12 minutes)", [rscript, "scripts/R/06_projection_bayesian.R"])
    else:
        say(f"WARNING: R not found at {rscript}; replication skipped.")

    paper_after = fingerprint(PAPER_RESULTS)
    paper_changed = paper_before != paper_after
    if paper_changed:
        say("NOTE: paper results changed (revised source data inside the estimation window, or a config change).")
        if (ROOT / "scripts" / "docs" / "node_modules" / "docx").exists() and shutil.which("node"):
            run("Rebuild paper sections", ["node", "scripts/docs/build_revised_sections.js"])
        else:
            say("WARNING: run 'npm install' in scripts/docs, then: node scripts/docs/build_revised_sections.js")
    else:
        say("Paper results unchanged.")

    run("Build standalone dashboard", [py, "scripts/docs/build_standalone_html.py"])
    MANUAL_FINGERPRINT.write_text(manual_now)

    if args.no_publish:
        say("Online dashboard not updated (--no-publish).")
    else:
        say("-> Prepare the online dashboard update")
        r = subprocess.run([py, "scripts/publish_dashboard.py"], cwd=ROOT, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(r.stdout + r.stderr + "\n")
        say(r.stdout.strip().splitlines()[-1] if r.stdout.strip() else "Publish step gave no output.")
        if r.returncode != 0:
            say("WARNING: could not prepare the online dashboard update; see the log.")

    # ---------------------------------------------------------------- report
    P = pd.read_csv(ROOT / "data" / "processed" / "panel_monthly.csv", parse_dates=["date"], index_col="date")
    series = {"inflation_yoy": "Inflation, y/y (%)", "fx_ngn_usd": "Official NGN/USD, monthly average",
              "m2": "M2 (NGN million)", "omo_sales": "OMO sales (NGN million)", "ntb_sales": "NTB sales (NGN million)",
              "FII": "Fiscal Injection Index", "LII": "Liquidity Injection Index"}
    lines = [f"# Data update report, {dt.date.today():%d %B %Y}", "",
             f"- Changed sources: {', '.join(changed) if changed else 'none (forced rebuild)'}",
             f"- Paper results (estimation window {CFG['estimation_start']} to {CFG['estimation_end']}): "
             f"{'CHANGED, rebuild the paper sections' if paper_changed else 'unchanged'}",
             "- Bulletin editions used: " + "; ".join(f"{k}: {v}" for k, v in editions().items() if k.endswith(".xlsx")),
             "", "| Series | Latest month | Latest value |", "|---|---|---|"]
    for col, label in series.items():
        s = P[col].dropna()
        if col in ("omo_sales", "ntb_sales"):
            s = s[s != 0]
        if len(s):
            lines.append(f"| {label} | {s.index[-1]:%b %Y} | {s.iloc[-1]:,.2f} |")
    (ROOT / "data" / "results" / "update_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    say("Wrote data/results/update_report.md")

    if args.commit:
        paths = ["data/interim", "data/processed", "data/results", "data/raw/cbn/_download_log.csv",
                 "dashboard/Nigeria_Election_Macro_Monitor.html", "docs/figures",
                 "docs/Sketch_revised_sections_5-8.docx"]
        subprocess.run(["git", "add", *paths], cwd=ROOT, check=False)
        r = subprocess.run(["git", "commit", "-q", "-m", f"Data update {dt.date.today():%Y-%m-%d}: "
                            + (", ".join(changed[:6]) + (" ..." if len(changed) > 6 else "") if changed else "forced rebuild")],
                           cwd=ROOT, capture_output=True, text=True)
        say("Committed to git." if r.returncode == 0 else "Nothing new to commit.")
    say("Pipeline finished.")


if __name__ == "__main__":
    main()
