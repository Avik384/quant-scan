"""
quant-scan: one screen of numbers for all 250 names in the Nifty 100 + Midcap 150.

For every name it computes four things from five years of daily prices:
  1. 12-month return, and where that sits in the universe (momentum percentile)
  2. 60-day volatility, and where that sits in the universe (volatility percentile)
  3. price against its own 200-day average
  4. 20-day average traded value in rupees crore

Those four become a verdict: ACCUMULATE, HOLD, REDUCE or AVOID.

Output, both in the repo root:
  scan-YYYY-MM-DD.csv   a dated snapshot, never overwritten
  scan-latest.csv       the same rows, overwritten every run, so the URL never changes

The script is headless: no input(), no plotting, no Colab calls. On a hard
failure (no universe, too few rows) it exits non-zero, so GitHub Actions shows
red instead of committing an empty file.

The file is flat on purpose: CONFIG block, then straight-line steps.
"""

import csv
import datetime as dt
import io
import math
import shutil
import sys
import time
import urllib.request

import numpy as np
import pandas as pd
import yfinance as yf

# ------------------------------- CONFIG -------------------------------
PERIOD = "5y"            # history to pull
CHUNK_SIZE = 25          # tickers per download batch
CHUNK_SLEEP = 3.0        # seconds between batches, to be kind to Yahoo
RETRIES = 3              # attempts per batch
RETRY_SLEEP = 20.0       # base seconds between attempts, multiplied by the attempt number
MIN_CLOSES = 260         # a name needs this many closes, i.e. a full year plus buffer
MOM_LOOKBACK = 252       # trading days in the momentum lookback (12 months)
SMA_LONG = 200           # the long moving average
VOL_WINDOW = 60          # days in the volatility estimate
ADV_WINDOW = 20          # days in the traded-value average
CLIP = 0.25              # a daily return beyond this is clipped for the volatility estimate
ACC_MOM_PCT = 80.0       # ACCUMULATE needs momentum at or above this percentile
AVOID_MOM_PCT = 30.0     # AVOID needs momentum at or below this percentile
RISK_VOL_PCT = 90.0      # volatility percentile that raises the risk flag
RISK_ADV_CR = 5.0        # traded value below this, in Rs crore, raises the risk flag
MIN_UNIVERSE = 200       # fewer names than this means universe resolution broke
MIN_ROWS = 150           # fewer fitted names than this means the run failed
OUT_DIR = "."
# ----------------------------------------------------------------------

N100_URL = "https://archives.nseindia.com/content/indices/ind_nifty100list.csv"
N150_URL = "https://archives.nseindia.com/content/indices/ind_niftymidcap150list.csv"

# Embedded fallbacks, used when NSE does not answer (it often refuses cloud IPs).
N100_FALLBACK = [
    "ABB", "ADANIENSOL", "ADANIENT", "ADANIGREEN", "ADANIPORTS", "ADANIPOWER",
    "AMBUJACEM", "APOLLOHOSP", "ASIANPAINT", "DMART", "AXISBANK", "BSE",
    "BAJAJ-AUTO", "BAJFINANCE", "BAJAJFINSV", "BAJAJHLDNG", "BANKBARODA", "BEL",
    "BPCL", "BHARTIARTL", "BOSCHLTD", "BRITANNIA", "CGPOWER", "CANBK",
    "CHOLAFIN", "CIPLA", "COALINDIA", "CUMMINSIND", "DLF", "DIVISLAB",
    "DRREDDY", "EICHERMOT", "ETERNAL", "GAIL", "GODREJCP", "GRASIM",
    "HCLTECH", "HDFCAMC", "HDFCBANK", "HDFCLIFE", "HINDALCO", "HAL",
    "HINDUNILVR", "HINDZINC", "POWERINDIA", "HYUNDAI", "ICICIBANK", "ITC",
    "IOC", "IRFC", "INFY", "INDIGO", "JSWSTEEL", "JINDALSTEL",
    "JIOFIN", "KOTAKBANK", "LTM", "LT", "M&M", "MARUTI",
    "MAXHEALTH", "MAZDOCK", "MUTHOOTFIN", "NTPC", "NESTLEIND", "ONGC",
    "PIDILITIND", "POLYCAB", "PFC", "POWERGRID", "PNB", "RELIANCE",
    "SBILIFE", "MOTHERSON", "SHRIRAMFIN", "ENRIN", "SIEMENS", "SOLARINDS",
    "SBIN", "SUNPHARMA", "TVSMOTOR", "TATACAP", "TCS", "TATACONSUM",
    "TMCV", "TMPV", "TATAPOWER", "TATASTEEL", "TECHM", "TITAN",
    "TORNTPHARM", "TRENT", "ULTRACEMCO", "UNIONBANK", "VBL", "VAML",
    "VEDL", "IDEA", "WIPRO", "ZYDUSLIFE",
]
N150_FALLBACK = [
    "360ONE", "AIAENG", "APLAPOLLO", "AUBANK", "ABBOTINDIA", "ATGL",
    "ABCAPITAL", "AJANTPHARM", "ALKEM", "ANTHEM", "APARINDS", "ASHOKLEY",
    "ASTERDM", "ASTRAL", "AUROPHARMA", "AIIL", "BAJAJHFL", "BALKRISIND",
    "BANKINDIA", "MAHABANK", "BERGEPAINT", "BDL", "BHARATFORG", "BHEL",
    "BHARTIHEXA", "GROWW", "BIOCON", "BLUESTARCO", "CRISIL", "COCHINSHIP",
    "COFORGE", "COLPAL", "CONCOR", "COROMANDEL", "DABUR", "DALBHARAT",
    "DIXON", "EMBASSY", "ENDURANCE", "ESCORTS", "EXIDEIND", "NYKAA",
    "FEDERALBNK", "FACT", "FORTIS", "GVT&D", "GMRAIRPORT", "GICRE",
    "GLAXO", "GLENMARK", "MEDANTA", "GODFRYPHLP", "GODREJIND", "GODREJPROP",
    "FLUOROCHEM", "HDBFS", "HAVELLS", "HEROMOTOCO", "HEXT", "HINDCOPPER",
    "HINDPETRO", "HUDCO", "ICICILIFE", "ICICIGI", "ICICIAMC", "IDFCFIRSTB",
    "ITCHOTELS", "INDIANB", "INDHOTEL", "IOB", "IRCTC", "IREDA",
    "INDUSTOWER", "INDUSINDBK", "NAUKRI", "IPCALAB", "JKCEMENT", "JSWENERGY",
    "JSWINFRA", "JSL", "JUBLFOOD", "KPRMILL", "KEI", "KALYANKJIL",
    "LTF", "LTTS", "LGEINDIA", "LICHSGFIN", "LAURUSLABS", "LENSKART",
    "LICI", "LINDEINDIA", "LLOYDSME", "LODHA", "LUPIN", "MRF",
    "M&MFIN", "MANKIND", "MARICO", "MFSL", "MEESHO", "MOTILALOFS",
    "MPHASIS", "MCX", "NHPC", "NLCINDIA", "NMDC", "NTPCGREEN",
    "NH", "NATIONALUM", "NAM-INDIA", "OBEROIRLTY", "OIL", "PAYTM",
    "OFSS", "POLICYBZR", "PIIND", "PAGEIND", "PATANJALI", "PERSISTENT",
    "PETRONET", "PHOENIXLTD", "PIRAMALFIN", "PREMIERENE", "PRESTIGE", "RECLTD",
    "RADICO", "RVNL", "SBICARD", "SRF", "SCHAEFFLER", "SHREECEM",
    "SAIL", "SUNDARMFIN", "SUPREMEIND", "SUZLON", "SWIGGY", "TATACOMM",
    "TATAINVEST", "THERMAX", "TORNTPOWER", "TIINDIA", "UNOMINDA", "UPL",
    "UBL", "UNITDSPR", "VMM", "VOLTAS", "WAAREEENER", "YESBANK",
]

COLUMNS = [
    "date", "ticker", "segment", "price", "ret_12m_pct", "momentum_pct",
    "vol60_pct", "vol_pct", "verdict", "risk_flag", "adv_20d_cr", "rule_fired",
]

today = dt.date.today().isoformat()
print("=" * 78)
print("quant-scan   run date", today)
print("=" * 78)

# ---------------------------- 1. universe ----------------------------
print("\n[1/5] universe")
universe = []
seen = set()
for label, url, fallback in (
    ("NIFTY100", N100_URL, N100_FALLBACK),
    ("MIDCAP150", N150_URL, N150_FALLBACK),
):
    syms = []
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            text = resp.read().decode("utf-8-sig", errors="replace")
        for row in csv.DictReader(io.StringIO(text)):
            s = (row.get("Symbol") or "").strip().upper()
            if s:
                syms.append(s)
        print("  %-10s NSE published list: %d names" % (label, len(syms)))
    except Exception as exc:
        print("  %-10s NSE list unavailable (%s)" % (label, type(exc).__name__))
    if len(syms) < 90:
        syms = list(fallback)
        print("  %-10s embedded fallback: %d names" % (label, len(syms)))
    for s in syms:
        if s not in seen:
            seen.add(s)
            universe.append((s, label))

print("  universe total: %d names" % len(universe))
if len(universe) < MIN_UNIVERSE:
    print("FATAL: universe resolved to %d names, expected at least %d. Exiting." % (len(universe), MIN_UNIVERSE))
    sys.exit(1)

# ---------------------------- 2. prices ------------------------------
print("\n[2/5] prices")
tickers = [s + ".NS" for s, _ in universe]
close_map = {}
vol_map = {}
n_chunks = int(math.ceil(len(tickers) / float(CHUNK_SIZE)))
failed_batches = 0
for ci in range(n_chunks):
    batch = tickers[ci * CHUNK_SIZE:(ci + 1) * CHUNK_SIZE]
    data = None
    for attempt in range(1, RETRIES + 1):
        try:
            data = yf.download(
                batch, period=PERIOD, interval="1d", auto_adjust=True,
                progress=False, threads=False, group_by="column",
            )
        except Exception as exc:
            print("  batch %d/%d attempt %d error: %s" % (ci + 1, n_chunks, attempt, exc))
            data = None
        if data is not None and len(data) > 0:
            break
        if attempt < RETRIES:
            wait = RETRY_SLEEP * attempt
            print("  batch %d/%d attempt %d empty, sleeping %.0fs" % (ci + 1, n_chunks, attempt, wait))
            time.sleep(wait)
    if data is None or len(data) == 0:
        failed_batches += 1
        print("  batch %d/%d FAILED after %d attempts" % (ci + 1, n_chunks, RETRIES))
        continue
    multi = isinstance(data.columns, pd.MultiIndex)
    for t in batch:
        try:
            if multi:
                c = data[("Close", t)]
                v = data[("Volume", t)]
            else:
                c = data["Close"]
                v = data["Volume"]
        except Exception:
            continue
        c = pd.Series(c).astype(float).dropna()
        v = pd.Series(v).astype(float).reindex(c.index)
        if len(c) > 0:
            close_map[t] = c
            vol_map[t] = v
    print("  batch %d/%d done, %d names with data so far" % (ci + 1, n_chunks, len(close_map)))
    if ci < n_chunks - 1:
        time.sleep(CHUNK_SLEEP)

print("  batches failed: %d of %d" % (failed_batches, n_chunks))
if len(close_map) == 0:
    print("FATAL: no price data at all. Exiting.")
    sys.exit(1)

# --------------------------- 3. per-name stats -----------------------
print("\n[3/5] computing stats")
rows = []
skipped = []
for sym, seg in universe:
    t = sym + ".NS"
    if t not in close_map:
        skipped.append((sym, "no price data returned"))
        continue
    c = close_map[t]
    v = vol_map[t]
    if len(c) < MIN_CLOSES:
        skipped.append((sym, "only %d closes, needs %d" % (len(c), MIN_CLOSES)))
        continue
    price = float(c.iloc[-1])
    base = float(c.iloc[-(MOM_LOOKBACK + 1)])
    if base <= 0:
        skipped.append((sym, "non-positive price in the lookback window"))
        continue
    ret_12m = (price / base - 1.0) * 100.0
    rets = c.pct_change().dropna().clip(-CLIP, CLIP)
    if len(rets) < VOL_WINDOW:
        skipped.append((sym, "only %d daily returns, needs %d" % (len(rets), VOL_WINDOW)))
        continue
    vol60 = float(rets.iloc[-VOL_WINDOW:].std(ddof=1) * math.sqrt(252.0) * 100.0)
    sma = float(c.iloc[-SMA_LONG:].mean())
    dv = (c * v.reindex(c.index)).dropna()
    adv_cr = float(dv.iloc[-ADV_WINDOW:].mean() / 1e7) if len(dv) > 0 else 0.0
    rows.append({
        "ticker": sym,
        "segment": seg,
        "price": price,
        "ret_12m_pct": ret_12m,
        "vol60_pct": vol60,
        "adv_20d_cr": adv_cr,
        "above_200": price > sma,
    })

n = len(rows)
print("  fitted: %d   skipped: %d" % (n, len(skipped)))
if n < MIN_ROWS:
    print("FATAL: only %d names fitted, expected at least %d. Exiting." % (n, MIN_ROWS))
    sys.exit(1)

# ------------------------- 4. percentiles + verdicts -----------------
print("\n[4/5] percentiles and verdicts")
mom = np.array([r["ret_12m_pct"] for r in rows], dtype=float)
vol = np.array([r["vol60_pct"] for r in rows], dtype=float)
denom = float(n) if n > 0 else 1.0

for i, r in enumerate(rows):
    r["momentum_pct"] = float((mom < mom[i]).sum()) / denom * 100.0
    r["vol_pct"] = float((vol < vol[i]).sum()) / denom * 100.0
    flags = []
    if r["vol_pct"] >= RISK_VOL_PCT:
        flags.append("HIGH_VOL")
    if r["adv_20d_cr"] < RISK_ADV_CR:
        flags.append("THIN")
    r["risk_flag"] = "+".join(flags) if flags else "NONE"
    if r["above_200"]:
        if r["momentum_pct"] >= ACC_MOM_PCT:
            r["verdict"] = "ACCUMULATE"
            r["rule_fired"] = "above 200dma, momentum>=%.0f" % ACC_MOM_PCT
        else:
            r["verdict"] = "HOLD"
            r["rule_fired"] = "above 200dma, accumulate filter not met"
    else:
        if r["momentum_pct"] <= AVOID_MOM_PCT:
            r["verdict"] = "AVOID"
            r["rule_fired"] = "below 200dma, momentum<=%.0f" % AVOID_MOM_PCT
        else:
            r["verdict"] = "REDUCE"
            r["rule_fired"] = "below 200dma, momentum above %.0f" % AVOID_MOM_PCT

order = {"ACCUMULATE": 0, "HOLD": 1, "REDUCE": 2, "AVOID": 3}
rows.sort(key=lambda r: (order[r["verdict"]], -r["ret_12m_pct"]))

# ----------------------------- 5. write ------------------------------
print("\n[5/5] writing")
dated_path = "%s/scan-%s.csv" % (OUT_DIR, today)
latest_path = "%s/scan-latest.csv" % OUT_DIR
for path in (dated_path, latest_path):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({
                "date": today,
                "ticker": r["ticker"],
                "segment": r["segment"],
                "price": "%.2f" % r["price"],
                "ret_12m_pct": "%.2f" % r["ret_12m_pct"],
                "momentum_pct": "%.2f" % r["momentum_pct"],
                "vol60_pct": "%.2f" % r["vol60_pct"],
                "vol_pct": "%.2f" % r["vol_pct"],
                "verdict": r["verdict"],
                "risk_flag": r["risk_flag"],
                "adv_20d_cr": "%.2f" % r["adv_20d_cr"],
                "rule_fired": r["rule_fired"],
            })
shutil.copyfile(dated_path, latest_path)

# ----------------------------- summary -------------------------------
print("\n" + "=" * 78)
print("SUMMARY  %s" % today)
print("=" * 78)
print("  universe %d   fitted %d   skipped %d   percentile denominator %d"
      % (len(universe), n, len(skipped), n))
counts = {}
for r in rows:
    counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
for k in ("ACCUMULATE", "HOLD", "REDUCE", "AVOID"):
    print("  %-10s %3d" % (k, counts.get(k, 0)))
above = sum(1 for r in rows if r["above_200"])
print("  above 200dma %d   below %d" % (above, n - above))
print("  risk flags: HIGH_VOL %d   THIN %d"
      % (sum(1 for r in rows if "HIGH_VOL" in r["risk_flag"]),
         sum(1 for r in rows if "THIN" in r["risk_flag"])))

print("\n  top 10 by 12-month return")
for r in sorted(rows, key=lambda x: -x["ret_12m_pct"])[:10]:
    print("    %-12s %-10s %8.2f%%  mom %5.1f  vol %5.1f  %s"
          % (r["ticker"], r["segment"], r["ret_12m_pct"], r["momentum_pct"], r["vol_pct"], r["verdict"]))

if skipped:
    print("\n  skipped (%d)" % len(skipped))
    for sym, why in skipped:
        print("    %-12s %s" % (sym, why))

print("\n  wrote %s and %s  (%d rows each)" % (dated_path, latest_path, n))
print("  note: this is a filter, not a signal. Verdicts are unscored until the log says otherwise.")
print("=" * 78)
