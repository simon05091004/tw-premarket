"""手機雲端版（JavaScript）必須和電腦版（Python）算出一樣的結果。需要 node。"""

from __future__ import annotations

import json
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from premarket import quote  # noqa: E402
from premarket.quote_analysis import analyze, round_tick  # noqa: E402
from tools.build_worker import OUT, build  # noqa: E402

FIX = ROOT / "tests" / "fixtures"
RUN = """
import {readFileSync} from "node:fs";
import {analyze, parseQuote, parseInstitution} from "./w.mjs";
const d = JSON.parse(readFileSync(0, "utf8"));
console.log(JSON.stringify({a: d.cases.map(c => analyze(...c)),
  q: d.quotes.map(parseQuote), i: d.insts.map(parseInstitution)}));
"""


def case(rng: random.Random):
    etf = rng.random() < 0.4
    p = rng.choice([8, 30, 87, 300, 800, 2000]) * rng.uniform(0.8, 1.2)
    daily = []
    for i in range(rng.choice([0, 3, 15, 40, 130])):
        o, c = p, p * rng.uniform(0.96, 1.04)
        hi, lo = max(o, c) * rng.uniform(1, 1.02), min(o, c) * rng.uniform(0.98, 1)
        daily.append({"date": f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}",
                      **{k: round_tick(v, etf) for k, v in
                         dict(open=o, high=hi, low=lo, close=c).items()},
                      "volume": rng.randint(0, 9_000_000) / 1000})
        p = c
    price = round_tick(p, etf)
    n = lambda hi: rng.randint(0, hi)  # noqa: E731
    side = lambda s: [{"price": round_tick(price * (1 + s * i * 0.002), etf),  # noqa: E731
                       "volume": n(500) + 1} for i in range(1, 6)] if rng.random() < 0.85 else []
    inst = []
    for i in range(rng.choice([0, 4, 8])):
        f, t, d = (rng.randint(-900, 900) for _ in range(3))
        inst.append({"date": f"2026-12-{10 + i}", "foreign": f, "trust": t, "dealer": d,
                     "total": f + t + d, "volume": n(20000)})
    q = {"price": price, "prev_close": round_tick(price * rng.uniform(0.95, 1.05), etf),
         "high": round_tick(price * rng.uniform(1, 1.04), etf),
         "low": round_tick(price * rng.uniform(0.96, 1), etf),
         "avg_price": rng.choice([None, round(price * rng.uniform(0.98, 1.02), 2)]),
         "volume": n(9000), "in_volume": rng.choice([None, n(5000)]), "out_volume": n(5000),
         "bids": side(-1), "asks": side(1), "date": "2026-12-23",
         "closed": rng.random() < 0.7, "etf": etf}
    return [q, daily, inst]


class Worker(unittest.TestCase):
    maxDiff = None

    def test_built_file_is_current(self):
        self.assertEqual(OUT.read_text(encoding="utf-8"), build(),
                         "請重跑 python tools/build_worker.py")

    @unittest.skipUnless(shutil.which("node"), "沒有 node")
    def test_same_result_as_python(self):
        rng = random.Random(20261223)
        cases = [case(rng) for _ in range(1500)]
        quotes = [(FIX / f).read_text(encoding="utf-8")
                  for f in ("yahoo_quote_0050.html", "yahoo_quote_3447_limit_up.html")]
        insts = [(FIX / "yahoo_inst_0050.html").read_text(encoding="utf-8")]
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "w.mjs").write_text(build(), encoding="utf-8")
            Path(tmp, "run.mjs").write_text(RUN, encoding="utf-8")
            r = subprocess.run(["node", "run.mjs"], cwd=tmp, capture_output=True, text=True,
                               encoding="utf-8", timeout=60,
                               input=json.dumps({"cases": cases, "quotes": quotes, "insts": insts}))
        self.assertEqual(r.returncode, 0, r.stderr)
        js = json.loads(r.stdout)
        self.assertEqual(js["q"], [quote.parse_quote(h) for h in quotes])
        self.assertEqual(js["i"], [quote.parse_institution(h) for h in insts])
        seen = set()
        for i, (c, got) in enumerate(zip(cases, js["a"])):
            want = analyze(*c)
            seen.add(want["action"])
            self.assertEqual(got, want, f"第 {i} 組")
        self.assertEqual(seen, {"偏多", "偏空", "觀望", "資料不足", "漲停鎖住", "跌停鎖住"})


if __name__ == "__main__":
    unittest.main()
