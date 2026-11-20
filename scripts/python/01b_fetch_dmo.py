"""Download Nigeria's quarterly total public debt reports from the Debt Management Office (DMO) and extract the stock.

Source: https://www.dmo.gov.ng/debt-profile/total-public-debt (one PDF per quarter, "Nigeria's Total Public Debt as
at <date>"). The list page links each report as /<id>-<slug>/file, relative to the site root.

Output:
  data/raw/dmo/<id>.pdf                       each quarterly report, downloaded once (kept unchanged)
  data/raw/dmo/_download_log.csv              id, title, quarter-end date, file checksum
  data/interim/dmo_public_debt_quarterly.csv  quarter-end date; external, domestic and total public debt (FGN, States
                                              and FCT) in NGN million and US$ million

Text is read with pdftotext (poppler, -layout). Reports whose layout does not yield the totals (in practice the
2013-2017 reports, whose columns pdftotext jumbles) are listed in the log with status "unparsed" and left out,
rather than guessed. Every kept quarter must satisfy external + domestic = total within 1%.
Run from the project root:  python scripts/python/01b_fetch_dmo.py
"""
from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "dmo"
OUT = ROOT / "data" / "interim"
RAW.mkdir(parents=True, exist_ok=True)
OUT.mkdir(parents=True, exist_ok=True)
SITE = "https://www.dmo.gov.ng"
LIST = SITE + "/debt-profile/total-public-debt"
S = requests.Session()
S.headers["User-Agent"] = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                           "Chrome/130.0 Safari/537.36")
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}


def quarter_end(slug: str) -> pd.Timestamp | None:
    m = re.search(r"(january|february|march|april|may|june|july|august|september|october|november|december)-(\d{1,2})-(\d{4})", slug)
    return pd.Timestamp(int(m.group(3)), MONTHS[m.group(1)], int(m.group(2))) if m else None


def list_reports() -> list[tuple[str, str]]:
    seen, out, start = set(), [], 0
    while True:
        r = S.get(LIST, params={"limit": 20, "limitstart": start}, timeout=60)
        r.raise_for_status()
        links = re.findall(r'href="/(\d+-[a-z0-9-]*total-public-debt[a-z0-9-]*)/file"', r.text)
        new = [l for l in dict.fromkeys(links) if l not in seen]
        if not new:
            return out
        for l in new:
            seen.add(l)
            out.append((l.split("-", 1)[0], l))
        start += 20
        time.sleep(1)


NUM = r"(-?[\d,]+\.\d+|-?[\d,]{4,})"


def totals(text: str) -> dict:
    """Pick the US$ million and NGN million amounts on the 'Total External/Domestic/Public Debt' lines, and the
    FGN / States lines that follow each total."""
    rows = {}
    lines = [l for l in text.splitlines() if l.strip()]
    # Units: millions as a rule; the September 2023 report uses US$ billion and NGN trillion.
    scale_usd = 1e3 if re.search(r"US\$'?\s*Bn", text, re.I) else 1.0
    scale_ngn = 1e6 if re.search(r"N'?\s*Trn", text, re.I) else 1.0
    big = 100 if scale_usd == 1 else 1      # amounts in millions are above 100; in Bn/Trn they are not
    def nums(l):
        return [float(x.replace(",", "")) for x in re.findall(NUM, l) if "%" not in x]
    def amounts(l):
        return [x for x in nums(re.sub(r"\d+(\.\d+)?%", "", l)) if x > big]
    for i, l in enumerate(lines):
        low = l.lower()
        for key, pat in [("external", r"total\s+external\s+debt"), ("domestic", r"total\s+domestic\s+debt"),
                         ("total", r"total\s+public\s+debt")]:
            # a table row starts with its label (optionally "A." / "B." / "C."); the report title also says
            # "Total Public Debt ... as at", so lines with "as at" or "portfolio" are skipped
            if (re.match(r"^\s*([a-c]\.)?\s*" + pat, low) and key not in rows
                    and not re.search(r"\bas at\b|portfolio", low)):
                # the amounts sit on the label's line or, in some layouts, on one of the next three lines
                for l2 in [l] + lines[i + 1:i + 4]:
                    n = amounts(l2)
                    if len(n) >= 2:
                        rows[key] = (n[0] * scale_usd, n[1] * scale_ngn)   # columns: US$ first, then NGN
                        break
    return rows


def find_pdftotext() -> str | None:
    """pdftotext on PATH, else the copy that ships with Git for Windows."""
    for c in [shutil.which("pdftotext"), r"C:\Program Files\Git\ucrt64\bin\pdftotext.exe",
              r"C:\Program Files\Git\mingw64\bin\pdftotext.exe"]:
        if c and Path(c).exists():
            return c
    return None


PDFTOTEXT = find_pdftotext()


def main() -> int:
    if not PDFTOTEXT:
        print("pdftotext (poppler) not found; install Git for Windows or poppler, or add pdftotext to PATH.")
        return 1
    reps = list_reports()
    print(f"DMO list: {len(reps)} quarterly reports")
    log, recs = [], []
    for rid, slug in reps:
        q = quarter_end(slug)
        pdf = RAW / f"{rid}.pdf"
        if not pdf.exists():
            r = S.get(f"{SITE}/{slug}/file", headers={"Referer": LIST}, timeout=120)
            if r.status_code != 200 or not r.content.startswith(b"%PDF"):
                log.append({"id": rid, "slug": slug, "quarter_end": q, "sha256": "", "status": f"download failed ({r.status_code})"})
                continue
            pdf.write_bytes(r.content)
            time.sleep(1)
        text = subprocess.run([PDFTOTEXT, "-layout", str(pdf), "-"], capture_output=True, text=True,
                              encoding="utf-8", errors="replace").stdout
        t = totals(text)
        if "total" not in t and "external" in t and "domestic" in t:      # total split across lines in some reports
            t["total"] = tuple(a + b for a, b in zip(t["external"], t["domestic"]))
        ok = all(k in t for k in ("external", "domestic", "total"))
        # The two amount columns are US$ million then NGN million; the NGN amount is always the larger.
        if ok:
            rec = {"quarter_end": q}
            for k, (a, b) in t.items():
                usd, ngn = min(a, b), max(a, b)
                rec[f"{k}_usd_m"], rec[f"{k}_ngn_m"] = usd, ngn
            if abs(rec["external_ngn_m"] + rec["domestic_ngn_m"] - rec["total_ngn_m"]) > 0.01 * rec["total_ngn_m"]:
                ok = False
            else:
                recs.append(rec)
        log.append({"id": rid, "slug": slug, "quarter_end": q, "sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(),
                    "status": "ok" if ok else "unparsed"})
    pd.DataFrame(log).to_csv(RAW / "_download_log.csv", index=False, date_format="%Y-%m-%d")
    if not recs:
        print("No report could be read.")
        return 1
    d = pd.DataFrame(recs).dropna(subset=["quarter_end"]).sort_values("quarter_end").drop_duplicates("quarter_end", keep="last")
    d.round(2).to_csv(OUT / "dmo_public_debt_quarterly.csv", index=False, date_format="%Y-%m-%d")
    bad = [x for x in log if x["status"] != "ok"]
    print(f"Public debt {d.quarter_end.min():%Y-%m}..{d.quarter_end.max():%Y-%m}: {len(d)} quarters; "
          f"{len(bad)} report(s) not read: {', '.join(x['slug'] for x in bad) or '-'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
