"""Import the hand-compiled series from the v3 update workbook into clean, single-frequency files.

The workbook (data/raw/manual/panel_monthly_updated_v3_update.csv, kept unchanged) holds the monthly panel
with four extra blocks pasted beside it, each at its own frequency. Only the extra blocks are used here;
the panel columns in the workbook are ignored because the pipeline rebuilds them from CBN sources (the
workbook copy was rounded to 3 significant figures by Excel and predates the CPI rebasing fix).

Output (data/interim/manual/):
  asi_monthly.csv                 NGX All-Share Index, monthly                  Jan 2000 -
  external_reserves_monthly.csv   Gross external reserves, USD million           Jan 2000 -
  interbank_balances_daily.csv    Closing net industry balance, NGN bn          Jun 2010 -
  faac_shared_monthly.csv         FAAC amount shared (OAGF), NGN million         Jul 2023 -
  gdp_quarterly.csv               NGDP, RGDP, government final consumption, NGN million   Q1 2010 -
  fx_daily_workbook.csv           Interbank and BDC naira per US dollar, daily (exchange_rate_daily.xlsx)   Jan 2017 -
  manual_import_log.csv           every cell the import corrected or dropped, with the reason
Run from the project root:  python scripts/python/02b_import_manual_series.py
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "data" / "raw" / "manual" / "panel_monthly_updated_v3_update.csv"
OUT = ROOT / "data" / "interim" / "manual"
OUT.mkdir(parents=True, exist_ok=True)

raw = pd.read_csv(SRC, dtype=str, keep_default_na=False)
LOG: list[dict] = []


def log(block, where, original, used, reason):
    LOG.append({"block": block, "where": where, "original": original, "used": used, "reason": reason})


def num(s: pd.Series) -> pd.Series:
    """Text cells to numbers: drop thousands separators; blanks and '-' become missing."""
    t = s.str.strip().str.replace(",", "", regex=False)
    return pd.to_numeric(t.where(~t.isin(["", "-"])), errors="coerce")


# ------------------------------------------------------------------ monthly blocks (aligned with the panel's date)
month = pd.to_datetime(raw["date"], format="%m/%d/%Y", errors="coerce")
# The reserves block's own month column: "Jan-00" as typed, or "1-Jan" (year first) where Excel has reformatted it.
_d = raw["Date"].str.strip()
def _month(s: str):
    a, _, b = s.partition("-")
    yr, mon = (a, b) if a.isdigit() else (b, a)             # "1-Jan" (year first) or "Jan-01"
    try:
        return pd.Timestamp(2000 + int(yr), pd.Timestamp(f"1 {mon} 2000").month, 1)
    except (ValueError, TypeError):
        return pd.NaT
own = pd.to_datetime(_d.map(_month))
# Values that differ from both neighbours by a factor of about 10 are typing slips (a dropped digit); log and drop them.
_r = num(raw["External Reserve"])
_slip = (_r / _r.shift(1) < 0.2) & (_r / _r.shift(-1).fillna(_r.shift(1)) < 0.2)
for i in _r.index[_slip.fillna(False)]:
    log("reserves", _d[i], raw["External Reserve"][i], "dropped", "about one tenth of the neighbouring months (dropped digit)")
raw.loc[_slip.fillna(False), "External Reserve"] = ""
both = month.notna() & own.notna()
mis = both & (month.dt.to_period("M") != own.dt.to_period("M"))
if mis.any():
    raise SystemExit(f"Reserves block is not aligned with the panel dates in {int(mis.sum())} rows; check the workbook.")

asi = pd.DataFrame({"date": month, "asi": num(raw["ASI"])}).dropna()
asi.to_csv(OUT / "asi_monthly.csv", index=False, date_format="%Y-%m-%d")

res = pd.DataFrame({"date": own, "ext_reserves_usd_m": num(raw["External Reserve"])}).dropna()
res.to_csv(OUT / "external_reserves_monthly.csv", index=False, date_format="%Y-%m-%d")

# FAAC: up to Jun 2023 the workbook repeats the CBN series (NGN million) the pipeline already builds; from
# Jul 2023 it holds a new hand-entered series in NGN billion (amount shared, from the Office of the
# Accountant-General of the Federation). That part is kept as its own
# column in NGN million rather than spliced, because it is a different measure from the CBN distributable pool.
faac = pd.DataFrame({"date": month, "v": num(raw["faac"])}).dropna()
faac = faac[faac.date >= "2023-07-01"]
faac = pd.DataFrame({"date": faac.date, "faac_shared": faac.v * 1000})
faac.to_csv(OUT / "faac_shared_monthly.csv", index=False, date_format="%Y-%m-%d")
log("faac", "Jul 2023 onward", "NGN billion", "NGN million (x1000)", "unit change in the workbook from Jul 2023")

# ------------------------------------------------------------------ daily interbank balances
# The workbook has two balance columns: net industry and DMB net. Only net industry is used: it is the broader
# measure, has fewer gaps, and the DMB column is a copy of it on almost every day from 2016.
C1 = "CLOSING Net Industry  Balances (N'B)"
d = raw[["Date.1", C1]].rename(columns={"Date.1": "text", C1: "net_industry"})
d = d[d.text.str.strip() != ""].reset_index(drop=True)
d["date"] = pd.to_datetime(d.text, format="%d-%b-%y", errors="coerce")
other = d.date.isna()
d.loc[other, "date"] = pd.to_datetime(d.loc[other, "text"], format="%m/%d/%Y", errors="coerce")  # US style
for i in d.index[other]:
    log("interbank", d.text[i], d.text[i], f"{d.date[i]:%Y-%m-%d}", "date in m/d/yyyy format")
# A date that breaks the time order (e.g. '8-Jan-00' between 3 and 5 June 2026) is a typing slip: replace it
# with the single missing working day between its neighbours when there is exactly one, otherwise drop the row.
for i in range(1, len(d) - 1):
    prev, cur, nxt = d.date[i - 1], d.date[i], d.date[i + 1]
    if pd.notna(prev) and pd.notna(nxt) and prev < nxt and not (prev < cur < nxt):
        gap = pd.bdate_range(prev + pd.Timedelta(days=1), nxt - pd.Timedelta(days=1))
        new = gap[0] if len(gap) == 1 else pd.NaT
        log("interbank", d.text[i], d.text[i], "dropped" if pd.isna(new) else f"{new:%Y-%m-%d}",
            "date out of sequence; replaced by the one working day missing between its neighbours")
        d.loc[i, "date"] = new
v = num(d.net_industry)
for i in d.index[d.net_industry.str.strip().eq("-")]:
    log("interbank", d.text[i], "-", "missing", "no value reported")
# Exact zeros come in runs of days between balances of NGN 50-300 bn (Jul and Oct 2010, Jan 2015): blank cells
# entered as 0, not real balances. They are treated as missing. Small negative balances are kept as reported.
for i in d.index[v == 0]:
    log("interbank", d.text[i], "0", "missing", "exact zero between non-zero days; treated as a blank cell")
d["net_industry"] = v.mask(v == 0)
d = d.dropna(subset=["date"]).drop_duplicates("date", keep="last").sort_values("date")
d[["date", "net_industry"]].to_csv(OUT / "interbank_balances_daily.csv", index=False, date_format="%Y-%m-%d")

# ------------------------------------------------------------------ quarterly GDP
q = raw[["Quarter", "NGDP", "RGDP", "Final Consumption Expenditure of General Government"]].copy()
q.columns = ["quarter", "ngdp", "rgdp", "govt_consumption"]
q = q[q.quarter.str.match(r"^Q[1-4] \d{4}$")]            # the first row holds units, '(NGN Million)'
q["quarter"] = q.quarter.str.replace(r"Q(\d) (\d{4})", r"\2Q\1", regex=True)
for c in ["ngdp", "rgdp", "govt_consumption"]:
    q[c] = num(q[c])
q.to_csv(OUT / "gdp_quarterly.csv", index=False)

# ------------------------------------------------------------------ daily exchange rates (separate workbook)
# data/raw/manual/exchange_rate_daily.xlsx, kept unchanged: DATE, INTERBANK (official) and BDC (parallel market)
# naira per US dollar, one row per working day in date order. The workbook was typed as dd/mm/yyyy; Excel turned
# some of those cells into real dates, with day and month swapped on some and not on others, and left the rest as
# text. Each date is therefore read in every possible way and the reading that follows the previous row (later,
# and no more than 45 days on) is kept; rows that fit no reading (typing slips such as a wrong year) are dropped.
# 'PH' (public holiday) and other non-numbers are missing values. The interbank column matches the CBN API to
# within NGN 0.50 on a typical day; the BDC column is the new information.
XR = ROOT / "data" / "raw" / "manual" / "exchange_rate_daily.xlsx"
if XR.exists():
    import datetime as _dt
    x = pd.read_excel(XR, header=None)
    hdr = next(i for i in range(len(x)) if (x.iloc[i].astype(str).str.strip().str.upper() == "DATE").any())
    cols = {str(v).strip().upper(): j for j, v in x.iloc[hdr].items() if pd.notna(v)}
    x = x.iloc[hdr + 1:, [cols["DATE"], cols["INTERBANK"], cols["BDC"]]]
    x.columns = ["raw", "interbank", "bdc"]
    x = x[x.raw.notna() & (x.raw.astype(str).str.strip() != "")].reset_index(drop=True)

    def _readings(v):
        if isinstance(v, str):
            t = pd.to_datetime(v.strip(), format="%d/%m/%Y", errors="coerce")
            return [t] if pd.notna(t) else []
        v = pd.Timestamp(v)
        out = [v]
        try:
            if v.day <= 12 and v.day != v.month:
                out.append(pd.Timestamp(v.year, v.day, v.month))
        except ValueError:
            pass
        return out

    dates, prev = [], None
    for v in x.raw:
        r = _readings(v)
        fits = lambda t: prev is None or (prev < t and (t - prev).days <= 45)
        ok = [t for t in r if fits(t)]
        if not ok and prev is not None:          # a wrong year (e.g. 24/02/2027 among February 2026 rows)
            for t in r:
                for yr in (prev.year, prev.year + 1):
                    try:
                        t2 = t.replace(year=yr)
                    except ValueError:
                        continue
                    if fits(t2):
                        ok = [t2]
                        log("fx_daily", str(v)[:10], str(v)[:10], f"{t2:%Y-%m-%d}", "year corrected to fit the date order")
                        break
                if ok:
                    break
        if ok:
            t = min(ok)
            if not isinstance(v, str) and t != pd.Timestamp(v):
                log("fx_daily", str(v)[:10], str(v)[:10], f"{t:%Y-%m-%d}", "Excel swapped day and month")
            dates.append(t)
            prev = t
        else:
            dates.append(pd.NaT)
            log("fx_daily", str(v)[:10], str(v)[:10], "dropped", f"does not fit the date order (previous row {prev:%Y-%m-%d})")
    x["date"] = dates
    for c in ["interbank", "bdc"]:
        x[c] = pd.to_numeric(x[c], errors="coerce")
    xr = x.dropna(subset=["date"]).groupby("date")[["interbank", "bdc"]].mean().dropna(how="all").reset_index()
    xr.round(4).to_csv(OUT / "fx_daily_workbook.csv", index=False, date_format="%Y-%m-%d")
    print(f"Daily exchange rates {xr.date.min():%Y-%m-%d}..{xr.date.max():%Y-%m-%d} ({len(xr)} days)")

pd.DataFrame(LOG, columns=["block", "where", "original", "used", "reason"]).to_csv(OUT / "manual_import_log.csv", index=False)
print(f"ASI {asi.date.min():%Y-%m}..{asi.date.max():%Y-%m}; reserves {res.date.min():%Y-%m}..{res.date.max():%Y-%m}; "
      f"FAAC shared {faac.date.min():%Y-%m}..{faac.date.max():%Y-%m}")
print(f"Interbank daily {d.date.min():%Y-%m-%d}..{d.date.max():%Y-%m-%d} ({len(d)} days); GDP {q.quarter.iloc[0]}..{q.quarter.iloc[-1]}")
print(f"Corrections logged: {len(LOG)} (data/interim/manual/manual_import_log.csv)")
