"""
個股籌碼判讀：輸入台股代號，列出支撐、賣壓與參考買賣價。

    python -m premarket.quote            # 開網頁 http://127.0.0.1:8787
    python -m premarket.quote 0050       # 直接印在終端機
    python -m premarket.quote --lan      # 同一個 Wi-Fi 的手機也能開

為什麼要在自己電腦跑，而不是放 GitHub Pages：瀏覽器不准網頁直接讀別的網站
（CORS），Pages 又只能放靜態檔，中間一定要有一支程式代抓。

資料來源（都是非官方介面，改版就會壞）：
  報價、內外盤、五檔  tw.stock.yahoo.com/quote/<代號>，頁面內嵌的 JSON
  三大法人            同上 /institutional-trading
  日 K                query1.finance.yahoo.com
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests

from premarket.quote_analysis import analyze

log = logging.getLogger(__name__)

TPE = timezone(timedelta(hours=8))
# 用短的就好：query1 對一長串假裝成 Chrome 的 UA 會回 429（2026-12-23 實測）
UA = {"User-Agent": "Mozilla/5.0"}
PAGE = Path(__file__).with_name("quote.html")
CODE_RE = re.compile(r"\d{4,6}[A-Z]?")
QUOTE_TTL = 5        # 秒；多開幾個分頁也不會一直打 Yahoo
HISTORY_TTL = 600    # 日 K 與法人一天才變一次


class QuoteError(Exception):
    """可以直接給使用者看的錯誤。"""


def clean_code(raw: str) -> str:
    code = re.sub(r"\.TWO?$", "", raw.strip().upper())
    if not CODE_RE.fullmatch(code):
        raise QuoteError("代號格式不對，請輸入像 0050、2330、00679B 的代號")
    return code


def _num(x) -> float | None:
    """Yahoo 的數字有 {"raw": "87.05"}、"87.10"、"-" 三種樣子。"""
    if isinstance(x, dict):
        x = x.get("raw")
    try:
        return float(str(x).replace(",", ""))
    except ValueError:
        return None


def _embedded(html: str, marker: str):
    """取出頁面內嵌 JSON 裡 marker 後面那個物件。"""
    i = html.find(marker)
    if i < 0:
        return None
    try:
        return json.JSONDecoder().raw_decode(html, i + len(marker))[0]
    except ValueError:
        return None


def parse_quote(html: str) -> dict:
    d = _embedded(html, '"quote":{"data":')
    if not d or "inMarket" not in d:
        raise QuoteError("Yahoo 頁面格式變了，讀不到內外盤與五檔")
    price = _num(d.get("price"))
    if not price:
        raise QuoteError("目前沒有成交價（可能停牌或尚未開盤）")
    t = datetime.fromisoformat(d["regularMarketTime"].replace("Z", "+00:00")).astimezone(TPE)

    def side(p, v):
        rows = [{"price": _num(o.get(p)), "volume": int(o.get(v) or 0)}
                for o in d.get("orderbook") or []]
        return [r for r in rows if r["price"] and r["volume"]]

    return {
        "code": d["systexId"], "symbol": d["symbol"], "name": d["symbolName"],
        "etf": d.get("holdingType") == "ETF", "price": price,
        "prev_close": _num(d.get("regularMarketPreviousClose")),
        "open": _num(d.get("regularMarketOpen")),
        "high": _num(d.get("regularMarketDayHigh")), "low": _num(d.get("regularMarketDayLow")),
        "avg_price": _num(d.get("avgPrice")), "volume": d.get("volumeK"),
        "in_volume": d.get("inMarket"), "out_volume": d.get("outMarket"),
        "bids": side("bid", "bidVolK"), "asks": side("ask", "askVolK"),
        "date": t.strftime("%Y-%m-%d"), "time": t.strftime("%H:%M"),
        "closed": d.get("marketStatus") == "close",
    }


def parse_institution(html: str) -> list[dict]:
    m = re.search(r'"institutionBuySell-\d+-day-[^"]+":\{"data":', html)
    d = _embedded(html, m.group(0)) if m else None
    rows = [{"date": t["date"][:10], "foreign": t["foreignDiffVolK"],
             "trust": t["investmentTrustDiffVolK"], "dealer": t["dealerDiffVolK"],
             "total": t["totalDiffVolK"], "volume": int(_num(t["volumeK"]) or 0)}
            for t in (d or {}).get("trades") or []
            if t.get("totalDiffVolK") is not None]
    return sorted(rows, key=lambda r: r["date"])


def parse_daily(payload: dict) -> list[dict]:
    r = payload["chart"]["result"][0]
    q = r["indicators"]["quote"][0]
    out = []
    for i, ts in enumerate(r.get("timestamp") or []):
        o, h, lo, c = (q[k][i] for k in ("open", "high", "low", "close"))
        if None in (o, h, lo, c):
            continue
        out.append({"date": datetime.fromtimestamp(ts, TPE).strftime("%Y-%m-%d"),
                    "open": o, "high": h, "low": lo, "close": c,
                    "volume": (q["volume"][i] or 0) / 1000})
    return out


_cache: dict[str, tuple[float, object]] = {}
_lock = threading.Lock()


def _cached(key: str, ttl: float, make):
    with _lock:
        hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < ttl:
        return hit[1]
    value = make()
    with _lock:
        _cache[key] = (time.monotonic(), value)
    return value


def _get(url: str, **kw) -> requests.Response:
    try:
        r = requests.get(url, headers=UA, timeout=15, **kw)
    except requests.RequestException as e:
        log.warning("%s 連線失敗：%s", url, e)
        raise QuoteError("連不上 Yahoo，請稍後再試") from e
    if r.status_code == 404:
        raise QuoteError("查無這個代號")
    if not r.ok:
        raise QuoteError(f"Yahoo 回應 {r.status_code}，請稍後再試")
    r.encoding = "utf-8"
    return r


def _optional(what: str, make) -> list[dict]:
    """歷史資料抓不到時照樣出結果，少掉的項目由 analyze 標成不計分。"""
    try:
        return make()
    except Exception as e:  # noqa: BLE001 - 來源改版時什麼例外都可能
        log.warning("%s抓取失敗：%s", what, e)
        return []


def lookup(raw: str) -> dict:
    code = clean_code(raw)
    base = f"https://tw.stock.yahoo.com/quote/{code}"

    def daily(symbol):
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
        return _cached(f"d:{code}", HISTORY_TTL, lambda: parse_daily(
            _get(url, params={"range": "1y", "interval": "1d"}).json()))

    def inst():
        return _cached(f"i:{code}", HISTORY_TTL, lambda: parse_institution(
            _get(base + "/institutional-trading").text))

    with ThreadPoolExecutor(2) as pool:
        fut = pool.submit(_optional, "三大法人", inst)
        q = _cached(f"q:{code}", QUOTE_TTL, lambda: parse_quote(_get(base).text))
        bars = _optional("日 K ", lambda: daily(q["symbol"]))
        return {"quote": q, "analysis": analyze(q, bars, fut.result())}


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body: bytes, ctype: str):
        self.send_response(status)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        url = urlparse(self.path)
        if url.path == "/":
            return self._send(200, PAGE.read_bytes(), "text/html")
        if url.path != "/api/quote":
            return self._send(404, b"not found", "text/plain")
        try:
            status, data = 200, lookup(parse_qs(url.query).get("code", [""])[0])
        except QuoteError as e:
            status, data = 400, {"error": str(e)}
        except Exception:  # noqa: BLE001
            log.exception("查詢失敗")
            status, data = 500, {"error": "程式出錯，請看終端機的訊息"}
        self._send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json")

    def log_message(self, *args):
        pass


def to_text(d: dict) -> str:
    q, a = d["quote"], d["analysis"]
    p = a["plan"]

    def rng(z):
        return "—" if not z else f"{z[0]:g}" if z[0] == z[1] else f"{z[0]:g} – {z[1]:g}"

    def level(name, z):
        return f"  {name} {rng([z['low'], z['high']])}（{z['strength']}）{'、'.join(z['reasons'])}"

    lines = [f"{q['name']} {q['code']}  {q['price']:g}  {q['date']} {q['time']}"
             f"{' 已收盤' if q['closed'] else ' 盤中'}",
             f"【{a['action']}】分數 {a['score']}，{a['verdict']}",
             *(f"注意：{w}" for w in a["warnings"]), "",
             f"買進區 {rng(p['buy'])}　賣出／減碼區 {rng(p['sell'])}　"
             f"跌破停損 {format(p['stop'], 'g') if p['stop'] is not None else '—'}　"
             f"賺賠比 {p['risk_reward'] if p['risk_reward'] is not None else '—'}", ""]
    lines += [level("賣壓", z) for z in reversed(a["resistances"])]
    lines += [f"  現價 {q['price']:g}"]
    lines += [level("支撐", z) for z in a["supports"]] + [""]
    lines += [f"  {f['name']}：{f['text']}"
              f"（{'不計分' if f['score'] is None else format(round(f['score'] * 100), '+d')}）"
              for f in a["factors"]]
    return "\n".join(lines + ["", "規則計算、未經回測，只供參考，不是投資建議。"])


def main() -> int:
    ap = argparse.ArgumentParser(description="個股籌碼判讀")
    ap.add_argument("code", nargs="?", help="台股代號；不填就開網頁")
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--lan", action="store_true", help="讓同一個網路的其他裝置也能連")
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    if args.code:
        try:
            print(to_text(lookup(args.code)))
        except QuoteError as e:
            print(f"查不到：{e}")
            return 1
        return 0
    server = ThreadingHTTPServer(("0.0.0.0" if args.lan else "127.0.0.1", args.port), Handler)
    print(f"請用瀏覽器打開 http://127.0.0.1:{args.port}（按 Ctrl+C 結束）")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
