"""家庭財務 app 用的 ETF 狀態（公開資料，沒有任何金額）：配息有沒有砍半、除息後填息了沒。→ out/income_status.json
砍半：這次 ≤ 上次一半（債券：少 20% 以上，算連續次數）。填息：除息後收盤價回到除息前一天的收盤價。"""
import datetime as dt, json, os, time, requests
ROOT = os.path.dirname(os.path.abspath(__file__))
START = (dt.date.today() - dt.timedelta(days=400)).isoformat()
H = {"Authorization": "Bearer " + os.environ["FINMIND_TOKEN"]} if os.environ.get("FINMIND_TOKEN") else {}

def g(ds, sid):
    for i in range(3):
        r = requests.get("https://api.finmindtrade.com/api/v4/data", headers=H, timeout=60,
                         params={"dataset": ds, "data_id": sid, "start_date": START})
        if r.ok and r.json().get("status") == 200: return r.json()["data"]
        time.sleep(5 * (i + 1))
    raise RuntimeError(f"{ds} {sid} HTTP {r.status_code}")

out, asof = {}, None
for sid, _ in json.load(open(os.path.join(ROOT, "holdings.json"), encoding="utf-8"))["holdings"]:
    px = sorted((r["date"], r["close"]) for r in g("TaiwanStockPrice", sid) if r["close"] > 0)
    res = sorted((r["date"], r["before_price"], r["stock_and_cache_dividend"]) for r in g("TaiwanStockDividendResult", sid) if r["date"] <= px[-1][0])
    ratio, cut = (.8 if sid.endswith("B") else .5), 0
    for a, b in zip(reversed(res[:-1]), reversed(res)):
        if b[2] <= a[2] * ratio + 1e-9: cut += 1
        else: break
    ex, before, amt = res[-1]
    after = [p for p in px if p[0] >= ex]
    hit = next((k + 1 for k, p in enumerate(after) if p[1] >= before - 1e-9), None)
    out[sid] = {"ex": ex, "amt": amt, "prev": res[-2][2], "cut": cut, "before": before, "px": px[-1][1], "fill": hit}
    asof = min(asof or px[-1][0], px[-1][0])
fx = None
try:  # 匯率提醒：美元兌台幣 vs 過去 240 個交易日平均；抓不到就留空，不影響其他欄位
    START = (dt.date.today() - dt.timedelta(days=500)).isoformat()
    r = sorted((x["date"], (x["spot_buy"] + x["spot_sell"]) / 2) for x in g("TaiwanExchangeRate", "USD") if x["spot_buy"] > 0)
    if len(r) >= 240: fx = {"d": r[-1][0], "px": round(r[-1][1], 2), "ma": round(sum(x[1] for x in r[-240:]) / 240, 2)}
except Exception as e:  # noqa: BLE001
    print("fx skipped", e)
json.dump({"asof": asof, "etf": out, "fx": fx}, open(os.path.join(ROOT, "..", "out", "income_status.json"), "w"), ensure_ascii=False)
print(asof, out)
