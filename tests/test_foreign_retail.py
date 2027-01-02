"""
外資大小與韭菜指數。

fixtures 是期交所舊下載頁 2026-12-14～17 的原始 CSV（三大法人大台、小台、小台每日行情；
行情檔的價差列只留幾列當干擾）。期望值取自一張公開流傳的籌碼表 ——
這兩欄要跟市面的口徑一致，讀者拿報告去對別人的表時才不會差一截。
"""

from __future__ import annotations

import csv
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from premarket import fetch, fetch_post  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures"
DAYS = [date(2026, 12, d) for d in (14, 15, 16, 17)]


def _csv_rows(name: str) -> list[dict]:
    with open(FIX / name, encoding="utf-8", newline="") as f:
        return [{k.strip(): v for k, v in r.items() if k} for r in csv.DictReader(f)]


def _api(day: date) -> dict[str, list[dict]]:
    """把 fixtures 中某一天的列改成開放 API 的欄位名 —— 它一次只給一天。"""
    ds = day.strftime("%Y/%m/%d")
    inst = [
        {"Date": day.strftime("%Y%m%d"), "ContractCode": name, "Item": r["身份別"],
         "OpenInterest(Net)": r["多空未平倉口數淨額"]}
        for code, name in (("TXF", "臺股期貨"), ("MXF", "小型臺指期貨"))
        for r in _csv_rows(f"taifex_inst_{code}_20261214-17.csv") if r["日期"] == ds
    ]
    daily = [
        {"Date": day.strftime("%Y%m%d"), "Contract": r["契約"],
         "ContractMonth(Week)": r["到期月份(週別)"], "Last": r["收盤價"],
         "OpenInterest": r["未沖銷契約數"], "TradingSession": r["交易時段"]}
        for r in _csv_rows("taifex_daily_MTX_20261214-17.csv") if r["交易日期"] == ds
    ]
    return {fetch.TAIFEX_INST: inst, fetch.TAIFEX_DAILY: daily}


def _fetch(end: date) -> dict | None:
    """照實際運作方式逐日跑：每天只看得到當天的 API，前幾天靠自己存下的 payload。"""
    out = None
    with tempfile.TemporaryDirectory() as tmp, \
            mock.patch.object(fetch, "PAYLOAD_DIR", Path(tmp)):
        for day in [d for d in DAYS if d < end] + [end]:
            api = _api(min(day, DAYS[-1]))  # 12/18 那天 API 還停在 12/17
            with mock.patch.object(fetch, "_taifex_cache", {}), \
                    mock.patch.object(fetch, "_get_json", side_effect=api.get):
                out = fetch_post.fetch_foreign_retail_futures(day)
            (Path(tmp) / f"postpayload-{day}.json").write_text(
                json.dumps({"foreign_retail_futures": out}, ensure_ascii=False), encoding="utf-8")
    return out


class TestMatchesTheChipTable(unittest.TestCase):
    """籌碼表上 12/14～12/17 那四列，兩欄都要一口不差。"""

    @classmethod
    def setUpClass(cls):
        out = _fetch(date(2026, 12, 17))
        assert out is not None
        cls.rows = {r["date"]: r for r in out["序列"]}

    def test_foreign_big_plus_quarter_mini(self):
        want = {"2026-12-14": -91177, "2026-12-15": -93236,
                "2026-12-16": -99536, "2026-12-17": -101842}
        self.assertEqual({k: self.rows[k]["外資大小淨口數"] for k in want}, want)

    def test_leek_index_is_retail_share_of_mini_open_interest(self):
        want = {"2026-12-14": -12.95, "2026-12-15": -3.50,
                "2026-12-16": 14.88, "2026-12-17": 20.09}
        self.assertEqual({k: self.rows[k]["韭菜指數_pct"] for k in want}, want)

    def test_weekly_contracts_count_and_spreads_do_not(self):
        # 12/16：月合約 + W4 89 口 + W5 1 口；價差列不算。少了週契約會變 14.92%
        self.assertEqual(self.rows["2026-12-16"]["小台全市場未平倉"], 27991)

    def test_daily_change_uses_unrounded_values(self):
        # 12/17：-101841.75 − (-99535.75) = -2306
        # 12/16：-99535.75 − (-93235.5) = -6300.25 → -6300
        # 增減一律用未捨入值相減再捨入，不用兩個已捨入的口數相減
        self.assertEqual(self.rows["2026-12-17"]["外資大小單日增減"], -2306)
        self.assertEqual(self.rows["2026-12-16"]["外資大小單日增減"], -6300)
        self.assertNotIn("外資大小單日增減", self.rows["2026-12-14"])  # 視窗第一天沒有前一天

    def test_settlement_day_is_detected_from_the_contract_list(self):
        flags = {k: v["月結算日"] for k, v in self.rows.items()}
        self.assertEqual(flags, {"2026-12-14": False, "2026-12-15": False,
                                 "2026-12-16": True, "2026-12-17": False})


class TestFetchGuards(unittest.TestCase):
    def test_no_data_for_today_means_none_not_yesterdays_numbers(self):
        # 期交所還沒公布時，API 給的是前一天 —— 不能把 12/17 當成 12/18 寫
        self.assertIsNone(_fetch(date(2026, 12, 18)))


class TestRounding(unittest.TestCase):
    def test_half_goes_away_from_zero(self):
        # 11/30 的籌碼表是 -108,298；Python round() 碰到 .5 取偶數，不保證一致
        self.assertEqual(fetch_post._round_half_away(-108297.5), -108298)
        self.assertEqual(fetch_post._round_half_away(-109046.25), -109046)
        self.assertEqual(fetch_post._round_half_away(-99535.75), -99536)
        self.assertEqual(fetch_post._round_half_away(2.5), 3)


class TestSettlementShift(unittest.TestCase):
    def test_holiday_shifted_settlement_still_detected(self):
        # 2027-02 第三個週三是 2/17；若那天休市順延到 2/18，當月合約 2/18 仍在 → 結算日
        self.assertTrue(fetch_post._is_monthly_settlement("2027-02-18", {"202702", "202703"}))
        self.assertFalse(fetch_post._is_monthly_settlement("2027-02-16", {"202702", "202703"}))


class TestDerive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.full = _fetch(date(2026, 12, 17))["序列"]

    def _derive(self, upto: str, index_change: float) -> dict:
        series = [r for r in self.full if r["date"] <= upto]
        return fetch_post._derive_foreign_retail({"序列": series}, index_change)

    def test_rally_day_with_foreign_adding_shorts_and_retail_flipping_long(self):
        # 12/16 結算日：加權 +764 點，外資大小加空 6,300 口，韭菜指數 -3.50% → +14.88%
        d = self._derive("2026-12-16", 764.46)
        self.assertEqual(d["外資大小_動作判定"], "加空")
        self.assertTrue(d["外資大小_與指數反向"])
        self.assertEqual(d["韭菜指數_散戶方向"], "偏多")
        self.assertEqual(d["韭菜指數_正負翻轉"], "由空翻多")
        self.assertEqual(d["韭菜指數_單日變化_pp"], 18.38)
        self.assertTrue(d["外資偏空動作且散戶偏多"])
        self.assertFalse(d["外資偏多動作且散戶偏空"])
        self.assertTrue(d["今日為月結算日"])

    def test_day_after_settlement_is_flagged(self):
        d = self._derive("2026-12-17", 100.0)
        self.assertTrue(d["前一交易日為月結算日"])
        self.assertFalse(d["今日為月結算日"])
        self.assertIsNone(d["韭菜指數_正負翻轉"])  # 14.88 → 20.09 沒有跨過 0

    def test_near_zero_reading_gets_no_retail_direction(self):
        # 12/15 的 -3.50% 在中性帶內：不能寫成「散戶偏空」，組合旗標也不成立
        d = self._derive("2026-12-15", -200.0)
        self.assertEqual(d["韭菜指數_散戶方向"], "接近中性")
        self.assertFalse(d["外資偏空動作且散戶偏多"])
        self.assertFalse(d["外資偏多動作且散戶偏空"])

    def test_small_change_is_flat_and_carries_no_direction(self):
        series = [
            {"date": "2026-12-14", "外資大小淨口數": -90000, "韭菜指數_pct": 12.0},
            {"date": "2026-12-15", "外資大小淨口數": -90300, "外資大小單日增減": -300,
             "韭菜指數_pct": 13.0},
        ]
        d = fetch_post._derive_foreign_retail({"序列": series}, 500.0)
        self.assertEqual(d["外資大小_動作判定"], "持平")      # 300 口 < 500 口門檻
        self.assertNotIn("外資大小_與指數反向", d)
        self.assertFalse(d["外資偏空動作且散戶偏多"])

    def test_flows_through_derive_post(self):
        p = fetch_post.PostPayload(generated_at="2026-12-17T21:23:00+08:00",
                                   session_date="2026-12-17")
        p.foreign_retail_futures = {"序列": self.full}
        d = fetch_post._derive_post(p)
        self.assertEqual(d["外資大小_淨口數"], -101842)
        self.assertEqual(d["韭菜指數_pct"], 20.09)
        # 沒有 K 棒就沒有當日漲跌，不能硬判「與指數反向」
        self.assertNotIn("外資大小_與指數反向", d)


if __name__ == "__main__":
    unittest.main()
