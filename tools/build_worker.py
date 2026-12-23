"""把 premarket/quote.html 塞進 worker/src.js，產生可直接貼到 Cloudflare 的單一檔案。"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "worker" / "quote-worker.js"


def build() -> str:
    src = (ROOT / "worker" / "src.js").read_text(encoding="utf-8")
    page = (ROOT / "premarket" / "quote.html").read_text(encoding="utf-8")
    assert src.count('"__PAGE__"') == 1
    return ("// 自動產生，請勿直接修改（來源：worker/src.js、premarket/quote.html）\n"
            + src.replace('"__PAGE__"', json.dumps(page, ensure_ascii=False)))


if __name__ == "__main__":
    OUT.write_text(build(), encoding="utf-8")
    print(OUT)
