"""收息行事曆：每檔 ETF 的最後買進日、除息日、入帳日 → ICS + JSON。
資料：FinMind TaiwanStockDividend（公開資料，可不帶 token）。
FinMind 的 date 是基準日、AnnouncementDate 對 ETF 是空的，所以不放公告日。
已公告的照實寫；還沒公告的，用去年同一期的日期 +1 年推估，標「預估」。
只寫代號、日期、每單位配息，不含任何個人金額。"""
import json, os, datetime as dt, hashlib, requests, pandas as pd
ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "..", "out")
H = {"Authorization": "Bearer " + os.environ["FINMIND_TOKEN"]} if os.environ.get("FINMIND_TOKEN") else {}
TODAY = dt.date.today()
HORIZON = dt.date(TODAY.year + 1, 12, 31)

# 證交所休市日（2026、2027；與 forced_flow mail_gate.py 同一份，2028 公告後要補）
CLOSED = set("""2026-01-01 2026-02-12 2026-02-13 2026-02-16 2026-02-17 2026-02-18 2026-02-19 2026-02-20 2026-02-27 2026-04-03 2026-04-06 2026-05-01 2026-06-19 2026-09-25 2026-09-28 2026-10-09 2026-10-26 2026-12-25 2027-01-01 2027-02-02 2027-02-03 2027-02-04 2027-02-05 2027-02-08 2027-02-09 2027-02-10 2027-03-01 2027-04-05 2027-04-06 2027-04-30 2027-06-09 2027-09-15 2027-09-28 2027-10-11 2027-10-25 2027-12-24 2027-12-31""".split())

def d(x):
    try: return dt.date.fromisoformat(str(x)[:10])
    except Exception: return None

def prev_weekday(x):
    x -= dt.timedelta(days=1)
    while x.weekday() >= 5 or x.isoformat() in CLOSED: x -= dt.timedelta(days=1)
    return x

def shift_year(x, n=1):
    try: y = x.replace(year=x.year + n)
    except ValueError: y = x.replace(year=x.year + n, day=28)
    while y.weekday() >= 5 or y.isoformat() in CLOSED: y += dt.timedelta(days=1)
    return y

def fetch(sid):
    r = requests.get("https://api.finmindtrade.com/api/v4/data",
        params={"dataset": "TaiwanStockDividend", "data_id": sid,
                "start_date": str(TODAY.year - 1) + "-01-01"}, headers=H, timeout=60)
    return pd.DataFrame(r.json().get("data", []))

events, rows, missing = [], [], []
hold = json.load(open(os.path.join(ROOT, "holdings.json"), encoding="utf-8"))["holdings"]
for sid, name in hold:
    df = fetch(sid)
    if df.empty:
        missing.append(sid); continue
    real = []
    for _, r in df.iterrows():
        ex = d(r.get("CashExDividendTradingDate")); pay = d(r.get("CashDividendPaymentDate"))
        amt = float(r.get("CashEarningsDistribution") or 0) + float(r.get("CashStatutorySurplus") or 0)
        if not ex or amt <= 0: continue
        real.append({"code": sid, "name": name, "ex": ex, "pay": pay,
                     "amt": round(amt, 4), "est": False})
    real.sort(key=lambda e: e["ex"])
    # 去重（同一除息日）
    seen, uniq = set(), []
    for e in real:
        if e["ex"] in seen: continue
        seen.add(e["ex"]); uniq.append(e)
    allp = list(uniq)
    last_ex = max((e["ex"] for e in uniq), default=TODAY)
    last_amt = uniq[-1]["amt"] if uniq else None
    # 推估：拿已知的每一期 +1、+2 年，只留在最後已知除息日之後、HORIZON 之前
    for n in (1, 2):
        for e in uniq:
            ex2 = shift_year(e["ex"], n)
            if ex2 <= last_ex + dt.timedelta(days=10) or ex2 > HORIZON: continue
            if any(abs((ex2 - p["ex"]).days) < 15 for p in allp): continue
            allp.append({"code": sid, "name": name, "ex": ex2, "pay": shift_year(e["pay"], n) if e["pay"] else None,
                         "amt": last_amt, "est": True})
    for e in sorted(allp, key=lambda e: e["ex"]):
        if e["ex"] < dt.date(TODAY.year, 1, 1): continue
        e["last_buy"] = prev_weekday(e["ex"])
        rows.append(e)

def esc(s): return s.replace(",", "\\,").replace(";", "\\;")
L = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//income-calendar//TW", "CALSCALE:GREGORIAN",
     "X-WR-CALNAME:收息行事曆（範例組合）", "X-WR-TIMEZONE:Asia/Taipei",
     "REFRESH-INTERVAL;VALUE=DURATION:PT12H", "X-PUBLISHED-TTL:PT12H"]
stamp = dt.datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
for e in rows:
    tag = "（預估）" if e["est"] else ""
    amt = f"每單位約 {e['amt']} 元" if e["amt"] else "金額未產出"
    note = ("還沒公告，日期是用去年同一期推的，公告後會自動更新。" if e["est"] else "已公告。") + \
           " 資料：FinMind TaiwanStockDividend。範例組合，可自行修改，非投資建議。"
    items = [("最後買進日", e["last_buy"]), ("除息", e["ex"]), ("入帳", e["pay"])]
    for kind, day in items:
        if not day or day < TODAY - dt.timedelta(days=400): continue
        uid = hashlib.md5(f"{e['code']}{e['ex']}{kind}".encode()).hexdigest() + "@income-cal"
        alarm = kind in ("最後買進日", "入帳")
        L += ["BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{stamp}",
              f"DTSTART;VALUE=DATE:{day:%Y%m%d}", f"DTEND;VALUE=DATE:{day + dt.timedelta(days=1):%Y%m%d}",
              f"SUMMARY:{esc(f'{e['code']} {kind}{tag}')}",
              f"DESCRIPTION:{esc(f'{e['name']}｜除息 {e['ex']}｜入帳 {e['pay'] or '未產出'}｜{amt}｜{note}')}"]
        if alarm:
            L += ["BEGIN:VALARM", "ACTION:DISPLAY", "TRIGGER:-PT15H",
                  f"DESCRIPTION:{esc(e['code'] + ' ' + kind)}", "END:VALARM"]
        L += ["END:VEVENT"]
L.append("END:VCALENDAR")
os.makedirs(OUT, exist_ok=True)
open(os.path.join(OUT, "income_calendar.ics"), "w", encoding="utf-8", newline="\r\n").write("\n".join(L) + "\n")
js = [{k: (str(v) if isinstance(v, dt.date) else v) for k, v in e.items()} for e in rows]
json.dump({"updated": str(TODAY), "missing": missing, "events": js},
          open(os.path.join(OUT, "income_calendar.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"{len(rows)} 期, 未產出: {missing or '無'}")
for e in rows: print(e["code"], e["ex"], e["pay"], e["amt"], "預估" if e["est"] else "")
