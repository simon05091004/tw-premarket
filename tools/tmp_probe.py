"""臨時：把每次請求的實際結果寫成 annotation（不登入也讀得到）。測完就刪。"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from premarket import fetch  # noqa: E402

TRIES, GAP = 3, 20  # 每支照正式程式的同一種請求試三次，只為了分清偶發與固定


def note(ok: bool, msg: str) -> None:
    print(f"::{'notice' if ok else 'warning'}::{' '.join(msg.split())}", flush=True)


def probe_taifex(name: str) -> None:
    for i in range(1, TRIES + 1):
        if i > 1:
            time.sleep(GAP)
        t = time.monotonic()
        try:
            r = fetch.requests.get(fetch.TAIFEX_API + name, headers=fetch.UA, timeout=fetch.TIMEOUT)
        except Exception as exc:  # noqa: BLE001
            note(False, f"{name} #{i} 連線失敗 {type(exc).__name__}: {exc}")
            continue
        try:
            dates = sorted({str(x.get("Date")) for x in r.json()})
        except Exception as exc:  # noqa: BLE001
            dates = f"不是預期的 JSON（{type(exc).__name__}）開頭 {r.text[:80]!r}"
        h = {k: r.headers.get(k) for k in ("server", "cf-mitigated", "content-type", "last-modified")}
        note(r.ok and isinstance(dates, list),
             f"{name} #{i} HTTP {r.status_code}，{len(r.content)} bytes，"
             f"{time.monotonic() - t:.1f}s，日期 {dates}，{h}")


def probe_yahoo() -> None:
    import yfinance as yf

    yf.config.debug.hide_exceptions = False  # 要看到實際原因，不要只拿到空表
    for i in range(1, TRIES + 1):
        if i > 1:
            time.sleep(GAP)
        try:
            df = yf.Ticker("^DJI").history(period="5d")
            note(not df.empty, f"Yahoo ^DJI #{i}：{len(df)} 列"
                 + (f"，最後 {df.index[-1].date()} 收 {df['Close'].iloc[-1]:.2f}" if len(df) else ""))
        except Exception as exc:  # noqa: BLE001
            note(False, f"Yahoo ^DJI #{i} 失敗 {type(exc).__name__}: {exc}")


def probe_fetchers() -> None:
    tx, inst = fetch.taifex_daily("TX"), fetch.taifex_inst_net("臺股期貨")
    note(bool(tx and inst), f"正式函式：TX {len(tx)} 列，三大法人 {inst}")


arg = sys.argv[1]
{"yahoo": probe_yahoo, "fetchers": probe_fetchers}.get(arg, lambda: probe_taifex(arg))()
