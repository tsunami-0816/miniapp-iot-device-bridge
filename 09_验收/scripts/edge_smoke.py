# -*- coding: utf-8 -*-
"""Edge 冒烟：真实 Edge 打开首页与设备直链，确认渲染与返回入口。"""
import json
import os
import time
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:5188"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "evidence", "edge_smoke.json")
os.environ["NO_PROXY"] = "127.0.0.1,localhost"
os.environ["no_proxy"] = "127.0.0.1,localhost"

res = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "ok": False}
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=EDGE, headless=True)
    pg = b.new_page(viewport={"width": 390, "height": 844})
    pg.goto(BASE + "/#/pages/index/index", wait_until="domcontentloaded")
    pg.wait_for_selector(".device-card", timeout=15000)
    res["cards"] = pg.locator(".device-card").count()
    pg.goto(BASE + "/#/pages/device/index?sn=device-001", wait_until="domcontentloaded")
    pg.reload()
    pg.wait_for_selector(".device-page", timeout=12000)
    res["direct_home_buttons"] = pg.locator(".device-page button", has_text="返回设备列表").count()
    res["ok"] = res["cards"] == 3 and res["direct_home_buttons"] >= 1
    b.close()
json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print(json.dumps(res, ensure_ascii=False))