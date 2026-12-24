#!/usr/bin/env python3
"""把 minervini_picks 的 out/night_session.md 過濾成可公開的版本。

為什麼要過濾：AstraQuant 是 public repo。原檔裡的迴歸斜率 0.514、R² 0.559、
殘差標準差 0.373%、方向命中率分級、價差分級的 n 與平均報酬，都是 owner 自己
用私有資料驗出來的研究常數。這些常數不隨每日變動，寫在 Cowork 的 prompt 裡
即可，不需要每天從公開檔案讀。公開檔只放當日點位。

保留：資料日、收盤／漲跌／高低／成交量、價差點數、一口賺賠、警示旗標。
移除：所有歷史統計常數、開盤參考整段、盤中延續性註記。

輸入  source/out/night_session.md
輸出  out/night_session.md
"""

import datetime
import json
import pathlib
import re
import sys
import zoneinfo

SRC = pathlib.Path("source/out/night_session.md")
DST = pathlib.Path("out/night_session.md")
STATUS = pathlib.Path("out/night_session_status.json")

# stage 給下游分辨三件事（12/24 事故：三種情況在下游看起來都只是「資料日不是今天」）：
#   ok               轉出成功，資料日＝今天
#   source_no_data   上游有跑，但它自己說夜盤資料未取得（來源真的沒資料／抓取失敗）
#   upstream_stale   上游沒跑或沒成功寫入（來源檔資料日不是今天）
#   mirror_error     本支轉出時出錯
# 「轉出沒跑」不會寫檔，下游看 last_attempt_utc 不是今天早上就知道。


def _now_utc() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_status(stage: str, ok: bool, asof, error: str = "") -> None:
    prev = {}
    if STATUS.exists():
        try:
            prev = json.loads(STATUS.read_text(encoding="utf-8"))
        except Exception:
            prev = {}
    now = _now_utc()
    STATUS.write_text(json.dumps({
        "last_attempt_utc": now,
        "last_success_utc": now if ok else prev.get("last_success_utc"),
        "asof_date": asof,
        "stage": stage,
        "ok": ok,
        "error": error,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_unavailable(reason: str) -> None:
    DST.write_text(
        "## 台指夜盤\n\n**夜盤資料未取得。**\n\n"
        f"原因：{reason}\n\n"
        "> 本節無資料時不提供任何點位或方向。\n", encoding="utf-8")

# 這些一出現就代表進入研究常數區，之後的內容一律不要（旗標除外）。
STOP_MARKERS = ("**開盤參考**", "關於盤中延續性")
# 單行封鎖：價差分級的歷史統計。
DROP_PREFIXES = ("歷史上落在",)


def main() -> int:
    DST.parent.mkdir(parents=True, exist_ok=True)
    if not SRC.exists():
        write_unavailable("讀不到上游檔案（轉出步驟錯誤）。")
        write_status("mirror_error", False, None, f"找不到 {SRC}")
        print(f"找不到 {SRC}", file=sys.stderr)
        return 0

    text = SRC.read_text(encoding="utf-8")

    # 未取得：原封不動轉出，但不轉內部除錯步驟（那是給 owner 看的）。
    if "夜盤資料未取得" in text:
        head = [ln for ln in text.splitlines() if not ln.startswith("> 1.")
                and not ln.startswith("> 2.") and not ln.startswith("> 3.")
                and not ln.startswith("> 檢查順序")]
        DST.write_text("\n".join(head).rstrip() + "\n", encoding="utf-8")
        m0 = re.search(r"資料日 (\d{4}-\d{2}-\d{2})", text)
        write_status("source_no_data", False, m0.group(1) if m0 else None,
                     "上游有跑，但上游判定夜盤資料未取得")
        print("轉出：未取得")
        return 0

    # 來源檔可能是昨天成功、今天失敗留下的殘檔——它長得完全像今天的。
    # 上游有同樣的檢查，但公開檔是第二層，不能信任上游一定跑過。
    m = re.search(r"資料日 (\d{4}-\d{2}-\d{2})", text)
    today = datetime.datetime.now(zoneinfo.ZoneInfo("Asia/Taipei")).date()
    if not m or datetime.date.fromisoformat(m.group(1)) != today:
        got = m.group(1) if m else "無法辨識"
        write_unavailable(f"上游今天沒有產出（來源檔資料日為 {got}，不等於今天 {today}）。")
        write_status("upstream_stale", False, got if m else None,
                     f"來源檔資料日 {got} ≠ 今天 {today}")
        print(f"轉出：未取得（來源檔 {got}，今天 {today}）")
        return 0

    out, stopped = [], False
    for line in text.splitlines():
        s = line.strip()
        if any(m in s for m in STOP_MARKERS):
            stopped = True
        if stopped:
            # 停止之後只補收警示旗標，其餘全丟。
            if s.startswith("> ⚠️"):
                out.append(line)
            continue
        if any(s.startswith(p) for p in DROP_PREFIXES):
            continue
        if s == "---":
            continue
        out.append(line)

    # 收斂連續空行
    cleaned, blank = [], False
    for line in out:
        if not line.strip():
            if blank:
                continue
            blank = True
        else:
            blank = False
        cleaned.append(line)

    body = "\n".join(cleaned).rstrip()
    if "夜盤 05:00 收盤" not in body:
        write_unavailable("轉出時找不到收盤價（上游檔格式可能改了）。")
        write_status("mirror_error", False, str(today), "過濾後找不到「夜盤 05:00 收盤」")
        print("過濾後找不到收盤價，拒絕輸出殘缺檔", file=sys.stderr)
        return 0

    DST.write_text(body + "\n", encoding="utf-8")
    write_status("ok", True, str(today))
    print(body)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
