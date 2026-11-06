---
description: Upload the latest pipeline results to the online Nigeria Election Macro Monitor
---

Publish the data the weekly pipeline prepared to the online dashboard at
https://claude.ai/artifact/J4EiDXyJR5WvQ7PThMMmbM.

1. Run `python scripts/publish_dashboard.py`. If it says the dashboard is already up to date, tell the user and stop.
2. Read `logs/publish_manifest.json`. For each entry in `datasets`:
   - upload the file at `path` with the Artifact tool (action `publish`, that `url`, `asset: true`);
   - read `datasets/<id>` with ArtifactData to get its version, then `update` it with `if_version` set to that version
     and `data` = `{source: {kind: "file", url: <the /_blob url from the upload>, name: <name>}, updated: {at: <now, UTC ISO>,
     by: "scheduled pipeline"}, edit: {via: "claude", at: <now>}}`. Leave the other fields as they are.
   Put the dataset updates in one ArtifactData `batch` where possible.
3. If the manifest has `page_doc`, read `files/index.html` to get its version and `update` it from the `page_doc` file
   with that `if_version`.
4. If the manifest has `share_page`, republish the shareable copy: Artifact tool, action `publish`, `url` and
   `file_path` from `share_page` (this keeps its link).
4b. Refresh the public web page: run `powershell -ExecutionPolicy Bypass -File scripts\publish_github_pages.ps1`
   (public link https://quarieda.github.io/nigeria-election-macro-monitor/; it says so if already up to date).
5. When every upload and update succeeded, run `python scripts/publish_dashboard.py --mark-published`.
6. Tell the user in two or three lines what was updated (which datasets, the latest month of data) and anything that failed.
