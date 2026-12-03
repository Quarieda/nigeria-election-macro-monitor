"""Build a single self-contained HTML file of the dashboard for sharing as an attachment.

The published dashboard page (dashboard/dashboard_page.html) runs on the claude.ai Dashboard type, which
provides a small `dash` API (data, filters, drawings). This script embeds the data, the d3 library and an
offline implementation of that API, so the same page works from a local file with no internet connection.

Input : dashboard/dashboard_page.html, dashboard/vendor/d3.v7.9.0.min.js, data/results/dashboard/*.csv
Output: dashboard/Nigeria_Election_Macro_Monitor.html
Run from the project root:  python scripts/docs/build_standalone_html.py
"""
from __future__ import annotations

import csv
import datetime as dt
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DASH = ROOT / "dashboard"
DATA = ROOT / "data" / "results" / "dashboard"

DATASETS = {
    "history": "history_monthly.csv",
    "events": "event_paths.csv",
    "windows": "window_summary.csv",
    "irf": "varx_irf.csv",
    "cf_paths": "counterfactual_paths.csv",
    "cf_table": "counterfactual_table.csv",
    "elections": "elections.csv",
    "watch": "watch_next.csv",
    "next_vote": "next_vote.csv",
    "projection": "projection.csv",
    "projection_bayes": "projection_bayes.csv",
    "fx_daily": "fx_daily.csv",
    "scenarios": "scenarios.csv",
    "debt": "debt.csv",
}
PARAMS = {"cycle": "All", "irf_mode": "response", "cf_var": "inflation", "spend": "1", "pmodel": "bsvars_sv", "pspec": "paper"}


def rows(name: str) -> list[dict]:
    with open(DATA / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


data = {k: rows(v) for k, v in DATASETS.items()}
data_js = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
page = (DASH / "dashboard_page.html").read_text(encoding="utf-8").replace('<meta name="dash-one-writer">\n', "")
d3 = (DASH / "vendor" / "d3.v7.9.0.min.js").read_text(encoding="utf-8")
built = dt.date.today().strftime("%d %B %Y")

TOKENS = """
:root {
  --font-anthropic-sans: "Segoe UI", system-ui, -apple-system, "Helvetica Neue", Arial, sans-serif;
  --font-anthropic-serif: Georgia, Cambria, "Times New Roman", serif;
  color-scheme: light;
  /* Light-only on purpose: the user asked for a white, airy page in every OS theme. */
  --color-bg: #ffffff; --color-panel: #ffffff; --color-fg: #1b2420; --color-fg-muted: #5b6660;
  --color-border-line: #dde2dd; --color-ok: #2f7a4d; --color-warn: #b35a12; --color-bad: #b42318;
  --em-series-0: #1f5f8b; --em-series-1: #b8327a;
  --cds-chart-muted: #8d958f; --cds-chart-grid: #eceeeb; --cds-chart-axis: #a9b0aa; --cds-chart-reference: #7d857f;
  --cds-surface-popover: #ffffff; --cds-border: #d4d9d4; --cds-shadow-popover: 0 4px 16px rgba(20, 30, 25, .12);
  --cds-text-secondary: #5b6660;
  --cds-font-size-caption: .78rem; --cds-font-size-body: .93rem; --cds-font-size-heading: 1.02rem; --cds-font-size-title: 1.65rem;
  --cds-font-weight-medium: 600;
  --cds-gap-xs: .25rem; --cds-gap-sm: .5rem; --cds-gap-md: 1rem; --cds-gap-lg: 1.5rem; --cds-gap-xl: 2.25rem;
  --cds-pad-xs: .3rem; --cds-pad-sm: .55rem; --cds-pad-md: .85rem; --cds-pad-lg: 1.15rem; --cds-pad-xl: 1.75rem;
  --cds-radius: 6px; --cds-dur-slow: .3s; --cds-ease-out: cubic-bezier(.2, .7, .2, 1);
}
[hidden] { display: none !important; }
html, body { margin: 0; background: var(--color-bg); color: var(--color-fg); font-family: var(--font-anthropic-sans); font-size: 15px; }
#dash-root { max-width: 78rem; margin-inline: auto; padding-block: 1.75rem 2.5rem;
  padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); }
#dash-root * { box-sizing: border-box; }
.em-footer { margin-top: var(--cds-gap-xl); padding-top: var(--cds-pad-md); border-top: 1px solid var(--color-border-line);
  font-size: var(--cds-font-size-caption); color: var(--color-fg-muted); line-height: 1.55; }
.em-footer p { margin: 0 0 .25rem; max-width: 90ch; }
"""

SHIM = """
/* Offline implementation of the dashboard API used by the page: data, calc, draw, onData, params. */
window.dash = (() => {
  const raw = window.__EM_DATA;
  const calcs = {};
  const draws = new Map();
  const listeners = [];
  let params = Object.assign({}, window.__EM_PARAMS);
  const data = (id) => {
    if (raw[id]) return { status: 'ok', data: raw[id], columns: Object.keys(raw[id][0] || {}), meta: [] };
    const c = calcs[id];
    if (c) {
      if (!c.value) c.value = c.fn(...c.inputs.map((i) => data(i).data));
      return { status: 'ok', data: c.value, meta: [] };
    }
    return { status: 'missing', data: [], meta: [] };
  };
  const runDraws = () => {
    for (const [name, fn] of draws) {
      document.querySelectorAll(`[data-draw="${name}"]`).forEach((el) => {
        if (el.closest('[hidden]')) return;
        try { fn(el); } catch (e) { console.error('draw ' + name, e); }
      });
    }
  };
  const refresh = () => { listeners.forEach((f) => { try { f(); } catch (e) { console.error(e); } }); runDraws(); };
  let timer = null;
  const later = () => { clearTimeout(timer); timer = setTimeout(runDraws, 60); };
  return {
    data,
    calc: (id, o) => { calcs[id] = { inputs: o.inputs, fn: o.fn }; },
    loader: () => {},
    draw: (name, fn) => { draws.set(name, fn); },
    onData: (fn) => { listeners.push(fn); },
    params: () => Object.assign({}, params),
    setParams: (o) => { params = Object.assign({}, params, o); refresh(); },
    resetParams: () => { params = Object.assign({}, window.__EM_PARAMS); refresh(); },
    setLink: (id) => { try { history.replaceState(null, '', '#' + id); } catch (e) { /* file URLs may refuse */ } },
    refresh: () => {},
    colors: ['var(--em-series-0)', 'var(--em-series-1)', '#6b8f71', '#8a6fb0', '#b08a3e', '#3e8fa8', '#a85a5a', '#5a6aa8'],
    _start: () => {
      refresh();
      const root = document.getElementById('dash-root');
      new MutationObserver(later).observe(root, { subtree: true, attributes: true, attributeFilter: ['hidden'] });
      let w = root.clientWidth;
      new ResizeObserver(() => { if (root.clientWidth !== w) { w = root.clientWidth; later(); } }).observe(root);
    },
  };
})();
"""

FOOTER = f"""
<footer class="em-footer">
  <p>Sources: Central Bank of Nigeria Annual and Quarterly Statistical Bulletins and CBN data portal (consumer prices from the National Bureau of Statistics; fiscal data from the Office of the Accountant-General of the Federation). Election dates from INEC.</p>
  <p>Method: past elections are compared with years without an election, and the outlook comes from the study's statistical model estimated on monthly data for 2000–2024. Standalone copy generated {built}; it works offline and contains all data shown.</p>
</footer>
"""

html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Nigeria Election Macro Monitor</title>
<style>{TOKENS}</style>
<script>{d3}</script>
<script>window.__EM_DATA = {data_js};
window.__EM_PARAMS = {json.dumps(PARAMS)};
{SHIM}</script>
</head>
<body>
<div id="dash-root">
{page}
{FOOTER}
</div>
<script>dash._start();</script>
</body>
</html>
"""

out = DASH / "Nigeria_Election_Macro_Monitor.html"
out.write_text(html, encoding="utf-8")
print(f"wrote {out} ({out.stat().st_size / 1024:.0f} KB)")

# Shareable copy for claude.ai: the same page and data without the document wrapper, which the host adds itself.
# Published as its own page (see .claude/commands/publish-dashboard.md) so it has a link that can be shared.
shareable = f"""<title>Nigeria Election Macro Monitor</title>
<style>{TOKENS}</style>
<script>{d3}</script>
<script>window.__EM_DATA = {data_js};
window.__EM_PARAMS = {json.dumps(PARAMS)};
{SHIM}</script>
<div id="dash-root">
{page}
{FOOTER.replace("Standalone copy generated", "Copy generated").replace("; it works offline and contains all data shown", "; it contains all data shown")}
</div>
<script>dash._start();</script>
"""
share_out = DASH / "Nigeria_Election_Macro_Monitor_share.html"
share_out.write_text(shareable, encoding="utf-8")
print(f"wrote {share_out} ({share_out.stat().st_size / 1024:.0f} KB)")
