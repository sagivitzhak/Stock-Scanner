"""
Basic fundamentals for every stock that has a chart file, shown under the chart on chart.html.

Used by update_data.py (watchlist and event stocks) and scan.py (stocks charted by the scanner).
Out: fundamentals.json  {ticker: {...fields..., "at": "YYYY-MM-DD"}}
"""
import json
import time
import datetime as dt
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).parent
OUT = ROOT / "fundamentals.json"
OHLC_DIR = ROOT / "ohlc"
MAX_AGE = 3          # days before a stock's fundamentals are fetched again
MAX_PER_RUN = 250    # new lookups per run; the rest are picked up on the next run
SUMMARY_CHARS = 420

# yfinance .info key -> short key in fundamentals.json
FIELDS = {
    "longName": "nm", "sector": "sec", "industry": "ind", "country": "cty", "website": "web",
    "fullTimeEmployees": "emp", "marketCap": "mc", "enterpriseValue": "ev", "beta": "beta",
    "trailingPE": "pe", "forwardPE": "fpe", "trailingPegRatio": "peg", "priceToBook": "pb",
    "priceToSalesTrailing12Months": "ps", "enterpriseToEbitda": "evebitda",
    "trailingEps": "eps", "forwardEps": "feps", "totalRevenue": "rev", "revenueGrowth": "revg",
    "earningsGrowth": "epsg", "grossMargins": "gm", "operatingMargins": "om", "profitMargins": "nm_",
    "returnOnEquity": "roe", "returnOnAssets": "roa", "totalCash": "cash", "totalDebt": "debt",
    "debtToEquity": "de", "currentRatio": "cr", "freeCashflow": "fcf", "dividendYield": "dy",
    "payoutRatio": "payout", "dividendRate": "dr", "currentPrice": "px", "fiftyTwoWeekHigh": "hi52", "fiftyTwoWeekLow": "lo52",
    "targetMeanPrice": "tgt", "targetHighPrice": "tgth", "targetLowPrice": "tgtl",
    "recommendationKey": "rec", "recommendationMean": "recm", "numberOfAnalystOpinions": "nan", "heldPercentInsiders": "ins",
    "heldPercentInstitutions": "inst", "shortPercentOfFloat": "short",
}


def log(*a):
    print(*a, flush=True)


def _clean(v):
    if isinstance(v, float):
        if v != v or v in (float("inf"), float("-inf")):
            return None
        return round(v, 4)
    return v


def fetch_one(tk, tries=3):
    import yfinance as yf

    info, err = {}, None
    for k in range(tries):
        try:
            info = yf.Ticker(tk.replace(".", "-")).info or {}
            err = None
            break
        except Exception as e:  # Yahoo answers 401 "Invalid Crumb" / rate limits now and then: back off and retry
            err = str(e)[:120]
            time.sleep(2 + 3 * k)
    if err:
        return tk, None, err
    if not info or ("marketCap" not in info and "trailingPE" not in info and "sector" not in info):
        return tk, None, "no data"
    out = {k: _clean(info.get(src)) for src, k in FIELDS.items() if info.get(src) not in (None, "", "Infinity")}
    s = (info.get("longBusinessSummary") or "").strip()
    if s:
        out["sum"] = s if len(s) <= SUMMARY_CHARS else s[:SUMMARY_CHARS].rsplit(" ", 1)[0] + "…"
    ts = info.get("earningsTimestamp") or info.get("earningsTimestampStart")
    if ts:
        try:
            out["next"] = dt.datetime.fromtimestamp(int(ts), dt.timezone.utc).strftime("%Y-%m-%d")
        except Exception:
            pass
    out["at"] = dt.date.today().isoformat()
    return tk, out, None


def update(tickers, workers=3):
    """Fetches fundamentals for tickers that have none or stale ones; keeps the rest. Drops stocks with no chart file."""
    try:
        data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    except Exception:
        data = {}
    today = dt.date.today()

    def stale(tk):
        v = data.get(tk)
        try:
            return not v or (today - dt.date.fromisoformat(v["at"])).days > MAX_AGE
        except Exception:
            return True

    need = sorted({t.replace("-", ".") for t in tickers if stale(t.replace("-", "."))})[:MAX_PER_RUN]
    ok = fail = 0
    last_err = None
    if need:
        # one lookup on its own first, so the Yahoo session (cookie + crumb) is set up before the threads start
        first, rest = need[0], need[1:]
        results = [fetch_one(first)]
        if results[0][1] or not rest:
            with ThreadPoolExecutor(workers) as ex:
                results += list(ex.map(fetch_one, rest))
        else:
            log(f"fundamentals: Yahoo refused the first lookup ({results[0][2]}), trying again next run")
        for tk, row, err in results:
            if row:
                data[tk] = row
                ok += 1
            else:
                fail += 1
                last_err = err
    charted = {p.stem for p in OHLC_DIR.glob("*.json")} if OHLC_DIR.exists() else set()
    data = {k: v for k, v in sorted(data.items()) if k in charted or k.replace(".", "-") in charted}
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    log(f"fundamentals: {ok} fetched, {fail} failed, {len(data)} stored" + (f" (last error: {last_err})" if last_err else ""))
    return data
