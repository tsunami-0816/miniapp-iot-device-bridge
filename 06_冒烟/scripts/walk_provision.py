# -*- coding: utf-8 -*-
"""第 6 步阶段二 · 配网页（D-06）用户操作路径走查（Playwright + 自研 H5 预览 runtime + 真实后端 8098 + sim_device.py）。

前提：后端 8098、iot-bridge 中间件、sim 以 device-001 连接、预览服务器 5188 已起；device-001 当前在线或可被重新配网上线。
路径：打开配网页 → 空表单点「开始配网」→ 前端拦截（1001）→ 点「签发凭证」→ 填 SSID/密码 → 点「开始配网」
      → 进度 4 步走到「上线成功」（后端下发 down/provision → sim 回 up/online(nonce) → 页面轮询 online）。
产出：06_冒烟/evidence/16~19_*.png + 06_冒烟/evidence/walk_provision.json
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SMOKE = os.path.dirname(HERE)
EVIDENCE = os.path.join(SMOKE, "evidence")
os.makedirs(EVIDENCE, exist_ok=True)
BASE = "http://127.0.0.1:5188"
for i, a in enumerate(sys.argv):
    if a == "--base" and i + 1 < len(sys.argv):
        BASE = sys.argv[i + 1]

steps = []
console_errors = []


def shot(page, name):
    page.locator("#mp-shell").screenshot(path=os.path.join(EVIDENCE, name))


def step(name, fn):
    t0 = time.time()
    try:
        d = fn()
        steps.append({"name": name, "ok": True, "seconds": round(time.time() - t0, 2), "detail": d})
        print("PASS", name, d)
        return True
    except Exception as e:  # noqa: BLE001
        steps.append({"name": name, "ok": False, "seconds": round(time.time() - t0, 2), "error": str(e)})
        print("FAIL", name, repr(e))
        return False


def main():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 480, "height": 940}, device_scale_factor=2)
        page = ctx.new_page()
        page.set_default_timeout(12000)
        page.on("pageerror", lambda e: console_errors.append("pageerror: " + str(e)))
        page.on("console", lambda m: console_errors.append("console.error: " + m.text) if m.type == "error" else None)

        state = {}

        def s1_open():
            page.goto(BASE + "/#/pages/provision/index")
            page.wait_for_function("window.__mp && window.__mp.currentPage && window.__mp.currentPage()", timeout=15000)
            page.wait_for_selector(".provision-page", timeout=10000)
            page.wait_for_timeout(700)
            txt = page.locator("#mp-body").inner_text()
            assert "配网进度" in txt and "设备与 WiFi" in txt, "配网页未渲染：" + txt[:200]
            assert page.locator("text=开始配网").count() >= 1, "缺少开始配网按钮"
            shot(page, "16_provision_empty.png")
            return {"hasForm": True}

        def s2_empty_intercept():
            page.locator("button", has_text="开始配网").first.click()
            page.wait_for_timeout(500)
            body = page.locator("#mp-body").inner_text()
            assert "WiFi 名称（SSID）" in body and "1001" in body, "空表单应被前端拦截并提示 1001：" + body[:300]
            shot(page, "17_provision_empty_intercept.png")
            return {"errorCode": "1001", "msg": "请输入 WiFi 名称（SSID）"}

        def s3_issue_credential():
            page.locator("button", has_text="签发凭证").first.click()
            page.wait_for_selector(".secret", timeout=10000)
            page.wait_for_function("document.querySelector('.secret') && document.querySelector('.secret').innerText.trim().length >= 32", timeout=10000)
            sec = page.locator(".secret").inner_text().strip()
            assert len(sec) >= 32, "secret 长度异常：" + str(len(sec))
            shot(page, "18_provision_credential.png")
            state["secret_len"] = len(sec)
            return {"secretLen": len(sec)}

        def s4_fill_and_start():
            page.locator('input[placeholder="例如 HomeWiFi-2.4G"]').fill("HomeWiFi-2.4G")
            page.locator('input[placeholder^="输入 WiFi 密码"]').fill("test-pass-123")
            page.wait_for_timeout(200)
            page.locator("button", has_text="开始配网").first.click()
            page.wait_for_selector(".banner--ok", timeout=45000)
            body = page.locator("#mp-body").inner_text()
            assert "上线成功" in body, "未显示上线成功：" + body[:300]
            shot(page, "19_provision_success.png")
            return {"banner": page.locator(".banner--ok").inner_text().strip()}

        ok1 = step("S1 打开配网页（表单渲染）", s1_open)
        ok2 = ok1 and step("N1 空表单点开始配网 → 前端拦截 1001", s2_empty_intercept)
        ok3 = ok2 and step("S2 点签发凭证 → 显示一次性 secret", s3_issue_credential)
        ok4 = ok3 and step("S3 填 SSID/密码 → 开始配网 → 4 步走到上线成功", s4_fill_and_start)

        out = {"base": BASE, "steps": steps, "console_errors": console_errors, "all_ok": all(s["ok"] for s in steps) and len(steps) == 4}
        with open(os.path.join(EVIDENCE, "walk_provision.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        print("RESULT", json.dumps({"all_ok": out["all_ok"], "passed": sum(1 for s in steps if s["ok"]), "total": len(steps), "console_errors": console_errors[:5]}, ensure_ascii=False))
        browser.close()
        return 0 if out["all_ok"] else 1


if __name__ == "__main__":
    sys.exit(main())