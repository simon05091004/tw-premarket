"""Yahoo 頁面解析測試。fixtures 是 2026-12-23 收盤後真實頁面裡截出的 JSON。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from premarket import quote  # noqa: E402

FIX = Path(__file__).parent / "fixtures"


def read(name):
    return (FIX / name).read_text(encoding="utf-8")


class Parse(unittest.TestCase):
    def test_quote(self):
        q = quote.parse_quote(read("yahoo_quote_0050.html"))
        self.assertEqual((q["code"], q["price"], q["prev_close"]), ("0050", 87.05, 90.45))
        self.assertEqual((q["in_volume"], q["out_volume"]), (97228, 67440))
        self.assertEqual(q["bids"][1], {"price": 87.0, "volume": 6710})
        self.assertEqual((q["date"], q["closed"], q["etf"]), ("2026-12-23", True, True))

    def test_limit_up_has_no_asks(self):
        q = quote.parse_quote(read("yahoo_quote_3447_limit_up.html"))
        self.assertEqual(q["asks"], [])
        inst = quote.parse_institution(read("yahoo_inst_0050.html"))
        self.assertEqual(quote.analyze(q, [], inst)["action"], "漲停鎖住")

    def test_institution(self):
        rows = quote.parse_institution(read("yahoo_inst_0050.html"))
        self.assertEqual(len(rows), 8)
        self.assertEqual([r["date"] for r in rows], sorted(r["date"] for r in rows))
        for r in rows:
            self.assertAlmostEqual(r["foreign"] + r["trust"] + r["dealer"], r["total"], delta=2)

    def test_changed_page_is_an_error_not_a_guess(self):
        with self.assertRaises(quote.QuoteError):
            quote.parse_quote("<html>改版了</html>")

    def test_code(self):
        self.assertEqual(quote.clean_code(" 6488.two "), "6488")
        self.assertEqual(quote.clean_code("00679b"), "00679B")
        for bad in ("", "../x", "台積電", "12"):
            with self.assertRaises(quote.QuoteError):
                quote.clean_code(bad)


class Lookup(unittest.TestCase):
    def test_history_failure_still_answers(self):
        quote._cache.clear()

        def get(url, **kw):
            if url.endswith("/0050"):
                return mock.Mock(text=read("yahoo_quote_0050.html"))
            raise quote.QuoteError("掛了")

        with mock.patch.object(quote, "_get", get), self.assertLogs(quote.log, "WARNING"):
            d = quote.lookup("0050")
        quote._cache.clear()
        self.assertEqual(d["quote"]["code"], "0050")
        self.assertLess(d["analysis"]["coverage"], 0.6)
        self.assertEqual(d["analysis"]["action"], "資料不足")


if __name__ == "__main__":
    unittest.main()
