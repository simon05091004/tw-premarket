"""
個股籌碼判讀測試。不連網路，全部用手寫資料。

    .venv/bin/python -m unittest discover -s tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from premarket.quote_analysis import analyze, round_tick, tick_size  # noqa: E402


def bars(closes, volume=1000):
    return [{"date": f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}", "open": c, "high": c + 1,
             "low": c - 1, "close": c, "volume": volume} for i, c in enumerate(closes)]


def book(price, step, vols):
    return [{"price": round(price + step * i, 2), "volume": v} for i, v in enumerate(vols)]


def quote(**kw):
    q = dict(price=100.0, prev_close=99.0, open=99.0, high=101.0, low=98.5, volume=1000, avg_price=99.5,
             in_volume=500, out_volume=500, bids=book(99.5, -0.5, [10] * 5),
             asks=book(100.5, 0.5, [10] * 5), date="2026-12-23", closed=True, etf=False)
    q.update(kw)
    return q


UP = bars([70 + i * 0.4 for i in range(70)])      # 一路漲到 97.6
DOWN = bars([130 - i * 0.4 for i in range(70)])   # 一路跌到 102.4


def inst(total, days=5):
    return [{"date": f"2026-12-{16 + i}", "foreign": total, "trust": 0, "dealer": 0,
             "total": total, "volume": 1000} for i in range(days)]


class Tick(unittest.TestCase):
    def test_sizes(self):
        self.assertEqual(tick_size(87.05, True), 0.05)
        self.assertEqual(tick_size(87.0, False), 0.1)
        self.assertEqual(tick_size(500, False), 1.0)
        self.assertEqual(tick_size(1500, False), 5.0)

    def test_down_does_not_skip_exact_tick(self):
        self.assertEqual(round_tick(87.05, True, "down"), 87.05)
        self.assertEqual(round_tick(87.09, True, "down"), 87.05)


class Verdict(unittest.TestCase):
    def test_bull(self):
        r = analyze(quote(in_volume=300, out_volume=700), UP, inst(100))
        self.assertEqual(r["action"], "偏多")
        self.assertLess(r["plan"]["stop"], r["plan"]["buy"][0])
        self.assertLess(r["plan"]["buy"][1], 100)

    def test_bear_never_gives_buy_price(self):
        r = analyze(quote(in_volume=700, out_volume=300, prev_close=103, avg_price=102), DOWN, inst(-100))
        self.assertEqual(r["action"], "偏空")
        self.assertIsNone(r["plan"]["buy"])
        self.assertIsNotNone(r["plan"]["sell"])

    def test_missing_trade_side_is_not_neutral(self):
        r = analyze(quote(in_volume=None, out_volume=None), UP, inst(0))
        f = next(x for x in r["factors"] if x["key"] == "trade_side")
        self.assertIsNone(f["score"])
        self.assertEqual(r["coverage"], 0.75)

    def test_insufficient(self):
        r = analyze(quote(in_volume=None, out_volume=None, avg_price=None, bids=[], asks=[]), [], [])
        self.assertEqual(r["action"], "資料不足")
        self.assertIsNone(r["plan"]["buy"])

    def test_locked_limit_up(self):
        r = analyze(quote(asks=[], in_volume=100, out_volume=900), UP, [])
        self.assertEqual(r["action"], "漲停鎖住")
        self.assertIsNone(r["plan"]["buy"])

    def test_volume_not_scored_during_session(self):
        r = analyze(quote(closed=False), UP, [])
        f = next(x for x in r["factors"] if x["key"] == "volume")
        self.assertIsNone(f["score"])


    def test_institution_needs_five_days(self):
        for days, scored in ((4, False), (5, True)):
            r = analyze(quote(), UP, inst(100, days))
            f = next(x for x in r["factors"] if x["key"] == "institution")
            self.assertEqual(f["score"] is not None, scored)


class Caveats(unittest.TestCase):
    def test_etf_dealer_not_scored(self):
        rows = [dict(r, dealer=100) for r in inst(100)]   # 買超全部來自自營商
        for etf, positive in ((True, False), (False, True)):
            r = analyze(quote(etf=etf), UP, rows)
            f = next(x for x in r["factors"] if x["key"] == "institution")
            self.assertEqual(f["score"] > 0, positive)

    def test_poor_risk_reward_is_flagged(self):
        r = analyze(quote(high=100.5, low=99.9, avg_price=99.9), UP, inst(100))
        self.assertLess(r["plan"]["risk_reward"], 1)
        self.assertTrue(any("不划算" in w for w in r["warnings"]))

    def test_missing_history_is_flagged(self):
        self.assertTrue(any("日 K" in w for w in analyze(quote(), [], inst(100))["warnings"]))


class Levels(unittest.TestCase):
    def test_sides_and_order(self):
        r = analyze(quote(), UP, [])
        self.assertTrue(r["supports"] and r["resistances"])
        self.assertTrue(all(z["high"] <= 100 for z in r["supports"]))
        self.assertTrue(all(z["low"] >= 100 for z in r["resistances"]))
        highs = [z["high"] for z in r["supports"]]
        self.assertEqual(highs, sorted(highs, reverse=True))

    def test_wall_is_reported(self):
        r = analyze(quote(asks=book(100.5, 0.5, [10, 10, 200, 10, 10])), UP, [])
        self.assertIn("大量賣單", [x for z in r["resistances"] for x in z["reasons"]])

    def test_today_bar_excluded_from_history(self):
        today = [{"date": "2026-12-23", "open": 1, "high": 500, "low": 1, "close": 100, "volume": 9}]
        self.assertEqual(analyze(quote(), UP + today, [])["atr"],
                         analyze(quote(), UP, [])["atr"])


if __name__ == "__main__":
    unittest.main()
