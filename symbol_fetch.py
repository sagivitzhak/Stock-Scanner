"""
On-demand data for one symbol, requested from the symbol search on the dashboard.

The page opens a GitHub issue titled "SYMBOL NVDA". The symbol workflow runs this script, which writes
ohlc/<TICKER>.json (prices + fundamentals under "f"). The workflow then commits, answers and closes the issue.
update_data.py calls refresh_all() daily, so a searched symbol stays current for KEEP_DAYS and is then removed.

Run:  python symbol_fetch.py NVDA
"""
import json
import os
import re
import sys
import datetime as dt
from pathlib import Path

ROOT = Path(__file__).parent
OHLC_DIR = ROOT / "ohlc"
KEEP_DAYS = 30        # a searched symbol is refreshed daily for this long after the last request
FUND_MAX_AGE = 3      # days before the daily refresh fetches fundamentals again
TICKER = re.compile(r"[A-Z]{1,6}(-[A-Z]{1,2})?")


def parse(text):
    """'SYMBOL brk.b' or 'BRK.B' -> 'BRK-B'. None if it is not a plain ticker."""
    t = re.sub(r"^\s*SYMBOL\s+", "", text or "", flags=re.I).strip().upper().replace(".", "-")
    return t if TICKER.fullmatch(t) else None


def rows(df):
    out = []
    for ts, r in df.iterrows():
        o, h, l, c = (float(r[k]) for k in ("Open", "High", "Low", "Close"))
        if any(x != x for x in (o, h, l, c)):
            continue
        v = r.get("Volume")
        out.append([ts.strftime("%Y-%m-%d")] + [round(x, 4) for x in (o, h, l, c)] + [int(v) if v == v and v else 0])
    return out


def read(p):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def fetch(tk, asked=None):
    """Writes ohlc/<tk>.json. asked: date of the original request (daily refresh), None for a new request."""
    import yfinance as yf
    import fundamentals

    p = OHLC_DIR / f"{tk}.json"
    old = read(p)
    now = dt.datetime.now(dt.timezone.utc)
    t = yf.Ticker(tk)
    d = rows(t.history(period="3y", interval="1d", auto_adjust=True))
    if not d:
        return False
    m = rows(t.history(period="max", interval="1mo", auto_adjust=True))
    f = old.get("f")
    age = (now.date() - dt.date.fromisoformat(f["at"])).days if f else 999
    if asked is None or age > FUND_MAX_AGE:
        new, err = fundamentals.fetch_one(tk)[1:]
        if err:
            print(f"{tk}: fundamentals failed ({err})", flush=True)
        f = new or f
    out = {"tk": tk, "src": "search", "asked": asked or now.date().isoformat(), "at": now.strftime("%Y-%m-%d"),
           "ts": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "d": d, "m": m}
    if f:
        out["f"] = f
    OHLC_DIR.mkdir(exist_ok=True)
    p.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return True


def refresh_all():
    today = dt.date.today()
    for p in sorted(OHLC_DIR.glob("*.json")):
        j = read(p)
        if j.get("src") != "search":
            continue
        if (today - dt.date.fromisoformat(j["asked"])).days > KEEP_DAYS:
            p.unlink()
            continue
        try:
            fetch(p.stem, j["asked"])
        except Exception as e:  # keep yesterday's file
            print(f"{p.stem}: refresh failed ({e})", flush=True)


if __name__ == "__main__":
    tk = parse(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("TITLE", ""))
    ok = bool(tk) and fetch(tk)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as fh:
            fh.write(f"ok={'true' if ok else 'false'}\ntk={tk or ''}\n")
    print(f"{tk}: {'saved' if ok else 'no data'}")
