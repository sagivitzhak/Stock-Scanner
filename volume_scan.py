"""
Volume scan: trading volume of every US-listed stock in the last hour, run on demand.

Run by .github/workflows/volume.yml (the "📊 נפח מסחר" page has a button that opens it).
Universe: the same list the scanner uses (universe.json, built by scan.py).
Data: yfinance 5-minute bars for the last 5 trading days.
  v1h   = shares traded in the last 60 minutes of trading (up to the scan time; if the market
          is closed, the last 60 minutes of the most recent session)
  dv1h  = dollars traded in that hour (sum of volume x price of each 5-minute bar)
  rvol  = v1h / the average volume of the same clock hour on the previous trading days
Out: volume.json
"""
import json
import datetime as dt
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

ROOT = Path(__file__).parent
OUT = ROOT / "volume.json"
MCAP = ROOT / "mcap.json"
ET = ZoneInfo("America/New_York")
CHUNK = 150
WINDOW_MIN = 60


def log(*a):
    print(*a, flush=True)


def universe():
    try:
        import scan
        return scan.load_universe()
    except Exception as e:
        log(f"scan.load_universe failed ({e}), using universe.json")
        data = json.loads((ROOT / "universe.json").read_text(encoding="utf-8"))
        return data.get("tickers", data)


def frames(tickers):
    import yfinance as yf

    for i in range(0, len(tickers), CHUNK):
        chunk = tickers[i:i + CHUNK]
        try:
            raw = yf.download(chunk, period="5d", interval="5m", group_by="ticker", auto_adjust=False,
                              prepost=False, threads=True, progress=False)
        except Exception as e:
            log(f"chunk {i} failed: {e}")
            continue
        for tk in chunk:
            try:
                df = raw[tk] if isinstance(raw.columns, pd.MultiIndex) else raw
            except KeyError:
                continue
            df = df.dropna(subset=["Close"])
            if len(df):
                if df.index.tz is None:
                    df.index = df.index.tz_localize("UTC")
                yield tk, df.tz_convert(ET)
        log(f"  downloaded {min(i + CHUNK, len(tickers))}/{len(tickers)}")


def main():
    uni = universe()
    caps = {}
    try:
        caps = {k: v[0] for k, v in json.loads(MCAP.read_text(encoding="utf-8")).items()}
    except Exception:
        pass
    yf_tk = sorted({t.replace(".", "-") for t in uni})
    log(f"universe: {len(yf_tk)} tickers")

    # the hour to measure: ends at the last 5-minute bar SPY has (now, or the last close)
    spy = dict(frames(["SPY"])).get("SPY")
    if spy is None or not len(spy):
        raise SystemExit("no SPY data")
    last = spy.index[-1]
    end = last + pd.Timedelta(minutes=5)
    start = end - pd.Timedelta(minutes=WINDOW_MIN)
    t0, t1 = start.time(), end.time()
    now = dt.datetime.now(ET)
    is_open = now.weekday() < 5 and dt.time(9, 30) <= now.time() < dt.time(16, 0) and (now - end.to_pydatetime()).total_seconds() < 1800
    log(f"window {start} – {end} (market {'open' if is_open else 'closed'})")

    rows = []
    for tk, df in frames(yf_tk):
        day = df[df.index.date == last.date()]
        if not len(day):
            continue
        w = day[(day.index >= start) & (day.index < end)]
        v1h = float(w["Volume"].fillna(0).sum())
        dv1h = float((w["Volume"].fillna(0) * w["Close"]).sum())
        px = float(day["Close"].iloc[-1])
        prev = df[df.index.date < last.date()]
        chg = (px / float(prev["Close"].iloc[-1]) - 1) * 100 if len(prev) else None
        # same clock hour on the earlier days
        hist = []
        for d, g in prev.groupby(prev.index.date):
            tt = g.index.time
            hist.append(float(g.loc[(tt >= t0) & (tt < t1), "Volume"].fillna(0).sum()))
        hist = [h for h in hist if h > 0]
        rvol = v1h / (sum(hist) / len(hist)) if hist else None
        key = tk.replace("-", ".")
        meta = uni.get(key) or uni.get(tk) or {}
        cap = caps.get(key) or caps.get(tk)
        rows.append([
            tk, meta.get("nm", tk), round(px, 2), None if chg is None else round(chg, 2),
            int(v1h), int(dv1h), None if rvol is None else round(rvol, 2),
            None if not cap else round(cap / 1e9, 2), meta.get("ix", []),
        ])

    rows.sort(key=lambda r: -r[4])
    out = {
        "at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "start": start.isoformat(), "end": end.isoformat(), "open": is_open,
        "count": len(rows), "traded": sum(1 for r in rows if r[4] > 0),
        "cols": ["tk", "nm", "px", "chg", "v1h", "dv1h", "rvol", "mc", "ix"],
        "rows": rows,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    log(f"done: {len(rows)} stocks, {out['traded']} traded in the window")


if __name__ == "__main__":
    main()
