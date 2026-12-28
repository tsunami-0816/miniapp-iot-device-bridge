# -*- coding: utf-8 -*-
"""用 Playwright(Chromium) 打开本地生成的 Allure HTML 报告并截图，落 screenshots/allure_overview.png。

Allure 页面用 XHR 读 data/*.json，file:// 会被 CORS 拦，所以临时起 127.0.0.1 随机端口 http 服务。
用法：py -3.11 -X utf8 tools/shoot_allure.py
"""
import functools
import http.server
import socketserver
import threading
import sys
from pathlib import Path

QA = Path(__file__).resolve().parents[1]
HTML = QA / "reports" / "html"
OUT = QA / "screenshots" / "allure_overview.png"


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def main():
    if not (HTML / "index.html").exists():
        print("NO_ALLURE_HTML", HTML)
        return 2
    OUT.parent.mkdir(parents=True, exist_ok=True)
    handler = functools.partial(Quiet, directory=str(HTML))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    url = "http://127.0.0.1:%d/index.html" % port
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 1440, "height": 900})
            pg.goto(url, wait_until="networkidle", timeout=30000)
            pg.wait_for_timeout(2500)
            pg.screenshot(path=str(OUT), full_page=False)
            title = pg.title()
            # 概览页文本取证（防白屏假截图）
            body = pg.inner_text("body")[:400].replace("\n", " | ")
            b.close()
        print("SHOT_OK", OUT, OUT.stat().st_size, "title=", title)
        print("BODY:", body)
    except Exception as e:
        print("SHOT_FAIL", type(e).__name__, str(e)[:300])
        return 1
    finally:
        httpd.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())