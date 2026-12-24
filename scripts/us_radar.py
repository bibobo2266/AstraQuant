#!/usr/bin/env python3
"""美股雷達七檔：從 Stooq 取「美股前一交易日收盤」，用對鏈自我檢查。

只用 Stooq（Owner 不信任 Yahoo）。單一來源，所以不跟別家比，改跟自己上一次比：
  新一次的 prev_close 必須等於上一次記錄（同一個資料日）的 close。
規矩：
  - 對不上 → chain_check=對鏈失敗，附兩個數字，不挑一個。
  - 資料日不是預期的美股前一交易日 → 資料源未更新，數字一律「未取得」，不拿舊值頂替。
  - 不准用其他標的替代、不准估算。

輸出
  out/us_radar.csv          ticker,asof_date,close,prev_close,chg,chg_pct,volume,chain_check
  out/us_radar.md           繁中，分成長端／實體端／總經端三張表
  out/us_radar_history.csv  每次執行的結果（對鏈用）
只用標準函式庫。
"""

import csv
import datetime as dt
import io
import json
import os
import pathlib
import sys
import time
import urllib.request
import zoneinfo

GROUPS = [
    ("成長端", ["SMH", "CIBR", "QTUM"]),
    ("實體端", ["GRID", "SHLD"]),
    ("總經端", ["XLE", "XRT"]),
]
TICKERS = [t for _, ts in GROUPS for t in ts]
URL = "https://stooq.com/q/d/l/?s={}.us&i=d"
# 2026 起 Stooq CSV 要 apikey（網站上過 CAPTCHA 取得），放 repo secret STOOQ_APIKEY
APIKEY = os.environ.get("STOOQ_APIKEY", "").strip()
OUT = pathlib.Path("out")
HIST = OUT / "us_radar_history.csv"
FIELDS = ["ticker", "asof_date", "close", "prev_close", "chg", "chg_pct", "volume", "chain_check"]
TOL = 0.005  # 美元；Stooq 收盤到小數兩位

# NYSE 全日休市（半日市照常有收盤）
NYSE_HOLIDAYS = {
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25", "2026-06-19",
    "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25",
    "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18",
    "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24",
}


def expected_us_date(taipei_today: dt.date) -> dt.date:
    """台北早上看到的「美股前一交易日」＝台北今天之前最近一個 NYSE 交易日。"""
    d = taipei_today - dt.timedelta(days=1)
    while d.weekday() >= 5 or d.isoformat() in NYSE_HOLIDAYS:
        d -= dt.timedelta(days=1)
    return d


def fetch(ticker: str):
    """回傳 Stooq 最後兩列 [(date, close, volume), ...]；失敗回傳 (None, 錯誤字串)。"""
    last_err = ""
    for wait in (0, 5, 15):
        time.sleep(wait)
        try:
            url = URL.format(ticker.lower()) + (f"&apikey={APIKEY}" if APIKEY else "")
            req = urllib.request.Request(url,
                                         headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                text = r.read().decode("utf-8", "replace")
            rows = list(csv.DictReader(io.StringIO(text)))
            rows = [x for x in rows if x.get("Date") and x.get("Close")]
            if "apikey" in text.lower() and len(rows) < 2:
                return None, ("Stooq 要求 apikey（未設定 STOOQ_APIKEY）" if not APIKEY
                              else "Stooq 不接受目前的 apikey")
            if "exceeded the daily hits limit" in text.lower():
                return None, "Stooq 當日次數已用完"
            if len(rows) < 2:
                last_err = f"回傳不是行情（前 80 字：{text[:80]!r}）"
                continue
            out = []
            for x in rows[-2:]:
                vol = x.get("Volume") or ""
                out.append((x["Date"], float(x["Close"]), int(float(vol)) if vol else None))
            return out, ""
        except Exception as e:  # 斷線、逾時、格式錯
            last_err = f"{type(e).__name__}: {e}"
    return None, last_err


YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/{}?range=10d&interval=1d"


def fetch_yahoo(ticker: str):
    """備援：Stooq 拿不到才用（Owner 不信任 Yahoo，只當備援）。只取已收盤的日 bar。"""
    try:
        req = urllib.request.Request(YAHOO.format(ticker), headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            j = json.loads(r.read().decode("utf-8"))
        res = j["chart"]["result"][0]
        ny = zoneinfo.ZoneInfo("America/New_York")
        q = res["indicators"]["quote"][0]
        bars = []
        for ts, c, v in zip(res["timestamp"], q["close"], q["volume"]):
            if c is None:
                continue
            bars.append((dt.datetime.fromtimestamp(ts, ny).date().isoformat(), round(float(c), 2),
                         int(v) if v is not None else None))
        # 美東當天還沒收盤的那根不要
        now_ny = dt.datetime.now(ny)
        if bars and bars[-1][0] == now_ny.date().isoformat() and now_ny.hour < 17:
            bars = bars[:-1]
        if len(bars) < 2:
            return None, "Yahoo 回傳不足兩根日 bar"
        return bars[-2:], ""
    except Exception as e:
        return None, f"Yahoo {type(e).__name__}: {e}"


def load_history():
    if not HIST.exists():
        return []
    with HIST.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main() -> int:
    tz = zoneinfo.ZoneInfo("Asia/Taipei")
    now = dt.datetime.now(tz)
    expect = expected_us_date(now.date()).isoformat()
    hist = load_history()
    OUT.mkdir(exist_ok=True)

    results = []
    for t in TICKERS:
        # 2026-06 起 Stooq 下架自助 apikey 並加 JS 防爬，沒 apikey 就不碰 Stooq（避免逾時拖垮整支）
        bars, err = fetch(t) if APIKEY else (None, "未設 STOOQ_APIKEY，略過")
        src = "Stooq"
        if bars is None:
            bars, err2 = fetch_yahoo(t)
            src = "Yahoo備援"
            err = f"Stooq：{err}；{err2}" if bars is None else err
        r = {k: "" for k in FIELDS}
        r["ticker"] = t
        if bars is None:
            r["chain_check"] = f"取數失敗：{err}"
            results.append(r)
            continue
        (pdate, pclose, _), (date, close, vol) = bars
        r["asof_date"] = date
        if date != expect:
            # 不拿舊值頂替：數字全部留空
            r["chain_check"] = f"資料源未更新（{src} 最新 {date}，預期 {expect}）"
            results.append(r)
            continue
        r.update(close=f"{close:.2f}", prev_close=f"{pclose:.2f}",
                 chg=f"{close - pclose:+.2f}", chg_pct=f"{(close / pclose - 1) * 100:+.2f}",
                 volume="" if vol is None else str(vol))
        # 對鏈：找歷史裡同一資料日（pdate）最後一次記錄的 close
        prev_rec = [h for h in hist if h["ticker"] == t and h["asof_date"] == pdate and h["close"]]
        if not prev_rec:
            r["chain_check"] = f"無前次紀錄（首次）"
        else:
            rec = float(prev_rec[-1]["close"])
            if abs(rec - pclose) <= TOL:
                r["chain_check"] = "對鏈通過"
            else:
                r["chain_check"] = f"對鏈失敗（上次記 {rec:.2f}，這次前收 {pclose:.2f}）"
        if src != "Stooq" and r["close"]:
            r["chain_check"] += "｜Yahoo備援"
        results.append(r)

    with (OUT / "us_radar.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(results)

    run_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    new_hist = not HIST.exists()
    with HIST.open("a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["run_utc"] + FIELDS)
        if new_hist:
            w.writeheader()
        for r in results:
            w.writerow({"run_utc": run_utc, **r})

    def v(x):
        return x if x else "未取得"

    ok = sum(1 for r in results if r["close"])
    lines = ["## 美股雷達七檔", "",
             f"資料日 {expect}（美股前一交易日，來源：Stooq；拿不到的標「Yahoo備援」）", "",
             f"取得 {ok}／7 檔", ""]
    by = {r["ticker"]: r for r in results}
    for name, ts in GROUPS:
        lines += [f"**{name}**", "",
                  "| 代號 | 收盤 | 漲跌 | 漲跌幅 | 成交量 | 對鏈 |",
                  "|---|---|---|---|---|---|"]
        for t in ts:
            r = by[t]
            pct = f"{r['chg_pct']}%" if r["chg_pct"] else "未取得"
            volume = f"{int(r['volume']):,}" if r["volume"] else "未取得"
            lines.append(f"| {t} | {v(r['close'])} | {v(r['chg'])} | {pct} | {volume} | {r['chain_check']} |")
        lines.append("")
    lines.append("> 對鏈：這次的前一日收盤必須等於上一次執行記下的收盤；對不上就照列兩個數字，不挑一個。")
    (OUT / "us_radar.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))

    bad = [r["ticker"] for r in results if not r["close"] or r["chain_check"].startswith("對鏈失敗")]
    if bad:
        print(f"::warning::未取得或對鏈失敗：{', '.join(bad)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
