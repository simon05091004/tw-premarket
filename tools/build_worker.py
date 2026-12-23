"""把 premarket/quote.html 塞進 worker/src.js，產生可直接貼到 Cloudflare 的單一檔案。"""

from __future__ import annotations

import base64
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "worker" / "quote-worker.js"


# 只有雲端版需要：加到主畫面後像 App 一樣全螢幕開啟
APP_HEAD = """<link rel="manifest" href="/manifest.webmanifest">
<link rel="apple-touch-icon" href="/icon-180.png">
<link rel="icon" href="/icon-192.png">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="籌碼判讀">
<meta name="theme-color" content="#f6f6f3" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#141618" media="(prefers-color-scheme: dark)">"""


def build() -> str:
    src = (ROOT / "worker" / "src.js").read_text(encoding="utf-8")
    page = (ROOT / "premarket" / "quote.html").read_text(encoding="utf-8")
    icons = {n: base64.b64encode((ROOT / "worker" / f"icon-{n}.png").read_bytes()).decode()
             for n in ("180", "192", "512")}
    assert src.count('"__PAGE__"') == src.count('"__ICONS__"') == page.count("<!--APP-->") == 1
    page = page.replace("<!--APP-->", APP_HEAD)
    src = src.replace('"__ICONS__"', json.dumps(icons))
    return ("// 自動產生，請勿直接修改（來源：worker/src.js、premarket/quote.html）\n"
            + src.replace('"__PAGE__"', json.dumps(page, ensure_ascii=False)))


if __name__ == "__main__":
    OUT.write_text(build(), encoding="utf-8")
    print(OUT)
