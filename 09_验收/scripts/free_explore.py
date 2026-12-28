# -*- coding: utf-8 -*-
"""第 9 步 AI 自由探索（先于验收清单执行，模拟真实用户随机走 + 异常路径 + 返回键）。
产出：09_验收/evidence/free_explore.json + free_explore/*.png
"""
import json
import os
import time
from pathlib import Path

BASE = "http://127.0.0.1:5188"
HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "evidence"
SHOTS = OUT / "free_explore"
OUT.mkdir(parents=True, exist_ok=True)
SHOTS.mkdir(parents=True, exist_ok=True)


def main():
    from playwright.sync_api import sync_playwright

    observations = []
    console_errors = []
    page_errors = []

    def shot(page, name):
        try:
            page.screenshot(path=str(SHOTS / name), full_page=True)
        except Exception as e:  # noqa: BLE001
            console_errors.append("screenshot:" + str(e))

    def nav(page, route):
        # 先 about:blank 再加载目标 hash 路由，确保是完整页面加载（真实用户重新打开链接）
        page.goto("about:blank")
        page.goto(BASE + "/" + route.lstrip("/"))
        wait_mp(page)

    def wait_mp(page):
        page.wait_for_function("window.__mp && window.__mp.currentPage && window.__mp.currentPage()", timeout=15000)
        page.wait_for_timeout(300)

    def note(step, page, detail):
        try:
            txt = page.locator("#mp-body").inner_text(timeout=1500)
        except Exception:
            txt = ""
        observations.append({
            "step": step,
            "url": page.url,
            "detail": detail,
            "text_excerpt": txt[:260].replace("\n", " | "),
        })
        print("OBS", step, detail)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 480, "height": 940}, device_scale_factor=2)
        page = ctx.new_page()
        page.set_default_timeout(10000)
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)

        # 1. 正常起手：首页、刷新、看设备
        nav(page, "#/pages/index/index")
        page.wait_for_selector(".device-card", timeout=15000)
        page.wait_for_timeout(500)
        cards = page.locator(".device-card").count()
        shot(page, "01_index.png")
        note("01_index", page, {"cards": cards, "current": page.evaluate("window.__mp.currentPage().route")})
        page.locator("button", has_text="刷新").first.click()
        page.wait_for_timeout(1200)
        note("02_index_refresh", page, {"cards_after_refresh": page.locator(".device-card").count()})

        # 2. 正常点进设备详情，看实时连接，再返回
        card = page.locator(".device-card", has_text="device-001")
        card.locator("button", has_text="查看详情").click()
        page.wait_for_selector(".device-head", timeout=12000)
        wait_mp(page)
        page.wait_for_timeout(1200)
        detail_txt = page.locator(".device-head").inner_text().replace("\n", " | ")
        shot(page, "02_device_detail.png")
        note("03_device_detail", page, {"head": detail_txt[:180], "route": page.evaluate("window.__mp.currentPage().route")})
        if page.locator("#mp-back").count():
            page.locator("#mp-back").first.click()
            page.wait_for_timeout(500)
            note("04_back_from_device", page, {"route": page.evaluate("window.__mp.currentPage().route"), "stack": page.evaluate("window.__mp.stack()")})

        # 3. 首页 → 配网页：换 nonce、签发凭证
        if page.evaluate("window.__mp.currentPage().route") != "pages/index/index":
            nav(page, "#/pages/index/index")
            page.wait_for_selector(".device-card", timeout=12000)
        page.locator("button", has_text="配网").first.click()
        page.wait_for_selector(".provision-page", timeout=12000)
        wait_mp(page)
        nonce_before = page.locator("input").nth(3).input_value()
        page.locator("button", has_text="换一个").click()
        page.wait_for_timeout(250)
        nonce_after = page.locator("input").nth(3).input_value()
        page.locator("button", has_text="签发凭证").click()
        page.wait_for_selector(".secret", timeout=10000)
        secret_len = len(page.locator(".secret").inner_text().strip())
        shot(page, "03_provision.png")
        note("05_provision", page, {"nonce_changed": nonce_before != nonce_after, "secret_len": secret_len})
        # 返回键
        if page.locator("#mp-back").count():
            page.locator("#mp-back").first.click()
            page.wait_for_timeout(600)
            note("06_back_from_provision", page, {"route": page.evaluate("window.__mp.currentPage().route")})

        # 4. 设备页 → 素材编辑 → 返回 → OTA → 返回（不提交写操作）
        nav(page, "#/pages/device/index?sn=device-001")
        page.wait_for_selector(".device-head", timeout=12000)
        page.locator("button", has_text="素材编辑").click()
        page.wait_for_selector(".editor-page", timeout=12000)
        wait_mp(page)
        editor_txt = page.locator(".editor-page").inner_text().replace("\n", " | ")
        shot(page, "04_editor_initial.png")
        note("07_editor_initial", page, {"has_choose": "选择图片" in editor_txt, "assets": page.locator(".asset-row").count()})
        page.locator("#mp-back").first.click()
        page.wait_for_selector(".device-head", timeout=10000)
        page.locator("button", has_text="OTA 升级").click()
        page.wait_for_selector(".ota-page", timeout=12000)
        wait_mp(page)
        page.wait_for_timeout(1200)
        ota_txt = page.locator(".ota-page").inner_text().replace("\n", " | ")
        shot(page, "05_ota_initial.png")
        note("08_ota_initial", page, {"has_update": "发现新版本" in ota_txt, "text": ota_txt[:220]})
        if page.locator("#mp-back").count():
            page.locator("#mp-back").first.click()
            page.wait_for_timeout(600)
            note("09_back_from_ota", page, {"route": page.evaluate("window.__mp.currentPage().route")})

        # 5. 我的页、返回、退出弹窗（只点取消，避免清登录态）
        nav(page, "#/pages/mine/index")
        page.wait_for_selector(".mine-openid", timeout=12000)
        page.wait_for_function("document.querySelector('.mine-openid') && document.querySelector('.mine-openid').innerText.length > 5", timeout=10000)
        nums = [e.inner_text().strip() for e in page.locator(".mine-stat__num").all()]
        page.locator("button", has_text="退出登录").click()
        page.wait_for_timeout(400)
        modal_seen = page.locator("text=将清除本机登录态").count() > 0 or "退出登录" in page.locator("#mp-body").inner_text()
        # 点取消按钮，若 runtime 支持
        cancel = page.locator("button", has_text="取消")
        if cancel.count():
            cancel.first.click()
            page.wait_for_timeout(300)
        shot(page, "06_mine.png")
        note("10_mine", page, {"stats": nums, "logout_modal": modal_seen})
        page.locator("button", has_text="返回设备列表").click()
        page.wait_for_timeout(800)
        note("11_mine_to_index", page, {"route": page.evaluate("window.__mp.currentPage().route")})

        # 6. 异常/缺参数/未知路由自由探查
        probe_routes = [
            ("12_guard_notice", "/#/pages/index/index?guard=1&from=probe"),
            ("13_device_no_sn", "/#/pages/device/index"),
            ("14_ota_no_sn", "/#/pkg-media/ota/index"),
            ("15_editor_no_sn", "/#/pkg-media/editor/index"),
        ]
        for name, route in probe_routes:
            try:
                nav(page, route)
                page.wait_for_timeout(900)
                shot(page, name + ".png")
                note(name, page, {"route": page.evaluate("window.__mp.currentPage().route"), "stack": page.evaluate("window.__mp.stack()")})
            except Exception as e:  # noqa: BLE001
                note(name, page, {"exception": str(e)})

        # 7. 失效 token 自由探查：写入坏 token 打开我的页
        nav(page, "#/pages/index/index")
        page.evaluate("localStorage.setItem('iot_token', JSON.stringify('bad.token.probe'))")
        nav(page, "#/pages/mine/index")
        page.wait_for_timeout(1500)
        shot(page, "17_bad_token_mine.png")
        note("17_bad_token_mine", page, {"route": page.evaluate("window.__mp.currentPage().route"), "stack": page.evaluate("window.__mp.stack()")})

        # 收尾：清掉坏 token，回首页，让正常登录跑一遍
        page.evaluate("localStorage.removeItem('iot_token'); localStorage.removeItem('iot_openid')")
        nav(page, "#/pages/index/index")
        page.wait_for_selector(".device-card", timeout=15000)
        note("18_recover_index", page, {"cards": page.locator(".device-card").count()})

        runtime_errs = page.evaluate("window.__mp && window.__mp.state ? window.__mp.state.errors.slice() : []")
        result = {
            "finishedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
            "base": BASE,
            "observations": observations,
            "runtimeErrors": runtime_errs,
            "consoleErrors": console_errors[:30],
            "pageErrors": page_errors[:30],
        }
        (OUT / "free_explore.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        browser.close()
        print("FREE_EXPLORE_DONE", len(observations), "runtimeErr=", len(runtime_errs), "consoleErr=", len(console_errors), "pageErr=", len(page_errors))


if __name__ == "__main__":
    main()