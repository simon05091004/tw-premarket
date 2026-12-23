"""
個股盤中籌碼判讀：內外盤、五檔、三大法人、均價、均線 → 支撐／賣壓與買賣參考價。

純計算，不連網路（抓資料在 quote.py）。

幾個刻意的選擇：

1. 缺資料的項目不給分，而不是當成中性。score 只用拿得到的項目加權平均，
   coverage 記錄拿到多少權重；低於 MIN_COVERAGE 就不下結論。
2. 今天還沒走完的 K 棒不進「前波高低」與 ATR，否則盤中的最高最低會自己
   變成自己的壓力支撐。
3. 五檔掛單隨時可以撤，權重刻意壓低；掛單大量只當作價位的佐證。

門檻與權重是經驗值，沒有回測過。輸出是參考，不是投資建議。
"""

from __future__ import annotations

import math

# 各項權重。內外盤是已經成交的事實，五檔只是意圖，所以前者重、後者輕。
WEIGHTS = {"trade_side": 25, "institution": 20, "vwap": 15, "trend": 25, "book": 7, "volume": 8}
MIN_COVERAGE = 0.6
BULL, BEAR = 25, -25

# 相近的價位併成一個區，寬度取 0.6% 或 0.3 個 ATR 的較大者
CLUSTER_PCT = 0.006
CLUSTER_ATR = 0.3


def tick_size(price: float, etf: bool) -> float:
    """台股升降單位。ETF 只有兩級，股票六級。"""
    if etf:
        return 0.01 if price < 50 else 0.05
    for limit, tick in ((10, 0.01), (50, 0.05), (100, 0.1), (500, 0.5), (1000, 1.0)):
        if price < limit:
            return tick
    return 5.0


def round_tick(price: float, etf: bool, how: str = "near") -> float:
    t = tick_size(price, etf)
    n = price / t
    n = {"near": round, "down": lambda x: math.floor(x + 1e-6),
         "up": lambda x: math.ceil(x - 1e-6)}[how](n)
    return round(n * t, 2)


def _clip(x: float) -> float:
    return max(-1.0, min(1.0, x))


def _ma(closes: list[float], n: int) -> float | None:
    return round(sum(closes[-n:]) / n, 4) if len(closes) >= n else None


def atr(bars: list[dict], n: int = 14) -> float | None:
    if len(bars) < n + 1:
        return None
    trs = [max(b["high"], a["close"]) - min(b["low"], a["close"])
           for a, b in zip(bars[-n - 1:-1], bars[-n:])]
    return sum(trs) / n


def _swings(bars: list[dict], wing: int = 3) -> list[tuple[float, str]]:
    """前波高低點：左右各 wing 根都沒有更高（低）才算。"""
    out = []
    for i in range(wing, len(bars) - wing):
        near = bars[i - wing:i + wing + 1]
        if bars[i]["high"] == max(b["high"] for b in near):
            out.append((bars[i]["high"], "前波高點"))
        if bars[i]["low"] == min(b["low"] for b in near):
            out.append((bars[i]["low"], "前波低點"))
    return out


def _volume_peaks(bars: list[dict], bins: int = 24, top: int = 3) -> list[float]:
    """近期成交密集區。每根 K 的量平均攤在它的高低區間上。"""
    if len(bars) < 20:
        return []
    lo, hi = min(b["low"] for b in bars), max(b["high"] for b in bars)
    if hi <= lo:
        return []
    w = (hi - lo) / bins
    hist = [0.0] * bins
    for b in bars:
        i = min(int((b["low"] - lo) / w), bins - 1)
        j = min(int((b["high"] - lo) / w), bins - 1)
        for k in range(i, j + 1):
            hist[k] += b["volume"] / (j - i + 1)
    peaks = [k for k in range(bins)
             if hist[k] > 0
             and hist[k] >= (hist[k - 1] if k else 0)
             and hist[k] >= (hist[k + 1] if k < bins - 1 else 0)]
    peaks.sort(key=lambda k: -hist[k])
    return [lo + (k + 0.5) * w for k in peaks[:top]]


def _walls(levels: list[dict]) -> list[dict]:
    """五檔裡明顯大於其他檔的掛單（至少是其餘平均的 2 倍）。"""
    out = []
    for i, lv in enumerate(levels):
        rest = [x["volume"] for j, x in enumerate(levels) if j != i]
        if rest and lv["volume"] >= 2 * (sum(rest) / len(rest)) > 0:
            out.append(lv)
    return out


def find_levels(q: dict, done: list[dict], vw: float | None, mas: dict, a: float | None):
    """回傳 (支撐, 賣壓)，各自由近到遠最多 3 個。"""
    price = q["price"]
    cands: list[tuple[float, str, float]] = []

    def add(p, label, weight):
        if p:
            cands.append((p, label, weight))

    add(q.get("low"), "今日低點", 1.5)
    add(q.get("high"), "今日高點", 1.5)
    if done:
        add(done[-1]["low"], "前一日低點", 1)
        add(done[-1]["high"], "前一日高點", 1)
    add(vw, "今日均價", 1)
    for n, weight in ((5, 1), (20, 2), (60, 2)):
        add(mas.get(n), f"{n}日均線", weight)
    for p, label in _swings(done[-120:]):
        add(p, label, 1.5)
    for p in _volume_peaks(done[-60:]):
        add(p, "成交密集區", 2)
    for side, label in (("bids", "大量買單"), ("asks", "大量賣單")):
        for lv in _walls(q.get(side) or []):
            add(lv["price"], label, 1)

    width = max(price * CLUSTER_PCT, (a or 0) * CLUSTER_ATR)

    def cluster(points):
        # 由近到遠；區寬從該區第一個價位算起，避免一路串接成一大片
        points.sort(key=lambda c: abs(c[0] - price))
        zones: list[list] = []
        for c in points:
            if zones and abs(c[0] - zones[-1][0][0]) <= width:
                zones[-1].append(c)
            else:
                zones.append([c])
        out = []
        for z in zones[:3]:
            strength = sum(c[2] for c in z)
            out.append({
                "low": round_tick(min(c[0] for c in z), q["etf"]),
                "high": round_tick(max(c[0] for c in z), q["etf"]),
                "strength": "強" if strength >= 5 else "中" if strength >= 2.5 else "弱",
                "reasons": list(dict.fromkeys(c[1] for c in z)),
            })
        return out

    return (cluster([c for c in cands if c[0] < price]),
            cluster([c for c in cands if c[0] > price]))


def _factors(q, done, vw, mas, inst) -> list[dict]:
    price, out = q["price"], []

    def add(key, name, value, text):
        out.append({"key": key, "name": name, "weight": WEIGHTS[key],
                    "score": None if value is None else round(_clip(value), 2), "text": text})

    iv, ov = q.get("in_volume"), q.get("out_volume")
    if iv is not None and ov is not None and iv + ov > 0:
        r = ov / (iv + ov)
        side = "買方較主動" if r >= 0.55 else "賣方較主動" if r <= 0.45 else "買賣均衡"
        add("trade_side", "內外盤", (r - 0.5) / 0.15,
            f"外盤 {r:.1%}（{ov:,} 張）、內盤 {1 - r:.1%}（{iv:,} 張），{side}")
    else:
        add("trade_side", "內外盤", None, "沒有資料")

    last = (inst or [])[-5:]
    vol5 = sum(x["volume"] for x in last)
    if len(last) == 5 and vol5 > 0:
        # ETF 的自營商買賣多半是造市與避險，不是看多看空，所以不計入分數
        net = sum(x["total"] - (x["dealer"] if q["etf"] else 0) for x in last)
        who = "、".join(f"{name} {sum(x[k] for x in last):+,}"
                       for k, name in (("foreign", "外資"), ("trust", "投信"), ("dealer", "自營商")))
        # 5 日買賣超佔同期成交量 15% 就給滿分
        add("institution", "三大法人", net / vol5 / 0.15,
            f"近 5 日{'外資加投信' if q['etf'] else '合計'} {net:+,} 張（{who}），資料到 {last[-1]['date'][5:]}")
    else:
        add("institution", "三大法人", None, "沒有資料")

    if vw:
        gap = price / vw - 1
        add("vwap", "今日均價", gap / 0.015,
            f"現價比均價 {vw:.2f} {'高' if gap >= 0 else '低'} {abs(gap):.2%}，"
            f"今天買進的人平均{'賺錢' if gap >= 0 else '賠錢'}")
    else:
        add("vwap", "今日均價", None, "沒有資料")

    have = [n for n in (5, 20, 60) if mas.get(n)]
    if have:
        above = [n for n in have if price >= mas[n]]
        below = [n for n in have if n not in above]
        text = "、".join(filter(None, [
            f"站上 {'/'.join(map(str, above))} 日線" if above else "",
            f"跌破 {'/'.join(map(str, below))} 日線" if below else ""]))
        add("trend", "均線趨勢", (len(above) - len(below)) / len(have), text)
    else:
        add("trend", "均線趨勢", None, "歷史資料不足")

    b = sum(x["volume"] for x in q.get("bids") or [])
    s = sum(x["volume"] for x in q.get("asks") or [])
    if b + s > 0:
        add("book", "五檔掛單", (b - s) / (b + s) / 0.5,
            f"委買 {b:,} 張、委賣 {s:,} 張（掛單可隨時撤，僅供參考）")
    else:
        add("book", "五檔掛單", None, "沒有資料")

    vols = [x["volume"] for x in done[-20:] if x["volume"]]
    if not q.get("closed"):
        add("volume", "量能", None, "盤中累積量還不完整，收盤後才計分")
    elif len(vols) >= 20 and q.get("volume") and q.get("prev_close"):
        ratio = q["volume"] / (sum(vols) / len(vols))
        direction = (price > q["prev_close"]) - (price < q["prev_close"])
        add("volume", "量能", direction * (ratio - 0.8) if ratio > 0.8 else 0,
            f"成交量是 20 日均量的 {ratio:.1f} 倍，"
            f"{ {1: '收漲', -1: '收跌', 0: '平盤'}[direction] }")
    else:
        add("volume", "量能", None, "沒有資料")
    return out


def analyze(q: dict, daily: list[dict], inst: list[dict]) -> dict:
    """
    q: price prev_close open high low volume avg_price in_volume out_volume
       bids asks date(YYYY-MM-DD) closed etf；量的單位都是張，五檔由最佳價往外排。
    daily: 日 K（date open high low close volume，volume 單位張），可含今天。
    inst: 三大法人每日買賣超（date foreign trust dealer total volume），由舊到新。
    """
    price, etf = q["price"], q["etf"]
    done = [b for b in daily if b["date"] < q["date"]]
    closes = [b["close"] for b in done] + [price]
    mas = {n: _ma(closes, n) for n in (5, 20, 60)}
    a = atr(done)
    vw = q.get("avg_price")

    factors = _factors(q, done, vw, mas, inst)
    got = [f for f in factors if f["score"] is not None]
    weight = sum(f["weight"] for f in got)
    coverage = weight / sum(WEIGHTS.values())
    # 先換成整數再加總：浮點加總的誤差會讓 x.5 分在不同版本捨入成不同結果
    score = round(sum(round(f["score"] * 100) * f["weight"] for f in got) / weight) if weight else 0

    supports, resistances = find_levels(q, done, vw, mas, a)

    # 只剩單邊掛單＝鎖漲停或鎖跌停。這時五檔比例與買賣點都沒有意義。
    bids, asks = q.get("bids") or [], q.get("asks") or []
    prev = q.get("prev_close") or price
    locked = ("漲停" if bids and not asks and price > prev else
              "跌停" if asks and not bids and price < prev else None)

    if coverage < MIN_COVERAGE:
        action, verdict = "資料不足", "拿到的資料太少，不下結論"
    elif locked:
        action, verdict = f"{locked}鎖住", (
            "沒有賣單，買不太到；打開時再重新判讀" if locked == "漲停"
            else "沒有買單，賣不太掉；不要接")
    elif score >= BULL:
        action, verdict = "偏多", "買方佔優，拉回支撐不破可考慮分批買進"
    elif score <= BEAR:
        action, verdict = "偏空", "賣壓較重，先不要買；手上有的反彈到賣壓區可考慮減碼"
    else:
        action, verdict = "觀望", "多空力道接近，等站上賣壓區或回到支撐區再決定"

    buffer = 0.5 * a if a else price * 0.01
    plan = {"buy": None, "stop": None, "target": None, "sell": None, "risk_reward": None}
    if action not in ("資料不足", "漲停鎖住", "跌停鎖住"):
        if resistances:
            plan["sell"] = [resistances[0]["low"], resistances[0]["high"]]
        if supports:
            s0 = supports[0]
            plan["stop"] = round_tick(s0["low"] - buffer, etf, "down")
            if action != "偏空":
                plan["buy"] = [s0["low"], s0["high"]]
                if resistances:
                    plan["target"] = resistances[0]["low"]
                    risk = s0["high"] - plan["stop"]
                    if risk > 0:
                        plan["risk_reward"] = round((plan["target"] - s0["high"]) / risk, 1)

    warnings = []
    if not done:
        warnings.append("抓不到日 K，均線與前波價位都沒算進去，支撐賣壓不完整")
    rr = plan["risk_reward"]
    if rr is not None and rr < 1:
        warnings.append(f"買進區離上方賣壓太近，賺賠比只有 {rr}，現在進場不划算")

    return {"action": action, "warnings": warnings, "verdict": verdict, "score": score,
            "coverage": round(coverage, 2), "factors": factors,
            "supports": supports, "resistances": resistances, "plan": plan,
            "atr": round(a, 2) if a else None}
