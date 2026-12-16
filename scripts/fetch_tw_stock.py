#!/usr/bin/env python3
"""
每日自動抓取台股公開盤後資料並更新 data.json
資料來源（全為免 API Key 官方公開端點）：
1. 證交所 MI_INDEX（加權指數與成交金額）
2. 證交所 BFI82U（上市三大法人買賣超金額）
3. 證交所 OpenAPI STOCK_DAY_ALL（上市個股收盤價與漲跌）
4. 證交所基本市況報導 all_etf.txt（上市櫃全市場 ETF 市價、預估淨值與折溢價）
5. 櫃買中心 OpenAPI（櫃買指數與上櫃個股收盤價）
"""

import json
import ssl
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

TZ_TW = timezone(timedelta(hours=8))
DATA_FILE = Path(__file__).resolve().parent.parent / "data.json"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; TWStockDashboard/1.0)",
    "Accept": "application/json, text/plain, */*",
}


def fetch_json(url: str, timeout: int = 20):
    ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw)


def to_float(val):
    if val is None:
        return None
    s = str(val).strip().replace(",", "").replace("+", "").replace("%", "")
    if not s or s in ("--", "-", "X", "未結出", "N/A"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def find_latest_twse_mi_index(max_lookback_days: int = 7):
    now = datetime.now(TZ_TW)
    for offset in range(max_lookback_days):
        d = now - timedelta(days=offset)
        if d.weekday() >= 5:
            continue
        ymd = d.strftime("%Y%m%d")
        url = f"https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={ymd}&type=ALLBUT0999&response=json"
        try:
            payload = fetch_json(url)
            if payload.get("stat") == "OK" and payload.get("tables"):
                return ymd, payload
        except Exception as exc:
            print(f"[MI_INDEX] {ymd} 略過：{exc}")
    return None, None


def update_taiex_from_mi_index(data: dict, ymd: str, payload: dict):
    tables = payload.get("tables", [])
    taiex_val = taiex_chg = taiex_pct = None
    turnover_yi = None

    for tbl in tables:
        title = str(tbl.get("title", ""))
        rows = tbl.get("data", [])
        if "價格指數" in title or "指數" in title:
            for row in rows:
                if row and "發行量加權股價指數" in str(row[0]):
                    taiex_val = to_float(row[1])
                    sign_str = str(row[2])
                    chg_abs = to_float(row[3])
                    pct_abs = to_float(row[4])
                    is_neg = "-" in sign_str or "green" in sign_str.lower()
                    if chg_abs is not None:
                        taiex_chg = -abs(chg_abs) if is_neg else abs(chg_abs)
                    if pct_abs is not None:
                        taiex_pct = -abs(pct_abs) if is_neg else abs(pct_abs)
                    break
        if "大盤統計資訊" in title or "成交統計" in title:
            for row in rows:
                if row and "總計" in str(row[0]):
                    amt = to_float(row[1])
                    if amt is not None:
                        turnover_yi = round(amt / 1e8, 2)
                    break

    if taiex_val is not None:
        for idx in data.get("indices", []):
            if idx.get("id") == "taiex":
                idx["value"] = round(taiex_val, 2)
                if taiex_chg is not None:
                    idx["change"] = round(taiex_chg, 2)
                if taiex_pct is not None:
                    idx["changePct"] = round(taiex_pct, 2)
                if turnover_yi is not None:
                    idx["subInfo"] = f"成交金額 {turnover_yi:,.2f} 億元"
                spark = idx.get("sparkline", [])
                if not spark or spark[-1] != idx["value"]:
                    spark = (spark + [idx["value"]])[-8:]
                    idx["sparkline"] = spark
                print(f"[TAIEX] 已更新 ({ymd}): {idx['value']} ({idx['change']:+.2f})")
                break


def update_institutional_twse(data: dict, ymd: str):
    url = f"https://www.twse.com.tw/rwd/zh/fund/BFI82U?dayDate={ymd}&response=json"
    try:
        payload = fetch_json(url)
        if payload.get("stat") != "OK":
            return
        rows = payload.get("data", [])
        foreign = trust = dealer = total = 0.0
        for row in rows:
            name = str(row[0])
            net = to_float(row[3])
            if net is None:
                continue
            net_yi = net / 1e8
            if "外資及陸資" in name:
                foreign += net_yi
            elif "投信" in name:
                trust += net_yi
            elif "自營商" in name:
                dealer += net_yi
            elif "合計" in name:
                total = net_yi
        if total == 0.0:
            total = foreign + trust + dealer
        date_fmt = f"{ymd[:4]}/{ymd[4:6]}/{ymd[6:]}"
        data["institutional"]["twse"] = {
            "label": f"{date_fmt} 上市集中市場盤後（單位：新台幣億元）",
            "total": round(total, 2),
            "foreign": round(foreign, 2),
            "trust": round(trust, 2),
            "dealer": round(dealer, 2),
        }
        print(f"[BFI82U] 三大法人已更新 ({date_fmt}): 合計 {total:+.2f} 億")
    except Exception as exc:
        print(f"[BFI82U] 更新失敗：{exc}")


def update_stocks(data: dict):
    quote_map = {}
    # 1. TWSE 上市全市場
    try:
        rows = fetch_json("https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL")
        for r in rows:
            code = str(r.get("Code", "")).strip()
            close_p = to_float(r.get("ClosingPrice"))
            chg = to_float(r.get("Change"))
            if code and close_p is not None:
                prev = close_p - (chg or 0.0)
                pct = round((chg / prev) * 100, 2) if (chg is not None and prev > 0) else 0.0
                quote_map[code] = (close_p, chg or 0.0, pct)
    except Exception as exc:
        print(f"[TWSE STOCK_DAY_ALL] 略過：{exc}")

    # 2. TPEx 上櫃全市場
    try:
        rows = fetch_json("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_quotes")
        for r in rows:
            code = str(r.get("SecuritiesCompanyCode", "")).strip()
            close_p = to_float(r.get("Close"))
            chg = to_float(r.get("Change"))
            if code and close_p is not None:
                prev = close_p - (chg or 0.0)
                pct = round((chg / prev) * 100, 2) if (chg is not None and prev > 0) else 0.0
                quote_map[code] = (close_p, chg or 0.0, pct)
    except Exception as exc:
        print(f"[TPEx quotes] 略過：{exc}")

    updated = 0
    for st in data.get("stocks", []):
        code = str(st.get("code", "")).strip()
        if code in quote_map:
            p, c, pct = quote_map[code]
            st["price"] = round(p, 2)
            st["change"] = round(c, 2)
            st["changePct"] = round(pct, 2)
            updated += 1
    print(f"[STOCKS] 已更新 {updated} 檔個股收盤價")


def update_etfs_from_mis(data: dict):
    url = "https://mis.twse.com.tw/stock/data/all_etf.txt"
    try:
        payload = fetch_json(url)
        etf_map = {}
        for group in payload.get("a1", []):
            for item in group.get("msgArray", []):
                code = str(item.get("a", "")).strip()
                price = to_float(item.get("e"))
                nav = to_float(item.get("f"))
                prev_nav = to_float(item.get("h"))
                date_raw = str(item.get("i", "")).strip()
                if code and price and price > 0 and nav and nav > 0:
                    prem_amt = round(price - nav, 2)
                    prem_pct = round(((price / nav) - 1.0) * 100.0, 2)
                    nav_chg_pct = round(((nav / prev_nav) - 1.0) * 100.0, 2) if (prev_nav and prev_nav > 0) else 0.0
                    etf_map[code] = {
                        "price": round(price, 2),
                        "nav": round(nav, 2),
                        "premiumAmt": prem_amt,
                        "premiumPct": prem_pct,
                        "navChangePct": nav_chg_pct,
                        "date": f"{date_raw[:4]}/{date_raw[4:6]}/{date_raw[6:]}" if len(date_raw) == 8 else "",
                    }

        updated = 0
        for e in data.get("etfs", []):
            code = str(e.get("code", "")).strip()
            if code in etf_map:
                info = etf_map[code]
                old_p = e.get("price")
                if old_p and old_p > 0 and old_p != info["price"]:
                    e["priceChangePct"] = round(((info["price"] / old_p) - 1.0) * 100.0, 2)
                e["price"] = info["price"]
                e["nav"] = info["nav"]
                e["navChangePct"] = info["navChangePct"]
                e["premiumAmt"] = info["premiumAmt"]
                e["premiumPct"] = info["premiumPct"]
                spark = e.get("sparkline", [])
                if not spark or spark[-1] != info["price"]:
                    e["sparkline"] = (spark + [info["price"]])[-12:]
                if info["date"]:
                    rec = {
                        "date": info["date"],
                        "price": info["price"],
                        "nav": info["nav"],
                        "pct": f"{info['premiumPct']:+.2f}%",
                    }
                    recent = e.get("recentPremiums", [])
                    if not recent or recent[0].get("date") != info["date"]:
                        e["recentPremiums"] = ([rec] + recent)[:7]
                updated += 1
        print(f"[ETF] 已更新 {updated} 檔 ETF 市價、淨值與折溢價")
    except Exception as exc:
        print(f"[ETF all_etf.txt] 略過：{exc}")


def main():
    if not DATA_FILE.exists():
        raise FileNotFoundError(f"找不到 {DATA_FILE}")

    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    ymd, mi_payload = find_latest_twse_mi_index()
    if ymd and mi_payload:
        update_taiex_from_mi_index(data, ymd, mi_payload)
        update_institutional_twse(data, ymd)

    update_stocks(data)
    update_etfs_from_mis(data)

    now_tw = datetime.now(TZ_TW).strftime("%Y/%m/%d %H:%M")
    data.setdefault("schedule", {})
    data["schedule"]["lastUpdated"] = now_tw
    data["schedule"]["sourceMode"] = "自動同步"

    DATA_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[DONE] data.json 已於 {now_tw} (UTC+8) 完成更新")


if __name__ == "__main__":
    main()
