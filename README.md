# quant-scan

A monthly screen of all 250 names in the Nifty 100 and the Midcap 150. For each
name it works out a 12-month return, a 60-day volatility, where the price sits
against its own 200-day average, and how much rupee value trades in it per day.
Those four become a verdict: ACCUMULATE, HOLD, REDUCE or AVOID.

It runs itself on GitHub's free servers. You can also run it whenever you want
with one button. The output is two CSV files, and a spreadsheet can pull one of
them in so the numbers update on their own.

This is a filter, not a signal. The verdicts have not been scored against what
happened next. Their only job is to cut 250 names down to a shortlist worth a
closer look.

---

## 1. Run it by hand (one click)

1. Go to the **Actions** tab at the top of this repository.
2. In the left-hand list, click **Monthly scan**.
3. On the right, click **Run workflow**, then the green **Run workflow** button.
4. Wait about a minute. Refresh the page. A green tick means it worked and a
   red cross means it failed. Click the run to read the log.

It also runs by itself on the **1st of every month at 19:00 IST**, which is
after the previous month's last trading day has closed.

## 2. Where the numbers live

Both files sit in the top folder of this repository:

| File | What it is |
| --- | --- |
| `scan-latest.csv` | The newest run. Overwritten every time. **This is the one to point a spreadsheet at**, because its address never changes. |
| `scan-2026-12-28.csv` | A dated copy of each run. Never overwritten, so you keep a history. |

## 3. Pull it into Google Sheets

Open a new sheet, click cell A1, and paste this:

```
=IMPORTDATA("https://raw.githubusercontent.com/Avik384/quant-scan/main/scan-latest.csv")
```

The whole table appears in about a second. It refreshes itself on its own, and
you can force a refresh with File, Settings, Recalculate, or by deleting and
re-entering the formula.

## 4. Pull it into Excel

1. Open a blank workbook.
2. Go to **Data**, then **Get Data**, then **From Web**.
3. Paste the same address: `https://raw.githubusercontent.com/Avik384/quant-scan/main/scan-latest.csv`
4. Click OK. A preview appears. Click **Load**.
5. To refresh later, press **Data**, then **Refresh All**. To make it refresh
   when the file opens: **Data**, **Queries & Connections**, right-click the
   query, **Properties**, tick **Refresh data when opening the file**.

## 5. What the columns mean

| Column | Meaning |
| --- | --- |
| `date` | The day the scan ran. |
| `ticker` | NSE symbol, without the `.NS` that Yahoo uses. |
| `segment` | `NIFTY100` or `MIDCAP150`. |
| `price` | Last close, in rupees. |
| `ret_12m_pct` | Change over the last 252 trading days, in per cent. |
| `momentum_pct` | Where that return ranks in the universe, 0 to 100. 99 means only about two names did better. |
| `vol60_pct` | Annualised volatility of the last 60 daily returns, in per cent. |
| `vol_pct` | Where that volatility ranks against the stock's own last three years of 60-day volatility. 95 means it is jumpier now than it usually is, for that stock. |
| `verdict` | ACCUMULATE, HOLD, REDUCE or AVOID. |
| `risk_flag` | `LOW`, `MEDIUM` or `HIGH`, from where the 60-day volatility sits in the stock's own three-year history: below the 50th percentile is LOW, below the 85th is MEDIUM, above that is HIGH. |
| `adv_20d_cr` | Average value traded per day over 20 sessions, in rupees crore. Read this before sizing any position in a mid cap. |
| `rule_fired` | The exact rule that produced the verdict, in words. |

### The verdict rules

Let `above` mean the price is above its 200-day average, and `vol_pct` the
volatility percentile against the stock's own history.

- `above`, `momentum_pct >= 70` and `vol_pct < 80` gives **ACCUMULATE**
- `above` and `momentum_pct >= 70` but `vol_pct >= 80` gives **HOLD** (the trend is
  strong but the stock is more jumpy than usual, so the position is too big for
  its risk)
- `above` with momentum between 30 and 70 gives **HOLD**
- `above` with momentum below 30 gives **HOLD**
- not `above` and `momentum_pct < 30` gives **AVOID**
- not `above` otherwise gives **REDUCE**

The thresholds are at the top of `scan.py` in the CONFIG block. Change them
there, not in the spreadsheet.

A name needs at least 260 closes to be scored, so a company listed less than a
year ago is skipped and listed in the run log with its reason.

## 6. Files in this repo

| File | What it is |
| --- | --- |
| `scan.py` | The whole scan. Flat script, CONFIG block at the top, no dependencies beyond the three below. |
| `requirements.txt` | The three packages, pinned. |
| `.github/workflows/main.yml` | The schedule, the button, and the commit step. |

## 7. Limits worth knowing

- **The repo is public.** That is what makes the free tier and the plain CSV
  address work. Nothing private is in it: tickers, prices and verdicts only.
- **Yahoo rate-limits cloud servers.** `scan.py` retries each batch of 25 names
  three times with a pause. A run that still fails shows red rather than
  committing an empty file.
- **Monthly, not live.** The sheet changes when the workflow has run and the
  sheet has refreshed. Nothing updates during the trading day.
- **Adjusted prices still carry some corporate actions.** Yahoo sometimes leaves
  a bonus issue or a demerger in the series, which shows up as one enormous
  one-day move. Daily returns are clipped at 25 per cent for the volatility
  estimate, but a 12-month return can still be distorted by a bad adjustment.
  If a number looks impossible, check the chart before believing it.
