"""iPad 儀表板的純計算部分，不連網。

    python -m unittest tests.test_dashboard
"""

import unittest

from premarket import dashboard as db


def tx(month, session, last, date="20261231", change="-320"):
    return {"Date": date, "Contract": "TX", "ContractMonth(Week)": month, "Last": last,
            "Change": change, "%": "-0.82%", "TradingSession": session}


class Futures(unittest.TestCase):
    def test_near_month_only(self):
        r = db.parse_tx([tx("202702", "一般", "39035"), tx("202701", "一般", "38870"), tx("202701", "盤後", "38470"),
                         tx("202701/202702", "一般", "153"), tx("202701W1", "一般", "1")])
        self.assertEqual((r["month"], r["day"]["close"], r["night"]["close"]), ("202701", 38870, 38470))
        self.assertEqual((r["day"]["change"], r["day"]["change_pct"], r["date"]), (-320, -0.82, "2026-12-31"))

    def test_latest_date_wins_and_night_only(self):
        r = db.parse_tx([tx("202701", "一般", "38870"), tx("202701", "盤後", "38900", "20270104")])
        self.assertEqual((r["date"], r["day"], r["night"]["close"]), ("2027-01-04", None, 38900))

    def test_no_trades(self):
        self.assertIsNone(db.parse_tx([tx("202701", "一般", "-")]))
        self.assertIsNone(db.parse_tx([]))

    def test_institutional(self):
        rows = [{"Date": "20261231", "ContractCode": c, "Item": i, "OpenInterest(Net)": n}
                for c, i, n in (("臺股期貨", "外資及陸資", "-102910"), ("臺股期貨", "投信", "100317"), ("小型臺指期貨", "外資及陸資", "-78"))]
        self.assertEqual(db.parse_inst(rows), {"date": "2026-12-31", "foreign": -102910, "trust": 100317})


class Quotes(unittest.TestCase):
    def setUp(self):
        self.q = db.make_quote("X", [["2026-12-29", 100.0], ["2026-12-30", 110.0]])

    def test_change(self):
        self.assertEqual((self.q["change"], self.q["change_pct"]), (10, 10))
        self.assertIsNone(db.make_quote("X", [["2026-12-30", 1.0]]))

    def test_mis(self):
        self.assertEqual(db.parse_mis({"z": "2150.0", "y": "2175.0", "d": "20261231", "t": "13:30:00"}),
                         {"close": 2150, "change": -25, "change_pct": -1.15, "date": "2026-12-31", "time": "13:30"})
        self.assertIsNone(db.parse_mis({"z": "-", "y": "2175", "d": "20261231"}))

    def test_overlay(self):
        live = {"close": 120, "change": 10, "change_pct": 9.09, "date": "2026-12-31", "time": "10:00"}
        self.assertEqual(db.overlay(self.q, live, "X")["series"][-2:], [["2026-12-30", 110.0], ["2026-12-31", 120]])
        same = db.overlay(self.q, {**live, "date": "2026-12-30"}, "X")
        self.assertEqual(same["series"], [["2026-12-29", 100.0], ["2026-12-30", 120]])
        self.assertEqual(db.overlay(self.q, {**live, "date": "2026-12-28"}, "X")["close"], 110)
        self.assertIs(db.overlay(self.q, None, "X"), self.q)
        self.assertEqual(db.overlay(None, live, "X")["close"], 120)


class Signals(unittest.TestCase):
    def test_trend(self):
        self.assertEqual(db.trend([float(i) for i in range(60)]), 1)
        self.assertEqual(db.trend([float(-i) for i in range(60)]), -1)
        self.assertEqual(db.trend([100.0] * 40 + [50.0] * 19 + [60.0]), 0)
        self.assertIsNone(db.trend([1.0] * 59))

    def test_shift(self):
        t = db.technicals([100.0] * 65 + [90.0] * 4 + [120.0])
        self.assertEqual((t["trend"], t["shift"]), (1, 1))
        self.assertIsNone(db.technicals([1.0] * 62)["shift"])

    def lights(self, cash=1.0, chg=1, vix=15.0, tw=1, sox=1):
        q = {"twii": {"close": 1.0}, "vix": {"close": vix}}
        t = {k: {"trend": v, "bias60": 1.0, "chg20": 1.0} for k, v in (("twii", tw), ("sox", sox))}
        return [x["status"] for x in db.build_lights(q, t, {"foreign_cash_yi": cash, "foreign_oi": 1, "foreign_oi_chg": chg})]

    def test_lights(self):
        self.assertEqual(self.lights(), ["green"] * 3)
        self.assertEqual(self.lights(-1, -1, 25, -1), ["red"] * 3)
        self.assertEqual(self.lights(-1, 1, 15, 0, -1), ["yellow"] * 3)
        self.assertEqual([x["status"] for x in db.build_lights({}, {}, {})], [None] * 3)


if __name__ == "__main__":
    unittest.main()
