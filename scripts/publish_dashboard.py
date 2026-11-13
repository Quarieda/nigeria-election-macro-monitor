"""Publish the rebuilt dashboard data to the online dashboard (claude.ai Dashboard artifact), unattended.

Called by run_pipeline.py after a rebuild, or by hand:
    python scripts/publish_dashboard.py                   # list what changed and write logs/publish_manifest.json
    python scripts/publish_dashboard.py --mark-published  # record the current files as published (after uploading)
    python scripts/publish_dashboard.py --headless        # try to publish unattended with Claude Code (see below)

Uploading to the online dashboard needs the owner's approval for each upload, so an unattended run cannot finish it
(tested 6 Nov 2026: the uploads were refused). The weekly job therefore prepares the manifest, and the owner runs
/publish-dashboard in Claude Code, which uploads the listed files after approval and then calls --mark-published.

How it works
1. Compares each dashboard data file (data/results/dashboard/*.csv) and the page (dashboard/dashboard_page.html)
   with the checksums recorded at the last successful publish (data/results/dashboard/_published_state.json).
2. If anything changed, writes logs/publish_manifest.json and runs Claude Code headless (`claude -p`) with only the
   Artifact, ArtifactData and Read tools allowed. Claude uploads each changed file, points its dataset at the new
   upload, and replaces the page if it changed. Uploading needs Claude: the online dashboard has no other write API.
3. Records the new checksums only when Claude reports PUBLISH_OK, so a failed run is retried next time.

Requires the Claude Code CLI signed in to the account that owns the dashboard. The standalone file
(dashboard/Nigeria_Election_Macro_Monitor.html) does not need this step.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DASH_DATA = ROOT / "data" / "results" / "dashboard"
PAGE = ROOT / "dashboard" / "dashboard_page.html"
SHARE = ROOT / "dashboard" / "Nigeria_Election_Macro_Monitor_share.html"   # shareable standalone copy
SHARE_URL = "https://claude.ai/artifact/17eMYUdpo2wWBTJiSAXoP9"
STATE = DASH_DATA / "_published_state.json"
LOGS = ROOT / "logs"
URL = "https://claude.ai/artifact/J4EiDXyJR5WvQ7PThMMmbM"

# dashboard dataset id for each exported file
DATASETS = {
    "history_monthly.csv": "history", "event_paths.csv": "events", "window_summary.csv": "windows",
    "varx_irf.csv": "irf", "counterfactual_paths.csv": "cf_paths", "counterfactual_table.csv": "cf_table",
    "elections.csv": "elections", "watch_next.csv": "watch", "next_vote.csv": "next_vote",
    "projection.csv": "projection", "projection_bayes.csv": "projection_bayes",
    "fx_daily.csv": "fx_daily", "scenarios.csv": "scenarios", "debt.csv": "debt",
}

PROMPT = """You are publishing a data update to the user's dashboard at {url}. Work only on that artifact.
The manifest is in {manifest}: read it with the Read tool. For each entry in "datasets":
  1. Upload the file: Artifact tool, action "publish", url {url}, asset true, file_path = the entry's "path".
     Note the "/_blob/..." url the result gives.
  2. Read the dataset document: ArtifactData action "get", collection "datasets", doc_id = the entry's "id".
  3. Update it: ArtifactData action "update", collection "datasets", doc_id = the entry's "id",
     if_version = the version you just read, data = {{"source": {{"kind": "file", "url": <the /_blob url>,
     "name": <the entry's "name">}}, "updated": {{"at": "{now}", "by": "scheduled pipeline (scripts/publish_dashboard.py)"}},
     "edit": {{"via": "claude", "at": "{now}"}}}}. Keep every other field of the document as it is.
If the manifest has "page_doc": read files/index.html with ArtifactData action "get" (collection "files",
doc_id "index.html") only to learn its version, then ArtifactData action "update" on it with if_version = that
version and file_path = the "page_doc" path. Do not change anything else and do not create new documents.
If every step succeeded, end your reply with the single word PUBLISH_OK. If any step failed, say which and
end with PUBLISH_FAILED."""


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def current() -> dict[str, str]:
    files = {f: sha(DASH_DATA / f) for f in DATASETS if (DASH_DATA / f).exists()}
    files["page"] = sha(PAGE)
    if SHARE.exists():
        files["share"] = sha(SHARE)
    return files


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="same as the default: prepare only")
    ap.add_argument("--headless", action="store_true", help="try to publish unattended with claude -p")
    ap.add_argument("--mark-published", action="store_true")
    args = ap.parse_args()

    now_state = current()
    if args.mark_published:
        STATE.write_text(json.dumps(now_state, indent=1), encoding="utf-8")
        print("Recorded current files as published.")
        return 0
    old = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    changed = [f for f in DATASETS if f in now_state and old.get(f) != now_state[f]]
    page_changed = old.get("page") != now_state["page"]
    share_changed = "share" in now_state and old.get("share") != now_state["share"]
    if not changed and not page_changed and not share_changed:
        print("Online dashboard already up to date.")
        return 0

    LOGS.mkdir(exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    manifest = {"datasets": [{"id": DATASETS[f], "name": f, "path": str(DASH_DATA / f)} for f in changed]}
    if page_changed:
        doc = LOGS / "publish_page_doc.json"
        doc.write_text(json.dumps({"text": PAGE.read_text(encoding="utf-8"), "edit": {"via": "claude", "at": now}},
                                  ensure_ascii=False), encoding="utf-8")
        manifest["page_doc"] = str(doc)
    if share_changed:
        manifest["share_page"] = {"path": str(SHARE), "url": SHARE_URL}
    mpath = LOGS / "publish_manifest.json"
    mpath.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print("To publish:", ", ".join(changed) or "-", "| page:", "yes" if page_changed else "no",
          "| shareable copy:", "yes" if share_changed else "no")
    if not args.headless:
        print(f"Online dashboard has {len(changed) + page_changed + share_changed} pending update(s): run /publish-dashboard in Claude Code.")
        return 0

    claude = shutil.which("claude")
    if not claude:
        print("Claude Code CLI not found; online dashboard not updated (the standalone file is).")
        return 1
    prompt = PROMPT.format(url=URL, manifest=mpath, now=now)
    r = subprocess.run([claude, "-p", prompt, "--allowedTools", "Artifact", "ArtifactData", "Read"],
                       cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800)
    out = (r.stdout + r.stderr).strip()
    (LOGS / f"publish_{dt.datetime.now():%Y%m%d_%H%M%S}.log").write_text(out, encoding="utf-8")
    if r.returncode == 0 and out.rstrip().endswith("PUBLISH_OK"):
        STATE.write_text(json.dumps(now_state, indent=1), encoding="utf-8")
        print("Online dashboard updated.")
        return 0
    print("Publishing did not finish; it will be retried on the next run. Last lines:\n" + "\n".join(out.splitlines()[-8:]))
    return 1


if __name__ == "__main__":
    sys.exit(main())
