"""
期交所開放 API 的抓取（不連網）。

fixtures 是 2027-01-02 從 openapi.taifex.com.tw 抓到的原始回應（2026-12-31 那天，
只留台指期三種契約），以及舊下載頁還能用時產出的 12/28～12/31 盤後 payload。
最重要的一組測試是重算 12/31：新來源加上歷史，要跟舊來源當天存下的數字一模一樣。
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import requests  # noqa: E402

from premarket import fetch, fetch_post  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures"


def _load(name: str):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


DAILY = _load("taifex_openapi_daily_20261231.json")
INST = _load("taifex_openapi_inst_20261231.json")
STORED = _load("postpayload_futures_20261228-31.json")
D31 = date(2026, 12, 31)
# 2027-01-01 休市，1/4 是下一個交易日
TRADE_DATES = ["2026-12-23", "2026-12-24", "2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31"]


class TaifexCase(unittest.TestCase):
    """每個測試有自己的歷史資料夾與假 API，不碰 docs/data、不連網。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.api = {fetch.TAIFEX_DAILY: DAILY, fetch.TAIFEX_INST: INST}
        self.calls: list[str] = []

        def fake(url, params=None):
            self.calls.append(url)
            return self.api.get(url)

        for p in (
            mock.patch.object(fetch, "PAYLOAD_DIR", self.dir),
            mock.patch.object(fetch, "_taifex_cache", {}),
            mock.patch.object(fetch, "_get_json", side_effect=fake),
        ):
            p.start()
            self.addCleanup(p.stop)

    def save(self, prefix: str, ds: str, payload: dict) -> None:
        (self.dir / f"{prefix}-{ds}.json").write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )

    def save_history(self, *days: str) -> None:
        for ds in days:
            self.save("postpayload", ds, STORED[ds])


class TestReplay1231(TaifexCase):
    """新來源重算 12/31，要等於舊來源當天存下的結果。"""

    def setUp(self):
        super().setUp()
        self.save_history("2026-12-28", "2026-12-29", "2026-12-30")
        self.want = STORED["2026-12-31"]

    def test_tx(self):
        self.assertEqual(fetch.fetch_taifex_tx(D31), self.want["taifex_tx"])

    def test_oi_series(self):
        got = fetch.fetch_futures_oi_series(D31, trade_dates=TRADE_DATES)
        self.assertEqual(got, self.want["futures_oi_series"])

    def test_foreign_retail(self):
        got = fetch_post.fetch_foreign_retail_futures(D31, trade_dates=TRADE_DATES)
        self.assertEqual(got, self.want["foreign_retail_futures"])

    def test_basis(self):
        closes = {r["date"]: r["現貨收盤"] for r in self.want["basis_trend"]["序列"]}
        self.assertEqual(fetch_post.fetch_basis_series(D31, closes), self.want["basis_trend"])

    def test_premarket_institutional(self):
        self.assertEqual(
            fetch.fetch_taifex_institutional(D31, TRADE_DATES),
            {
                "外資台指期淨未平倉口數": -102910.0, "外資台指期淨未平倉_較前日增減": 1642,
                "投信台指期淨未平倉口數": 100317.0, "投信台指期淨未平倉_較前日增減": -354,
                "自營商台指期淨未平倉口數": -3574.0, "自營商台指期淨未平倉_較前日增減": -158,
                "未平倉日期": "2026-12-31",
            },
        )

    def test_each_endpoint_is_requested_once_and_never_the_blocked_site(self):
        fetch.fetch_taifex_tx(D31)
        fetch.fetch_taifex_institutional(D31, TRADE_DATES)
        fetch_post.fetch_foreign_retail_futures(D31, trade_dates=TRADE_DATES)
        self.assertEqual(sorted(self.calls), sorted([fetch.TAIFEX_DAILY, fetch.TAIFEX_INST]))
        self.assertTrue(all(u.startswith("https://openapi.taifex.com.tw/") for u in self.calls))


class TestWrongDateIsMissing(TaifexCase):
    """API 還停在 12/31 時問 1/4：歷史再齊也不能拿 12/31 的數字頂替。"""

    def setUp(self):
        super().setUp()
        self.save_history("2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31")
        self.day = date(2027, 1, 4)
        self.dates = TRADE_DATES + ["2027-01-04"]

    def test_everything_is_none(self):
        closes = {d: 38000.0 for d in self.dates}
        self.assertIsNone(fetch.fetch_taifex_tx(self.day))
        self.assertIsNone(fetch.fetch_futures_oi_series(self.day, trade_dates=self.dates))
        self.assertIsNone(fetch.fetch_taifex_institutional(self.day, self.dates))
        self.assertIsNone(
            fetch_post.fetch_foreign_retail_futures(self.day, trade_dates=self.dates))
        self.assertIsNone(fetch_post.fetch_basis_series(self.day, closes))

    def test_unusable_response_is_missing_not_a_crash(self):
        for bad in (None, {"error": "x"}, ["x"], [{}], [{"Date": "20270104", "Contract": "TX"}]):
            with self.subTest(bad=bad), mock.patch.object(fetch, "_taifex_cache", {}):
                self.api = {fetch.TAIFEX_DAILY: bad, fetch.TAIFEX_INST: bad}
                self.assertIsNone(fetch.fetch_taifex_tx(self.day))
                self.assertIsNone(fetch.fetch_taifex_institutional(self.day, self.dates))
                self.assertIsNone(fetch_post.fetch_foreign_retail_futures(self.day))


class TestSavedDataForTheSameDay(TaifexCase):
    def test_api_moved_on_but_that_day_was_saved(self):
        # 問 12/30、API 已經是 12/31：用 12/30 盤後自己存下的那份，日期仍然對得上
        self.save_history("2026-12-28", "2026-12-29", "2026-12-30")
        d30 = date(2026, 12, 30)
        self.assertEqual(fetch.fetch_taifex_tx(d30), STORED["2026-12-30"]["taifex_tx"])
        got = fetch.fetch_futures_oi_series(d30, trade_dates=TRADE_DATES)
        self.assertEqual(got[-1]["date"], "2026-12-30")
        self.assertEqual(got[-1]["外資單日增減"], -2558)

    def test_future_files_are_not_used(self):
        self.save_history("2026-12-31")
        self.assertIsNone(fetch.fetch_taifex_tx(date(2026, 12, 30)))

    def test_corrupt_file_is_skipped(self):
        self.save_history("2026-12-30")
        (self.dir / "postpayload-2026-12-29.json").write_text("{壞掉", encoding="utf-8")
        got = fetch.fetch_futures_oi_series(D31, trade_dates=TRADE_DATES)
        self.assertEqual(got[-1]["外資單日增減"], 1642)


class TestGapsInHistory(TaifexCase):
    """缺了前一交易日時，不能把兩天的變動寫成單日增減。"""

    def _only(self, ds: str) -> None:
        # 只留 ds 那一天（存檔的序列會帶著更早幾天）
        q = json.loads(json.dumps(STORED[ds]))
        q["futures_oi_series"] = q["futures_oi_series"][-1:]
        for k in ("foreign_retail_futures", "basis_trend"):
            q[k]["序列"] = q[k]["序列"][-1:]
        self.save("postpayload", ds, q)

    def test_no_change_across_a_missing_day(self):
        self._only("2026-12-29")
        got = fetch.fetch_futures_oi_series(D31, trade_dates=TRADE_DATES)
        self.assertEqual([r["date"] for r in got], ["2026-12-31"])
        self.assertNotIn("外資單日增減", got[0])
        self.assertNotIn("外資台指期淨未平倉_較前日增減",
                         fetch.fetch_taifex_institutional(D31, TRADE_DATES))

        fr = fetch_post.fetch_foreign_retail_futures(D31, trade_dates=TRADE_DATES)["序列"]
        self.assertEqual([r["date"] for r in fr], ["2026-12-31"])
        self.assertNotIn("外資大小單日增減", fr[0])

        basis = fetch_post.fetch_basis_series(D31, {d: 38000.0 for d in TRADE_DATES})
        self.assertIsNone(basis["前日價差"])

    def test_next_mornings_premarket_fills_a_missed_postmarket(self):
        self._only("2026-12-29")
        self.save("payload", "2026-12-31", {
            "taifex_tx": {"day_session": {"close": 39205.0}, "day_session_date": "2026-12-30"},
            "institutional_futures": {
                "外資台指期淨未平倉口數": -104552.0, "未平倉日期": "2026-12-30"},
        })
        got = fetch.fetch_futures_oi_series(D31, trade_dates=TRADE_DATES)
        self.assertEqual(got[-1]["外資單日增減"], 1642)
        basis = fetch_post.fetch_basis_series(D31, {d: 38000.0 for d in TRADE_DATES})
        self.assertEqual([r["date"] for r in basis["序列"]],
                         ["2026-12-29", "2026-12-30", "2026-12-31"])

    def test_adjacency(self):
        adj = fetch._adjacent
        self.assertTrue(adj("2026-12-24", "2026-12-28", TRADE_DATES))   # 12/25 休市
        self.assertFalse(adj("2026-12-29", "2026-12-31", TRADE_DATES))
        # 沒有交易日清單：週末可以跨，平日不行（寧可少一筆增減）
        self.assertTrue(adj("2026-12-18", "2026-12-21", None))
        self.assertFalse(adj("2026-12-24", "2026-12-28", None))


class TestParsing(TaifexCase):
    def test_near_month_ignores_weekly_and_spread_contracts(self):
        weekly = {**DAILY[0], "Contract": "TX", "ContractMonth(Week)": "202612W5", "Last": "1"}
        spread = {**weekly, "ContractMonth(Week)": "202612/202701"}
        self.api[fetch.TAIFEX_DAILY] = [weekly, spread, *DAILY]
        self.assertEqual(fetch.fetch_taifex_tx(D31)["near_month"], "202701")

    def test_mini_is_not_confused_with_micro(self):
        self.assertEqual(
            fetch.taifex_inst_net("小型臺指期貨")["2026-12-31"],
            {"外資": -78.0, "投信": -30.0, "自營商": -7509.0},
        )


class TestFailureReasonIsVisible(unittest.TestCase):
    """Actions 上被拒絕時，run 頁面要看得到狀態碼，而不是只有「沒有資料」。"""

    def test_http_status_reaches_the_annotation(self):
        r = requests.Response()
        r.status_code, r.reason, r.url = 403, "Forbidden", fetch.TAIFEX_DAILY
        out = io.StringIO()
        with mock.patch.object(fetch.requests, "request", return_value=r) as req, \
                mock.patch.object(fetch.time, "sleep"), \
                mock.patch.object(fetch, "_taifex_cache", {}), \
                mock.patch.object(fetch, "_last_error", {}), \
                mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}), \
                contextlib.redirect_stdout(out):
            self.assertEqual(fetch.taifex_daily("TX"), [])
            self.assertEqual(fetch.taifex_daily("MTX"), [])
        self.assertEqual(req.call_count, fetch.RETRIES)  # 第二個商品不再重試一輪
        notes = [l for l in out.getvalue().splitlines() if l.startswith("::warning::")]
        self.assertEqual(len(notes), 1)
        self.assertIn("DailyMarketReportFut", notes[0])
        self.assertIn("403", notes[0])


class TestPremarketNightSession(TaifexCase):
    """夜盤掛在「結束那天」：1/4 盤前要的是 1/4 的盤後，12/31 的已經過期。"""

    def _build(self):
        names = ("fetch_us_market", "fetch_taiex_ohlc", "fetch_taiex_turnover",
                 "fetch_institutional_cash", "fetch_margin", "fetch_stock_close",
                 "fetch_tpex_index")
        with mock.patch.multiple(fetch, **{n: mock.Mock(return_value=None) for n in names}), \
                mock.patch.object(fetch, "fetch_us_market", return_value={}), \
                mock.patch.object(fetch, "fetch_taiex_ohlc", return_value=[
                    {"date": d, "open": 1.0, "high": 1.0, "low": 1.0, "close": 38835.27}
                    for d in TRADE_DATES]):
            return fetch.build_payload(D31, date(2027, 1, 4))

    def test_only_yesterdays_night_is_flagged_stale_and_not_derived(self):
        p = self._build()
        self.assertEqual(p.taifex_tx["day_session"]["close"], 38870.0)
        self.assertEqual(p.taifex_tx["night_session_date"], "2026-12-31")
        self.assertTrue(any("最新夜盤台指期" in m for m in p.missing))
        self.assertNotIn("夜盤台指期收盤", p.derived)
        self.assertEqual(p.derived["日盤台指期收盤"], 38870.0)
        self.assertEqual(p.derived["外資台指期淨未平倉口數"], -102910.0)

    def test_todays_night_is_used_when_the_api_has_it(self):
        night = next(r for r in DAILY if r["Contract"] == "TX" and r["TradingSession"] == "盤後")
        self.api[fetch.TAIFEX_DAILY] = [*DAILY, {**night, "Date": "20270104", "Last": "39000"}]
        p = self._build()
        self.assertEqual(p.taifex_tx["night_session_date"], "2027-01-04")
        self.assertEqual(p.derived["夜盤台指期收盤"], 39000.0)
        self.assertFalse(any("夜盤" in m for m in p.missing))


if __name__ == "__main__":
    unittest.main()
