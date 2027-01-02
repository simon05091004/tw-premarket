"""
iPad 財經儀表板（docs/dashboard.html）的資料彙整。不呼叫 Claude API，不花錢。

    python -m premarket.dashboard                 # 抓資料，寫 docs/data/dashboard.json
    python -m premarket.dashboard --min-age 25    # 25 分鐘內更新過就跳過

來源：
  證交所 MIS        加權、櫃買、自選股的盤中報價
  期交所開放 API    台指期日盤／夜盤、三大法人未平倉。每日一筆，不是盤中即時
  Yahoo Finance     國際指數、匯率、商品，以及所有走勢線
  CNN               恐懼與貪婪指數
  docs/data 的 payload 與 docs/*.md   外資買賣超、融資、類股、一句話總結

期交所刻意不用 fetch.py 那支 futDataDown：2027-01 起 www.taifex.com.tw 加了
Cloudflare 人機驗證，程式一律收到 403。openapi.taifex.com.tw 是官方給程式用的。

單一來源失敗不中斷：沿用上一份 dashboard.json 的值並記進 stale。每筆都帶自己的
日期，頁面照著標，所以舊值不會被當成今天的。

燈號與觀點全部是固定規則算出來的（見 trend()、build_lights()），不是投資建議。
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import notify_telegram as nt
from .fetch import VIX_BANDS, VIX_TOP, _get_json, _num

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
OUT = DOCS / "data" / "dashboard.json"
CONFIG = ROOT / "dashboard_config.json"
TPE = timezone(timedelta(hours=8))

MIS = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp"
TAIFEX_API = "https://openapi.taifex.com.tw/v1/"
TAIFEX_INST = TAIFEX_API + "MarketDataOfMajorInstitutionalTradersDetailsOfFuturesContractsBytheDate"
CNN_FNG = "https://production.dataviz.cnn.io/index/fearandgreed/graphdata"

SPARK = 60  # 走勢線保留的交易日數，同時是最長那條均線的天數

# key: (名稱, Yahoo 代號, 小數位)
QUOTES = {
    "twii": ("加權指數", "^TWII", 2),
    "sox": ("費城半導體", "^SOX", 2),
    "spx": ("標普500", "^GSPC", 2),
    "ixic": ("那斯達克", "^IXIC", 2),
    "dji": ("道瓊", "^DJI", 2),
    "tsm": ("台積電 ADR", "TSM", 2),
    "n225": ("日經225", "^N225", 2),
    "kospi": ("韓國 KOSPI", "^KS11", 2),
    "sse": ("上證指數", "000001.SS", 2),
    "stoxx": ("歐洲 STOXX 600", "^STOXX", 2),
    "eem": ("新興市場 ETF", "EEM", 2),
    "dxy": ("美元指數", "DX-Y.NYB", 2),
    "usdtwd": ("美元／台幣", "TWD=X", 3),
    "tlt": ("美國長債 ETF", "TLT", 2),
    "us10y": ("美債10年殖利率", "^TNX", 2),
    "wti": ("WTI 原油", "CL=F", 2),
    "gold": ("黃金", "GC=F", 1),
    "btc": ("比特幣", "BTC-USD", 0),
    "vix": ("VIX 波動率", "^VIX", 2),
}

MATRIX = {
    "股市": [("美股", "spx"), ("台股", "twii"), ("日本", "n225"), ("韓國", "kospi"),
             ("中國", "sse"), ("歐洲", "stoxx"), ("新興市場", "eem")],
    "跨資產": [("半導體", "sox"), ("美元", "dxy"), ("美元／台幣", "usdtwd"), ("美國長債", "tlt"),
               ("原油", "wti"), ("黃金", "gold"), ("比特幣", "btc")],
}
QUADRANT = [("美", "美國", "spx"), ("台", "台灣", "twii"), ("日", "日本", "n225"),
            ("韓", "韓國", "kospi"), ("中", "中國", "sse"), ("歐", "歐洲", "stoxx")]


# --------------------------------------------------------------------------
# 純計算（tests/test_dashboard.py 測這一段）
# --------------------------------------------------------------------------

def make_quote(name: str, series: list[list], digits: int = 2) -> dict | None:
    """series = [[日期, 收盤], ...] 由舊到新。最後一筆當現價，前一筆當基準。"""
    if len(series) < 2:
        return None
    (_, prev), (day, close) = series[-2], series[-1]
    return {
        "name": name, "digits": digits, "close": round(close, digits),
        "change": round(close - prev, digits),
        "change_pct": round((close - prev) / prev * 100, 2) if prev else None,
        "date": day, "time": None,
        "series": [[d, round(v, digits)] for d, v in series[-SPARK:]],
    }


def parse_mis(row: dict) -> dict | None:
    """證交所 MIS 的一檔。z 是最近成交價，兩次撮合之間會是「-」，那就當這次沒有。"""
    close, prev = _num(row.get("z")), _num(row.get("y"))
    d = str(row.get("d") or "")
    if not close or not prev or len(d) != 8:
        return None
    return {
        "close": close, "change": round(close - prev, 2),
        "change_pct": round((close - prev) / prev * 100, 2),
        "date": f"{d[:4]}-{d[4:6]}-{d[6:]}", "time": str(row.get("t") or "")[:5] or None,
    }


def overlay(quote: dict | None, live: dict | None, name: str) -> dict | None:
    """用 MIS 報價蓋掉 Yahoo 的最後一筆。MIS 比較舊（例如開盤前）就不蓋。"""
    if not live:
        return quote
    if not quote:
        return {"name": name, "digits": 2, **live, "series": []}
    if live["date"] < quote["date"]:
        return quote
    series = [p for p in quote["series"] if p[0] < live["date"]]
    return {**quote, **live, "series": (series + [[live["date"], live["close"]]])[-SPARK:]}


def parse_tx(rows: list[dict]) -> dict | None:
    """
    期交所開放 API 的台指期近月。

    同一個 Date 的「盤後」是前一晚 15:00 到當天 05:00，時間上早於當天的「一般」。
    漲跌用期交所給的 Change（對前一日結算價），不自己拿收盤價減。
    """
    got: list[dict] = []
    for r in rows:
        month = str(r.get("ContractMonth(Week)", "")).strip()
        if r.get("Contract") != "TX" or not (len(month) == 6 and month.isdigit()):
            continue  # 排除價差單（202701/202702）與週契約
        close, d = _num(r.get("Last")), str(r.get("Date", ""))
        if close is None or len(d) != 8:
            continue
        got.append({
            "month": month, "date": f"{d[:4]}-{d[4:6]}-{d[6:]}",
            "session": "day" if str(r.get("TradingSession", "")).startswith("一般") else "night",
            "close": close, "change": _num(r.get("Change")),
            "change_pct": _num(str(r.get("%", "")).replace("%", "")),
            "high": _num(r.get("High")), "low": _num(r.get("Low")), "volume": _num(r.get("Volume")),
        })
    if not got:
        return None
    day = max(g["date"] for g in got)
    got = [g for g in got if g["date"] == day]
    near = min(g["month"] for g in got)
    pick = {g["session"]: g for g in got if g["month"] == near}
    return {"date": day, "month": near, "day": pick.get("day"), "night": pick.get("night")}


def parse_inst(rows: list[dict]) -> dict | None:
    """三大法人台指期淨未平倉（口）。"""
    out: dict = {}
    for r in rows:
        if r.get("ContractCode") != "臺股期貨":
            continue
        d, net = str(r.get("Date", "")), _num(r.get("OpenInterest(Net)"))
        if len(d) != 8 or net is None:
            continue
        out["date"] = f"{d[:4]}-{d[4:6]}-{d[6:]}"
        item = str(r.get("Item", ""))
        for key, prefix in (("foreign", "外資"), ("trust", "投信"), ("dealer", "自營")):
            if item.startswith(prefix):
                out[key] = int(net)
    return out if "foreign" in out else None


def _ma(vals: list[float], n: int) -> float | None:
    return sum(vals[-n:]) / n if len(vals) >= n else None


def trend(vals: list[float]) -> int | None:
    """站上 20 日與 60 日均線 = 1，兩條都跌破 = -1，其餘 0；資料不足 None。"""
    m20, m60 = _ma(vals, 20), _ma(vals, 60)
    if m20 is None or m60 is None:
        return None
    last = vals[-1]
    return 1 if last > m20 and last > m60 else -1 if last < m20 and last < m60 else 0


def technicals(closes: list[float]) -> dict:
    """均線觀點與動能。closes 要比 60 筆多 5 筆以上，才比得出一週前的觀點。"""
    now, before = trend(closes), trend(closes[:-5])
    m60 = _ma(closes, 60)
    return {
        "trend": now,
        "shift": None if now is None or before is None else (now > before) - (now < before),
        "chg20": round((closes[-1] / closes[-21] - 1) * 100, 2) if len(closes) > 20 else None,
        "bias60": round((closes[-1] / m60 - 1) * 100, 2) if m60 else None,
    }


def vix_band(v: float) -> str:
    return next((label for cut, label in VIX_BANDS if v < cut), VIX_TOP)


def build_lights(quotes: dict, tech: dict, chips: dict) -> list[dict]:
    """三盞燈。缺資料的燈是 None（頁面顯示「資料不足」），不猜。"""
    lights = []

    tw, t = quotes.get("twii"), tech.get("twii") or {}
    status = {1: "green", 0: "yellow", -1: "red"}.get(t.get("trend"))
    text = ""
    if tw and status:
        where = {1: "站上 20 日與 60 日均線", 0: "夾在 20 日與 60 日均線之間", -1: "跌破 20 日與 60 日均線"}
        text = f"加權 {tw['close']:,.0f}，{where[t['trend']]}；對 60 日均線乖離 {t['bias60']:+.1f}%。"
    lights.append({"title": "台股趨勢", "status": status, "text": text,
                   "rule": "兩條均線都站上為綠，都跌破為紅，其餘為黃"})

    cash, chg = chips.get("foreign_cash_yi"), chips.get("foreign_oi_chg")
    status, text = None, ""
    if cash is not None and chg is not None:
        status = "green" if cash > 0 and chg > 0 else "red" if cash < 0 and chg < 0 else "yellow"
        text = (f"現貨{'買' if cash > 0 else '賣'}超 {abs(cash):,.0f} 億；台指期淨部位"
                f"較前日{'增' if chg > 0 else '減'} {abs(chg):,.0f} 口，淨額 {chips['foreign_oi']:+,.0f} 口。")
    lights.append({"title": "外資籌碼", "status": status, "text": text,
                   "rule": "現貨買超且期貨淨部位增加為綠，兩者皆反向為紅，其餘為黃"})

    vix, sox_t = quotes.get("vix"), (tech.get("sox") or {}).get("trend")
    status, text = None, ""
    if vix and sox_t is not None:
        v = vix["close"]
        status = "red" if v >= 25 else "green" if v < 20 and sox_t >= 0 else "yellow"
        text = (f"VIX {v:.1f}，{vix_band(v)}；費半{ {1: '站上兩條均線', 0: '夾在兩條均線之間', -1: '跌破兩條均線'}[sox_t] }"
                f"，近 20 日 {tech['sox']['chg20']:+.1f}%。")
    lights.append({"title": "國際風險", "status": status, "text": text,
                   "rule": "VIX 低於 20 且費半未跌破兩條均線為綠，VIX 25 以上為紅，其餘為黃"})
    return lights


def chips_from_payload(p: dict) -> dict:
    """盤後 payload → 籌碼區塊。"""
    cash, d = p.get("institutional_cash") or {}, p.get("derived") or {}
    br, mt = p.get("market_breadth") or {}, (p.get("margin_trend") or {}).get("序列") or []
    return {
        "date": p.get("session_date"),
        "foreign_cash_yi": cash.get("外資及陸資買賣超_億"),
        "trust_cash_yi": cash.get("投信買賣超_億"),
        "foreign_oi": d.get("外資淨未平倉口數"),
        "foreign_oi_chg": d.get("外資單日增減"),
        "turnover_yi": d.get("當日成交金額_億"),
        "margin_yi": (p.get("margin") or {}).get("融資餘額_億"),
        "margin_chg_yi": mt[-1].get("日增減_億") if mt else None,
        "up": br.get("上漲家數"), "down": br.get("下跌家數"), "flat": br.get("持平家數"),
        "sectors": sorted(
            ([k.replace("類指數", ""), v["change_pct"]]
             for k, v in (p.get("sector_indices") or {}).items()
             if k.endswith("類指數") and v.get("change_pct") is not None),
            key=lambda x: -x[1]),
    }


# --------------------------------------------------------------------------
# 抓取與讀檔
# --------------------------------------------------------------------------

def fetch_history(symbols: list[str]) -> dict[str, list[list]]:
    """Yahoo 近半年日收盤。整批失敗回空 dict。"""
    try:
        import yfinance as yf
        data = yf.download(symbols, period="6mo", interval="1d", auto_adjust=False,
                           progress=False, threads=True)["Close"]
    except Exception as exc:  # noqa: BLE001
        log.warning("Yahoo 下載失敗: %s", exc)
        return {}
    out = {}
    for s in symbols:
        if s in data:
            col = data[s].dropna()
            out[s] = [[i.strftime("%Y-%m-%d"), float(v)] for i, v in col.items()]
    return out


def fetch_mis(channels: list[str]) -> dict[str, dict]:
    """{'tse_2330': 報價}。剛好落在兩次撮合之間的（z 為「-」）隔幾秒補抓一次。"""
    out: dict[str, dict] = {}
    todo = list(channels)
    for attempt in range(2):
        if attempt:
            time.sleep(6)
        js = _get_json(MIS, {"ex_ch": "|".join(f"{c}.tw" for c in todo), "json": "1", "delay": "0"})
        for row in (js or {}).get("msgArray") or []:
            q = parse_mis(row)
            if q:
                out[f"{row.get('ex')}_{row.get('c')}"] = q
        todo = [c for c in todo if c not in out]
        if not todo or js is None:
            break
    return out


def fetch_fng() -> dict | None:
    js = _get_json(CNN_FNG)
    try:
        f = js["fear_and_greed"]
        return {"score": round(f["score"], 1), "date": f["timestamp"][:10],
                "week": round(f["previous_1_week"], 1), "month": round(f["previous_1_month"], 1)}
    except (TypeError, KeyError) as exc:
        log.warning("恐懼與貪婪指數讀不到: %s", exc)
        return None


def _payloads(n: int) -> list[dict]:
    out = []
    for f in sorted((DOCS / "data").glob("postpayload-*.json"))[-n:]:
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except ValueError as exc:
            log.warning("%s 讀不到: %s", f.name, exc)
    return out


def latest_summary() -> dict | None:
    """盤前、盤後兩種報告中較新那份的「一句話總結」。同一天以盤後為準。"""
    found = []
    for order, key in enumerate(("premarket", "postmarket")):
        rep = nt.latest_report(nt.SESSIONS[key], DOCS)
        if rep:
            found.append((rep[0], order, key, rep[1]))
    for iso, _, key, path in sorted(found, reverse=True):
        sec = nt.find_section(nt.split_sections(path.read_text(encoding="utf-8")), nt.SUMMARY_KEY)
        text = nt.summarize(nt.clean_body(sec[1]), 200) if sec else ""
        if text:
            return {"date": iso, "title": nt.SESSIONS[key].title, "text": text,
                    "url": f"{key}-{iso}.html"}
    return None


def build(prev: dict) -> dict:
    watch = json.loads(CONFIG.read_text(encoding="utf-8"))["watchlist"]
    suffix = {"tse": ".TW", "otc": ".TWO"}
    sym = {w["code"]: w["code"] + suffix[w["market"]] for w in watch}
    hist = fetch_history([s for _, s, _ in QUOTES.values()] + list(sym.values()))
    live = fetch_mis(["tse_t00", "otc_o00"] + [f"{w['market']}_{w['code']}" for w in watch])
    stale: list[str] = []

    def keep(new, old, label: str):
        if new is None:
            stale.append(label)
            return old
        return new

    old_q, quotes, tech = prev.get("quotes") or {}, {}, {}
    for key, (name, s, digits) in QUOTES.items():
        q = make_quote(name, hist.get(s, []), digits)
        if key == "twii":
            q = overlay(q or (live.get("tse_t00") and old_q.get(key)), live.get("tse_t00"), name)
        quotes[key] = keep(q, old_q.get(key), name)
        closes = [v for _, v in hist.get(s, [])]
        if key == "twii" and q and closes:
            # 均線要用和畫面上同一個現價，不然盤中燈號與數字對不起來
            closes = [v for d, v in hist[s] if d < q["date"]] + [q["close"]]
        tech[key] = technicals(closes) if closes else (prev.get("tech") or {}).get(key)

    posts = _payloads(SPARK)
    # Yahoo 沒有櫃買指數，走勢線用每天盤後存下來的
    tpex = make_quote("櫃買指數", [[p["session_date"], p["tpex_index"]["收盤"]] for p in posts
                                   if (p.get("tpex_index") or {}).get("收盤")])
    quotes["tpex"] = keep(overlay(tpex, live.get("otc_o00"), "櫃買指數"), old_q.get("tpex"), "櫃買指數")

    old_s = {s["code"]: s for s in prev.get("stocks") or []}
    stocks = []
    for w in watch:
        now = live.get(f"{w['market']}_{w['code']}")
        # Yahoo 掛掉但 MIS 正常時，走勢線接在上一份後面，不要整條消失
        q = overlay(make_quote(w["name"], hist.get(sym[w["code"]], [])) or (now and old_s.get(w["code"])), now, w["name"])
        q = keep(q, old_s.get(w["code"]), w["name"])
        if q:
            stocks.append({**q, "code": w["code"]})

    tx = keep(parse_tx(_get_json(TAIFEX_API + "DailyMarketReportFut") or []), prev.get("tx"), "台指期")
    if tx:
        series = [[p["session_date"], p["taifex_tx"]["day_session"]["close"]] for p in posts
                  if (p.get("taifex_tx") or {}).get("day_session")]
        if tx.get("day"):
            series = [x for x in series if x[0] < tx["date"]] + [[tx["date"], tx["day"]["close"]]]
        tx["series"] = series[-SPARK:]

    chips = chips_from_payload(posts[-1]) if posts else {}
    inst = parse_inst(_get_json(TAIFEX_INST) or [])
    if inst and posts and chips.get("foreign_oi") is None:
        # 盤後報告沒抓到期貨籌碼時，用開放 API 的同一天補上，增減對前一天的報告算
        if inst["date"] == chips["date"]:
            chips["foreign_oi"] = inst["foreign"]
            before = ((posts[-2].get("derived") or {}).get("外資淨未平倉口數")) if len(posts) > 1 else None
            if before is not None:
                chips["foreign_oi_chg"] = inst["foreign"] - before
    chips["foreign_oi_series"] = [
        [p["session_date"], p["derived"]["外資淨未平倉口數"]] for p in posts
        if (p.get("derived") or {}).get("外資淨未平倉口數") is not None]
    if chips.get("foreign_oi") is not None and (
            not chips["foreign_oi_series"] or chips["foreign_oi_series"][-1][0] < chips["date"]):
        chips["foreign_oi_series"].append([chips["date"], chips["foreign_oi"]])

    quotes = {k: v for k, v in quotes.items() if v}
    return {
        "generated_at": datetime.now(TPE).isoformat(timespec="seconds"),
        "summary": latest_summary(),
        "quotes": quotes, "tx": tx, "stocks": stocks, "chips": chips,
        "fng": keep(fetch_fng(), prev.get("fng"), "恐懼與貪婪指數"),
        "tech": tech,
        "lights": build_lights(quotes, tech, chips),
        "matrix": {g: [{"label": a, "key": k} for a, k in rows] for g, rows in MATRIX.items()},
        "quadrant": [{"short": a, "label": b, "key": k} for a, b, k in QUADRANT],
        "stale": stale,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="彙整 iPad 儀表板資料")
    ap.add_argument("--min-age", type=int, default=0, metavar="分鐘", help="這段時間內更新過就跳過")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    try:
        prev = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        prev = {}
    if args.min_age and prev.get("generated_at"):
        age = datetime.now(TPE) - datetime.fromisoformat(prev["generated_at"])
        if age < timedelta(minutes=args.min_age):
            log.info("%d 分鐘前才更新過，跳過", age.total_seconds() // 60)
            return 0

    data = build(prev)
    if len(data["stale"]) >= len(QUOTES):
        # 幾乎全部抓不到：寧可留著上一份，也要讓 workflow 變紅
        log.error("大部分來源都失敗，不覆蓋舊資料：%s", "、".join(data["stale"]))
        return 1
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, OUT)
    if data["stale"]:
        nt.emit_warning("儀表板沿用舊值：" + "、".join(data["stale"]))
    log.info("已寫入 %s（%d KB）", OUT.relative_to(ROOT), OUT.stat().st_size // 1024)
    return 0


if __name__ == "__main__":
    sys.exit(main())
