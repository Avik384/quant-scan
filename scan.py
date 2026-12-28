"""
quant-scan: one screen of numbers for all 250 names in the Nifty 100 + Midcap 150.

This is the same rule set as stock-check-v3.py, run across the whole universe
instead of one name, headless, so it can run on GitHub's servers on a schedule.

For every name it computes:
  1. 12-month return, and where that ranks in the universe (momentum percentile)
  2. 60-day annualised volatility, and where that ranks against the stock's own
     trailing three years of 60-day volatility (volatility percentile)
  3. price against its own 200-day average
  4. 20-day average traded value in rupees crore

Those become a verdict: ACCUMULATE, HOLD, REDUCE or AVOID, and a risk flag:
LOW, MEDIUM or HIGH.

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
TRADING_DAYS = 252       # days per year, for annualising volatility
MOM_LOOKBACK = 252       # trading days in the momentum lookback (12 months)
SMA_LONG = 200           # the long moving average
VOL_WINDOW = 60          # days in the volatility estimate
VOL_HISTORY = 756        # days of the stock's own volatility history, about three years
ADV_WINDOW = 20          # days in the traded-value average

# Verdict thresholds, the same numbers as stock-check-v3.py
MOM_ACCUMULATE = 70.0    # ACCUMULATE needs momentum at or above this percentile
VOL_ACCUMULATE = 80.0    # ... and volatility below this percentile of its own history
MOM_REDUCE = 30.0        # below the 200-day: momentum below this is AVOID

# Risk flag thresholds on the volatility percentile, same as v3
VOL_LOW = 50.0
VOL_MEDIUM = 85.0

MIN_UNIVERSE = 200       # fewer names than this means universe resolution broke
MIN_ROWS = 150           # fewer fitted names than this means the run failed
OUT_DIR = "."
# ----------------------------------------------------------------------

N100_URL = "https://nsearchives.nseindia.com/content/indices/ind_nifty100list.csv"
N150_URL = "https://nsearchives.nseindia.com/content/indices/ind_niftymidcap150list.csv"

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

TIME_START = time.time()
today = dt.date.today().isoformat()
print("=" * 78)
print("quant-scan   run date", today)
print("=" * 78)

# ---------------------------- 1. universe ----------------------------
print("\n[1/5] universe")
universe = []
seen = set()
for label, url, fallback in (
    ("LARGE", N100_URL, N100_FALLBACK),
    ("MID", N150_URL, N150_FALLBACK),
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
        print("  %-6s NSE published list: %d names" % (label, len(syms)))
    except Exception as exc:
        print("  %-6s NSE list unavailable (%s)" % (label, type(exc).__name__))
    if len(syms) < 90:
        syms = list(fallback)
        print("  %-6s embedded fallback: %d names" % (label, len(syms)))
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
                progress=False, threads=True, group_by="column",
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
    print("  %d of %d tickers fetched" % (min((ci + 1) * CHUNK_SIZE, len(tickers)), len(tickers)))
    if ci < n_chunks - 1:
        time.sleep(CHUNK_SLEEP)

print("  batches failed: %d of %d, names with data: %d" % (failed_batches, n_chunks, len(close_map)))
if len(close_map) == 0:
    print("FATAL: no price data at all. Exiting.")
    sys.exit(1)

# The momentum percentile is measured against every name with a 12-month
# return on the shared trading calendar, which is the pool and the denominator
# v3 uses. Names whose series does not reach back 253 rows drop out here.
pool_cols = []
for sym, seg in universe:
    t = sym + ".NS"
    if t in close_map:
        pool_cols.append(close_map[t].rename(t))
pool_frame = pd.concat(pool_cols, axis=1)
pool_frame = pool_frame.loc[:, ~pool_frame.columns.duplicated()]
if pool_frame.shape[0] > MOM_LOOKBACK:
    pool = (pool_frame.iloc[-1] / pool_frame.iloc[-(MOM_LOOKBACK + 1)] - 1.0).dropna()
else:
    pool = pd.Series(dtype=float)
pool_n = len(pool)
print("  percentile pool: %d names carry a 12-month return" % pool_n)
if pool_n < MIN_ROWS:
    print("FATAL: only %d names carry a 12-month return, expected at least %d. Exiting." % (pool_n, MIN_ROWS))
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
        skipped.append((sym, "only %d closes, need %d" % (len(c), MIN_CLOSES)))
        continue
    price = float(c.iloc[-1])
    last_date = c.index[-1].date().isoformat()
    base = float(c.iloc[-(MOM_LOOKBACK + 1)])
    if base <= 0:
        skipped.append((sym, "non-positive price in the lookback window"))
        continue
    ret_12m = (price / base - 1.0) * 100.0

    # trend
    ma200 = float(c.iloc[-SMA_LONG:].mean())
    above_200 = (price / ma200 - 1.0) * 100.0 > 0

    # momentum percentile inside the universe
    mom_pct = float((pool < ret_12m / 100.0).sum()) / float(pool_n) * 100.0

    # realised volatility, log returns, the same way v3 does it
    lret = np.log(c).diff().dropna()
    if len(lret) < VOL_WINDOW:
        skipped.append((sym, "only %d daily returns, need %d" % (len(lret), VOL_WINDOW)))
        continue
    vol60 = float(lret.iloc[-VOL_WINDOW:].std() * np.sqrt(TRADING_DAYS)) * 100.0
    vol_series = (lret.rolling(VOL_WINDOW).std() * np.sqrt(TRADING_DAYS)).dropna()
    vol_hist = vol_series.iloc[-VOL_HISTORY:]
    if len(vol_hist) < 60:
        skipped.append((sym, "only %d days of volatility history, need 60" % len(vol_hist)))
        continue
    vol_pct = float((vol_hist < vol60 / 100.0).sum()) / float(len(vol_hist)) * 100.0

    # liquidity
    adv_cr = float((c.iloc[-ADV_WINDOW:] * v.iloc[-ADV_WINDOW:]).mean() / 1e7)

    # verdict, the same rules as v3
    if (not above_200) and mom_pct < MOM_REDUCE:
        verdict = "AVOID"
        rule = "price below the 200-day average and momentum at the %.0fth percentile, below %.0f" % (mom_pct, MOM_REDUCE)
    elif (not above_200) and mom_pct >= MOM_REDUCE:
        verdict = "REDUCE"
        rule = "price below the 200-day average while momentum holds at the %.0fth percentile" % mom_pct
    elif above_200 and mom_pct >= MOM_ACCUMULATE and vol_pct < VOL_ACCUMULATE:
        verdict = "ACCUMULATE"
        rule = "above the 200-day, momentum at the %.0fth percentile, volatility at the %.0fth" % (mom_pct, vol_pct)
    elif above_200 and mom_pct >= MOM_ACCUMULATE and vol_pct >= VOL_ACCUMULATE:
        verdict = "HOLD"
        rule = "strong trend, momentum at the %.0fth percentile, but volatility at the %.0fth of its own history: position too big for its risk" % (mom_pct, vol_pct)
    elif above_200 and mom_pct >= MOM_REDUCE:
        verdict = "HOLD"
        rule = "above the 200-day, momentum at the %.0fth percentile, inside the %.0f to %.0f band" % (mom_pct, MOM_REDUCE, MOM_ACCUMULATE)
    else:
        verdict = "HOLD"
        rule = "above the 200-day but momentum at the %.0fth percentile, below %.0f" % (mom_pct, MOM_REDUCE)

    # risk flag from the volatility percentile, the same bands as v3
    if vol_pct < VOL_LOW:
        risk = "LOW"
    elif vol_pct < VOL_MEDIUM:
        risk = "MEDIUM"
    else:
        risk = "HIGH"

    rows.append({
        "date": last_date,
        "ticker": sym,
        "segment": seg,
        "price": round(price, 2),
        "ret_12m_pct": round(ret_12m, 2),
        "momentum_pct": round(mom_pct, 1),
        "vol60_pct": round(vol60, 2),
        "vol_pct": round(vol_pct, 1),
        "verdict": verdict,
        "risk_flag": risk,
        "adv_20d_cr": round(adv_cr, 2),
        "rule_fired": rule,
        "above_200": int(above_200),
    })

n = len(rows)
print("  scored: %d   skipped: %d" % (n, len(skipped)))
if n < MIN_ROWS:
    print("FATAL: only %d names scored, expected at least %d. Exiting." % (n, MIN_ROWS))
    sys.exit(1)

# ----------------------------- 4. sort -------------------------------
print("\n[4/5] sorting")
order = {"ACCUMULATE": 0, "HOLD": 1, "REDUCE": 2, "AVOID": 3}
rows.sort(key=lambda r: (order[r["verdict"]], -r["momentum_pct"]))

# ----------------------------- 5. write ------------------------------
print("\n[5/5] writing")
dated_path = "%s/scan-%s.csv" % (OUT_DIR, today)
latest_path = "%s/scan-latest.csv" % OUT_DIR
for path in (dated_path, latest_path):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
shutil.copyfile(dated_path, latest_path)

# ----------------------------- summary -------------------------------
run_seconds = time.time() - TIME_START
print("\n" + "=" * 84)
print("SCAN  --  one row per name, sorted by verdict then by momentum percentile")
print("=" * 84)
print("Universe         : %d names resolved" % len(universe))
print("Scored           : %d names   (percentile denominator %d)" % (n, pool_n))
counts = {}
for r in rows:
    counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
print("Counts           : ACCUMULATE %d   HOLD %d   REDUCE %d   AVOID %d   SKIPPED %d"
      % (counts.get("ACCUMULATE", 0), counts.get("HOLD", 0), counts.get("REDUCE", 0),
         counts.get("AVOID", 0), len(skipped)))
print("Rule inputs      : %d above the 200-day, %d at momentum %.0fth or better, %d at volatility %.0fth or worse"
      % (sum(r["above_200"] for r in rows),
         sum(1 for r in rows if r["momentum_pct"] >= MOM_ACCUMULATE),
         MOM_ACCUMULATE,
         sum(1 for r in rows if r["vol_pct"] >= VOL_ACCUMULATE),
         VOL_ACCUMULATE))
print("Risk flags       : LOW %d   MEDIUM %d   HIGH %d"
      % (sum(1 for r in rows if r["risk_flag"] == "LOW"),
         sum(1 for r in rows if r["risk_flag"] == "MEDIUM"),
         sum(1 for r in rows if r["risk_flag"] == "HIGH")))
print("Runtime          : %.1f seconds" % run_seconds)
print("")

fmt = "%-13s %-6s %10s %8s %5s %7s %5s %-11s %-6s %9s"
print(fmt % ("TICKER", "SEG", "PRICE", "12M %", "MOM%", "VOL60%", "VOLP%", "VERDICT", "RISK", "ADV CR"))
print("-" * 84)
for r in rows:
    print(fmt % (r["ticker"], r["segment"], format(r["price"], ",.2f"),
                 "%+.1f" % r["ret_12m_pct"], "%d" % int(round(r["momentum_pct"])),
                 "%.1f" % r["vol60_pct"], "%d" % int(round(r["vol_pct"])),
                 r["verdict"], r["risk_flag"], format(r["adv_20d_cr"], ",.1f")))
print("-" * 84)

if skipped:
    print("\nSKIPPED (%d name(s), not in the table and not in the CSV)" % len(skipped))
    for sym, why in skipped:
        print("  %-13s %s" % (sym, why))

print("\nWrote %s and %s  (%d rows each)" % (dated_path, latest_path, n))
print("A table of verdicts is a filter, not a signal: nothing here has been")
print("scored against what happened next. The log is what will tell you.")
print("=" * 84)
