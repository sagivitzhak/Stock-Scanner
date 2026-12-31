"""
Strong-buy scan: every US-listed stock whose average analyst rating is "Strong Buy", with fundamentals.

Run by .github/workflows/strong.yml (the "המלצה חזקה לקנייה" button opens an issue titled "SCAN STRONG BUY").
  1. Yahoo's screener returns all US stocks, 250 per page, with the average analyst rating
     (1 = strong buy ... 5 = sell). Up to 1.5 is "Strong Buy", the top grade there is.
     Stocks it returns without a rating are looked up one by one, largest first, for about two minutes.
  2. Fundamentals are fetched for the strong-buy stocks, and each gets a 0-100 fundamental score:
     the share of CHECKS it passes out of the ones Yahoo has data for.
If the screener gives no ratings, stocks of $2B and above are looked up one by one (slower).
Out: strong.json
"""
import json
import re
import time
import datetime as dt
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import fundamentals

ROOT = Path(__file__).parent
OUT = ROOT / "strong.json"
EXCHANGES = ("NMS", "NGM", "NCM", "NYQ", "ASE")
PAGE = 250
MAX_MEAN = 1.5          # Yahoo's upper bound for "Strong Buy"
MIN_CHECKS = 5          # fewer known values than this -> no score
FALLBACK_MCAP = 2e9
EXTRA_SECONDS = 130     # time for looking up unrated stocks; Yahoo starts refusing after about 100 seconds
KEEP = ("sec", "ind", "mc", "pe", "fpe", "peg", "revg", "epsg", "gm", "om", "nm_", "roe", "de", "cr", "fcf", "tgt", "tgth", "tgtl", "nan", "recm", "next")

CHECKS = [
    ("צמיחת הכנסות 10%+", lambda f, px: f["revg"] >= .10),
    ("צמיחת רווח חיובית", lambda f, px: f["epsg"] > 0),
    ("רווח נקי חיובי", lambda f, px: f["nm_"] > 0),
    ("שולי רווח תפעולי 10%+", lambda f, px: f["om"] >= .10),
    ("תשואה על ההון 15%+", lambda f, px: f["roe"] >= .15),
    ("תזרים חופשי חיובי", lambda f, px: f["fcf"] > 0),
    ("חוב נמוך מההון העצמי", lambda f, px: 0 <= f["de"] < 100),
    ("יחס שוטף 1.2+", lambda f, px: f["cr"] >= 1.2),
    ("מכפיל רווח עתידי עד 30", lambda f, px: 0 < f["fpe"] <= 30),
    ("יעד אנליסטים 15%+ מעל המחיר", lambda f, px: f["tgt"] / px >= 1.15),
]


def log(*a):
    print(*a, flush=True)


def load(name):
    try:
        return json.loads((ROOT / name).read_text(encoding="utf-8"))
    except Exception:
        return {}


def rating(q):
    """'1.4 - Strong Buy' -> 1.4"""
    m = re.match(r"\s*([\d.]+)", str(q.get("averageAnalystRating") or ""))
    return float(m.group(1)) if m else None


def screen_all():
    """Every US-listed equity from Yahoo's screener: {symbol: quote}. The second value is False if pages are missing."""
    import yfinance as yf
    from yfinance import EquityQuery as Q

    query = Q("and", [Q("eq", ["region", "us"]), Q("or", [Q("eq", ["exchange", x]) for x in EXCHANGES])])
    out, offset, total, complete = {}, 0, None, True
    while total is None or offset < total:
        res = None
        for k in range(4):
            try:
                res = yf.screen(query, offset=offset, size=PAGE, sortField="ticker", sortAsc=True)
                break
            except Exception as e:
                log(f"  screener page {offset}: {str(e)[:120]}")
                time.sleep(3 + 5 * k)
        quotes = (res or {}).get("quotes") or []
        if res:
            total = res.get("total") or total or 0
        if not quotes:
            complete = total is not None and offset >= total
            break
        out.update({q["symbol"]: q for q in quotes if q.get("symbol")})
        offset += len(quotes)
        log(f"  screener {offset}/{total}")
    return out, complete


def fetch_many(tickers, workers=3):
    """{ticker: fundamentals}. A second, slower pass retries what Yahoo refused."""
    got = {}
    for w in (workers, 1):
        need = [t for t in tickers if t not in got]
        if not need:
            break
        if got:
            time.sleep(20)
        with ThreadPoolExecutor(w) as ex:
            for tk, row, err in ex.map(fundamentals.fetch_one, need):
                if row:
                    got[tk] = row
        log(f"  fundamentals {len(got)}/{len(tickers)}")
        if len(tickers) - len(got) > 300:   # Yahoo is blocking, one-by-one retries would take too long
            break
    return got


def fetch_timed(tickers, seconds=EXTRA_SECONDS, workers=4, batch=20):
    """({ticker: fundamentals}, [tickers not checked]). Stops when time is up or Yahoo starts refusing."""
    got, skipped, end, done = {}, [], time.monotonic() + seconds, 0
    with ThreadPoolExecutor(workers) as ex:
        while done < len(tickers) and time.monotonic() < end:
            part = tickers[done:done + batch]
            done += len(part)
            refused = 0
            for tk, row, err in ex.map(lambda t: fundamentals.fetch_one(t, tries=1), part):
                if row:
                    got[tk] = row
                elif err != "no data":
                    skipped.append(tk)
                    refused += 1
            if refused > len(part) / 2:
                log("  Yahoo started refusing, stopping here")
                break
    return got, skipped + tickers[done:]


def score(f, px):
    ok, bad = [], []
    for name, fn in CHECKS:
        try:
            (ok if fn(f, px) else bad).append(name)
        except (KeyError, TypeError, ZeroDivisionError):
            pass
    n = len(ok) + len(bad)
    return (round(100 * len(ok) / n) if n >= MIN_CHECKS else None), ok, bad


def main():
    uni = load("universe.json")
    caps = load("mcap.json")
    names = {t.replace(".", "-"): v for t, v in uni.items()}
    quotes, complete = screen_all()
    unchecked = None
    quotes = {t: q for t, q in quotes.items() if t in names} if names else quotes
    rated = {t: r for t, q in quotes.items() if (r := rating(q)) is not None}
    log(f"screener: {len(quotes)} stocks, {len(rated)} with an analyst rating")
    if rated:
        scanned, source = len(quotes), "all"
        cand = sorted(t for t, r in rated.items() if r <= MAX_MEAN)
        funds = fetch_many(cand)
        # the screener leaves the rating out for some covered stocks, so look those up directly
        blank = sorted((t for t in quotes if t not in rated), key=lambda t: -(quotes[t].get("marketCap") or 0))
        log(f"checking {len(blank)} stocks the screener gave no rating for, largest first")
        extra, skipped = fetch_timed(blank)
        unchecked = {"n": len(skipped), "max": max((quotes[t].get("marketCap") or 0 for t in skipped), default=0)}
        log(f"  checked {len(extra)}, not checked {unchecked}")
        found = {t: f["recm"] for t, f in extra.items() if f.get("recm") and f.get("nan")}
        hits = [t for t, m in found.items() if m <= MAX_MEAN]
        log(f"  {len(found)} of them have a rating, {len(hits)} at {MAX_MEAN} or better")
        rated.update(found)
        funds.update({t: extra[t] for t in hits})
        cand = sorted(cand + hits)
    else:
        log("no ratings from the screener, looking up $2B+ stocks one by one")
        pool = sorted(t for t in names if (caps.get(t.replace("-", ".")) or [0])[0] >= FALLBACK_MCAP)
        funds = fetch_many(pool)
        scanned, source, complete = len(funds), "2b", len(funds) >= .9 * len(pool)
        if len(funds) < 200:
            raise SystemExit("Yahoo refused the scan, keeping the previous results")
        cand = [t for t in pool if t in funds]

    cache = load("fundamentals.json")
    rows = []
    for t in cand:
        live, q = funds.get(t), quotes.get(t, {})
        f = live or cache.get(t.replace("-", ".")) or cache.get(t) or {}
        # the detailed page is more precise than the screener's rounded rating, so it decides when we have it
        mean = (live or {}).get("recm") or rated.get(t)
        key = (live or {}).get("rec")
        if not mean or mean > MAX_MEAN or (key and key not in ("strong_buy", "none")):
            continue
        px = q.get("regularMarketPrice") or f.get("px")
        if not px:
            continue
        s, ok, bad = score(f, px)
        meta = names.get(t, {})
        row = {"tk": t, "nm": meta.get("nm") or f.get("nm") or q.get("shortName") or t, "ix": meta.get("ix", []),
               "px": round(px, 2), "chg": q.get("regularMarketChangePercent"), **{k: f[k] for k in KEEP if f.get(k) is not None}}
        row["mean"] = round(mean, 2)
        row["mc"] = q.get("marketCap") or f.get("mc")
        if row["chg"] is not None:
            row["chg"] = round(row["chg"], 2)
        row.pop("recm", None)
        if f.get("tgt"):
            row["up"] = round((f["tgt"] / px - 1) * 100, 1)
        row.update({"score": s, "pass": ok, "fail": bad})
        if not live:
            row["old"] = f.get("at") or "-"
        rows.append(row)
    if not rows:
        raise SystemExit("no strong-buy stocks found, keeping the previous results")
    rows.sort(key=lambda r: (-(r["score"] if r["score"] is not None else -1), -(r.get("nan") or 0)))
    out = {"at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "scanned": scanned, "rated": len(rated) or scanned,
           "source": source, "complete": complete, "unchecked": unchecked, "rows": rows}
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    log(f"done: {len(rows)} strong-buy stocks out of {scanned}")


if __name__ == "__main__":
    main()
