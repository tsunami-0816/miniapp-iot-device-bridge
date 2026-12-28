# -*- coding: utf-8 -*-
"""H5 预览端到端走查（Playwright + 自研 runtime + 真实后端 8098）。
用法：py -3.11 tests/e2e_preview.py [--base http://127.0.0.1:5188]
前提：后端 8098 已起、iot-bridge 中间件已起、simulator 以 device-001 在跑（device-001 在线）、
      预览服务器 serve.mjs 在 --base 端口运行。脚本会生成测试图 tests/fixtures/sample-1600x1200.png。
产出：evidence/e2e_result.json + evidence/*.png 截图。
"""
import json
import os
import random
import struct
import sys
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
EVIDENCE = os.path.join(ROOT, "evidence")
FIXTURES = os.path.join(HERE, "fixtures")
BASE = "http://127.0.0.1:5188"
for i, a in enumerate(sys.argv):
    if a == "--base" and i + 1 < len(sys.argv):
        BASE = sys.argv[i + 1]
os.makedirs(EVIDENCE, exist_ok=True)
os.makedirs(FIXTURES, exist_ok=True)

FIXTURE = os.path.join(FIXTURES, "sample-1600x1200.png")


def make_fixture(path, w=1600, h=1200):
    """纯标准库生成带噪点的彩色 PNG（避免依赖 PIL）。"""
    if os.path.exists(path) and os.path.getsize(path) > 10000:
        return
    rnd = random.Random(20261225)
    rows = bytearray()
    for y in range(h):
        rows.append(0)  # filter type 0
        base_r = int(255 * y / h)
        for x in range(w):
            n = rnd.randrange(0, 46)
            r = min(255, (base_r + n) & 255)
            g = min(255, (int(255 * x / w) + n) & 255)
            b = (80 + n * 2) & 255
            rows += bytes((r, g, b))

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(rows), 6))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


steps = []
errors = []
console_errors = []


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def shot(page, name):
    sel = page.locator("#mp-shell")
    sel.screenshot(path=os.path.join(EVIDENCE, name))


def run_step(name, fn):
    t0 = time.time()
    try:
        detail = fn()
        steps.append({"name": name, "ok": True, "seconds": round(time.time() - t0, 2), "detail": detail})
        print("PASS", name, detail if detail else "")
        return True
    except Exception as e:  # noqa: BLE001
        steps.append({"name": name, "ok": False, "seconds": round(time.time() - t0, 2), "error": str(e)})
        print("FAIL", name, repr(e))
        return False


def wait_mp(page):
    page.wait_for_function("window.__mp && window.__mp.currentPage && window.__mp.currentPage()", timeout=15000)
    page.wait_for_timeout(250)


def runtime_errors(page):
    return page.evaluate("window.__mp ? window.__mp.state.errors.slice() : ['__mp missing']")


def main():
    make_fixture(FIXTURE)
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 480, "height": 940}, device_scale_factor=2)
        page = ctx.new_page()
        page.set_default_timeout(10000)
        page.on("pageerror", lambda e: console_errors.append("pageerror: " + str(e)))
        page.on("console", lambda m: console_errors.append("console." + m.type + ": " + m.text) if m.type == "error" else None)

        st = {"ctx": ctx, "page": page, "browser": browser}

        def s01_index():
            page.goto(BASE + "/#/pages/index/index")
            wait_mp(page)
            page.wait_for_selector(".device-card", timeout=15000)
            page.wait_for_timeout(400)
            cards = page.locator(".device-card").count()
            check(cards >= 3, "设备卡片应 >=3，实际 %s" % cards)
            card = page.locator(".device-card", has_text="device-001")
            check(card.count() == 1, "应出现 device-001 卡片")
            check("在线" in card.inner_text(), "device-001 应显示在线徽标：" + card.inner_text().replace("\n", "|"))
            check("device-002" in page.locator("#mp-body").inner_text(), "应出现 device-002")
            shot(page, "01_index_list.png")
            return {"cards": cards}

        def s02_mine():
            pg = ctx.new_page()
            pg.set_default_timeout(10000)
            pg.on("pageerror", lambda e: console_errors.append("pageerror: " + str(e)))
            pg.goto(BASE + "/#/pages/mine/index")
            wait_mp(pg)
            pg.wait_for_selector(".mine-openid", timeout=15000)
            pg.wait_for_function("document.querySelector('.mine-openid') && document.querySelector('.mine-openid').innerText.length > 5", timeout=15000)
            page.wait_for_timeout(300) if False else None
            txt = pg.locator(".mine-page").inner_text()
            check("mock_o" in txt and "••••" in txt, "openid 应脱敏显示：" + txt[:200].replace("\n", "|"))
            pg.wait_for_function("document.querySelectorAll('.mine-stat__num')[0] && document.querySelectorAll('.mine-stat__num')[0].innerText.trim() !== ''", timeout=10000)
            nums = [e.inner_text().strip() for e in pg.locator(".mine-stat__num").all()]
            # 5.5 返工 I-01/I-06：不再用 >=1 蒙混——当前只有 device-001 的模拟器在线，在线数必须精确等于 1（且不是设备总数）
            check(int(nums[0]) == 3, "设备总数应精确=3（seed 3 台）：" + str(nums))
            check(int(nums[1]) == 1, "当前在线应精确=1（仅 device-001 在线，不得等于设备总数）：" + str(nums))
            shot(pg, "02_mine_logged_in.png")
            st["mine"] = pg
            return {"stats": nums}

        def s03_guard_public():
            c2 = browser.new_context(viewport={"width": 480, "height": 940}, device_scale_factor=2)
            c2.route("**/api/auth/login", lambda route: route.abort())
            pg = c2.new_page()
            pg.goto(BASE + "/#/pages/index/index")
            wait_mp(pg)
            pg.wait_for_selector(".banner--error", timeout=12000)
            txt = pg.locator(".index-page").inner_text()
            check("加载失败" in txt, "公开页未登录应落错误态：" + txt[:200].replace("\n", "|"))
            btn = pg.locator("button", has_text="重新登录")
            check(btn.count() == 1 and btn.is_visible(), "应出现「重新登录」按钮")
            shot(pg, "03_guard_public_unauth.png")
            st["ctx2"] = c2
            return {"text": txt[:80].replace("\n", "|")}

        def s04_guard_protected():
            c2 = st["ctx2"]
            pg = c2.new_page()
            pg.goto(BASE + "/#/pages/mine/index")
            wait_mp(pg)
            pg.wait_for_function("window.__mp.currentPage().route === 'pages/index/index'", timeout=12000)
            pg.wait_for_selector(".banner--warn", timeout=8000)
            txt = pg.locator(".index-page").inner_text()
            check("受保护页面需要登录" in txt, "应提示受保护页面需要登录：" + txt[:200].replace("\n", "|"))
            check("from=mine" in txt or pg.evaluate("window.__mp.stack().join(',') === 'pages/index/index'"), "守卫应 reLaunch 回首页（from=mine）")
            shot(pg, "04_guard_protected_unauth.png")
            return {"stack": pg.evaluate("window.__mp.stack()")}

        def s05_device_detail():
            p = st["mine"]
            p.goto(BASE + "/?from=mine=1#/pages/index/index")
            wait_mp(p)
            p.wait_for_selector(".device-card", timeout=15000)
            card = p.locator(".device-card", has_text="device-001")
            card.locator("button", has_text="查看详情").click()
            p.wait_for_selector(".device-head", timeout=12000)
            wait_mp(p)
            p.wait_for_function("document.querySelector('.device-ws') && document.querySelector('.device-ws').innerText.includes('实时已连接')", timeout=10000)
            badge = p.locator(".device-head .status-badge__text").inner_text()
            check(badge.strip() == "在线", "设备页徽标应为在线，实际：" + badge)
            txt = p.locator(".device-head").inner_text()
            check("88" in txt and "96" in txt, "信号/电量应显示：" + txt[:200].replace("\n", "|"))
            shot(p, "05_device_detail_ws.png")
            st["page"] = p
            return {"badge": badge.strip()}

        def s06_param_validation():
            p = st["page"]
            bi = p.locator("input[placeholder^='输入 0-100']")
            ri = p.locator("input[placeholder^='输入 10-3600']")
            bi.fill("150")
            p.locator("button", has_text="下发参数").click()
            p.wait_for_selector(".field-error", timeout=4000)
            err = p.locator(".field-error").first.inner_text()
            check("0–100" in err or "0-100" in err, "亮度越界应拦截：" + err)
            check("亮度需为" in err, "应提示亮度范围：" + err)
            before = p.locator(".cmd-log").count()
            shot(p, "06_param_validation.png")
            st["before_cmds"] = before
            return {"fieldError": err.strip()[:40]}

        def s07_param_acked():
            p = st["page"]
            p.locator("input[placeholder^='输入 0-100']").fill("72")
            p.locator("input[placeholder^='输入 10-3600']").fill("45")
            sw = p.locator(".mp-switch")
            check(sw.count() == 1, "应有 carousel switch")
            sw.click()  # 关闭轮播
            p.locator("button", has_text="下发参数").click()
            p.wait_for_function("document.querySelector('.device-page') && document.querySelector('.device-page').innerText.includes('设备已确认（acked）')", timeout=15000)
            body = p.locator(".device-page").inner_text()
            check('"brightness":72' in body, "指令 payload 应含 brightness 72")
            check('"refreshInterval":45' in body, "指令 payload 应含 refreshInterval 45")
            check('"carousel":false' in body, "指令 payload 应含 carousel false")
            p.wait_for_selector(".cmd-log", timeout=8000)
            logs = p.locator(".cmd-log").count()
            check(logs >= 1, "指令日志应有记录")
            shot(p, "07_param_acked.png")
            return {"logs": logs}

        def s08_editor_crop():
            p = st["page"]
            p.locator("button", has_text="素材编辑").click()
            p.wait_for_selector(".editor-page", timeout=12000)
            with p.expect_file_chooser(timeout=8000) as fc:
                p.locator("button", has_text="选择图片").click()
            fc.value.set_files(FIXTURE)
            p.wait_for_function("document.querySelector('.editor-page') && document.querySelector('.editor-page').innerText.includes('原图 1600×1200')", timeout=15000)
            p.wait_for_timeout(700)
            info = p.locator(".editor-page").inner_text()
            check("采用" in info, "应显示压缩档位说明")
            # 画布已绘制：中心像素不是纯背景色
            px = p.evaluate("""() => { const c = document.querySelector('#cropCanvas'); if (!c) return null; const g = c.getContext('2d'); const d = g.getImageData(320, 320, 1, 1).data; return [d[0], d[1], d[2]]; }""")
            check(px is not None and not (px[0] < 20 and px[1] < 25 and px[2] < 40), "画布应绘制出图片内容，实际中心像素=%s" % (px,))
            shot(p, "08_editor_crop.png")
            st["page"] = p
            return {"px": px}

        def s09_editor_export():
            p = st["page"]
            p.locator("button", has_text="4:3").click()
            p.wait_for_timeout(300)
            p.locator("button", has_text="导出（校验尺寸与体积）").click()
            p.wait_for_function("document.querySelector('.editor-page') && document.querySelector('.editor-page').innerText.includes('导出成功')", timeout=25000)
            txt = p.locator(".editor-page").inner_text()
            import re
            m = re.search(r"尺寸\s*(\d+)×(\d+)\s*·\s*体积\s*(\d+)B", txt)
            check(m is not None, "导出结果应含尺寸与体积：" + txt[:300].replace("\n", "|"))
            w, h, size = int(m.group(1)), int(m.group(2)), int(m.group(3))
            check(w == 1080 and h == 810, "4:3 导出应为 1080×810，实际 %s×%s" % (w, h))
            check(size <= 200 * 1024, "导出体积应 ≤200KB，实际 %sB" % size)
            ma = re.search(r"导出成功（第\s*(\d+)\s*次尝试，质量\s*([\d.]+)）", txt)
            check(ma is not None, "应显示尝试次数与质量")
            shot(p, "09_editor_exported.png")
            return {"w": w, "h": h, "sizeBytes": size, "attempts": int(ma.group(1)), "quality": ma.group(2)}

        def s10_editor_anim():
            p = st["page"]
            p.locator("button", has_text="位移 translate").click()
            p.locator("button", has_text="导出后预览").click()
            p.wait_for_function("document.querySelector('.preview-img') && document.querySelector('.preview-img').className.includes('preview-img--translate')", timeout=2500)
            p.wait_for_timeout(120)
            shot(p, "10_editor_anim_translate.png")
            p.wait_for_function("document.querySelector('.preview-img') && !document.querySelector('.preview-img').className.includes('preview-img--translate')", timeout=3000)
            txt = p.locator(".editor-page").inner_text()
            check("当前预览：导出后" in txt, "动画预览后应停留在导出后预览")
            return {"anim": "translate"}

        def s11_editor_save_deploy():
            p = st["page"]
            p.locator("button", has_text="保存并下发").click()
            p.wait_for_function("document.querySelector('.editor-page') && document.querySelector('.editor-page').innerText.includes('已保存：素材 #')", timeout=15000)
            p.wait_for_function("document.querySelector('.editor-page') && document.querySelector('.editor-page').innerText.includes('设备已确认，当前素材已更新')", timeout=25000)
            txt = p.locator(".editor-page").inner_text()
            check("已保存：素材 #" in txt and "设备已确认" in txt, "保存并下发后应显示 acked")
            p.wait_for_function("document.querySelectorAll('.asset-row').length >= 2", timeout=10000)
            rows = p.locator(".asset-row").count()
            shot(p, "11_editor_saved_deployed.png")
            return {"assetRows": rows}

        def s12_ota_before():
            p = st["page"]
            p.locator("#mp-back").click()
            p.wait_for_selector(".device-head", timeout=10000)
            p.locator("button", has_text="OTA 升级").click()
            p.wait_for_selector(".ota-page", timeout=12000)
            p.wait_for_function("document.querySelector('.ota-page') && document.querySelector('.ota-page').innerText.includes('发现新版本')", timeout=10000)
            txt = p.locator(".ota-page").inner_text()
            check("1.59.749" in txt, "应显示目标版本 1.59.749：" + txt[:200].replace("\n", "|"))
            btn = p.locator("button", has_text="立即升级")
            check(btn.count() == 1 and btn.is_enabled(), "立即升级按钮应可用")
            shot(p, "12_ota_before.png")
            st["page"] = p
            return {"target": "1.59.749"}

        def s13_ota_success():
            p = st["page"]
            p.locator("button", has_text="立即升级").click()
            p.wait_for_function("document.querySelector('.ota-page') && document.querySelector('.ota-page').innerText.includes('升级中')", timeout=5000)
            try:
                shot(p, "13_ota_running.png")
            except Exception:  # noqa: BLE001
                pass
            p.wait_for_function("document.querySelector('.ota-page') && document.querySelector('.ota-page').innerText.includes('升级完成：设备已切换到新固件')", timeout=90000)
            p.wait_for_function("document.querySelector('.ota-ver') && document.querySelector('.ota-ver').innerText.trim() === '1.59.749'", timeout=12000)
            txt = p.locator(".ota-page").inner_text()
            check("已是最新版本" in txt, "升级完成后版本检查应显示已是最新版本：" + txt[:300].replace("\n", "|"))
            check("success" in txt, "历史任务应出现 success 状态")
            okb = p.locator(".ota-page .banner--ok").last.inner_text()
            check("升级完成：设备已切换到新固件" in okb and "回滚" not in okb, "成功结果横幅不应出现回滚文案：" + okb)
            shot(p, "14_ota_success.png")
            return {"firmware": "1.59.749"}

        def s14_ota_rollback_branch():
            c3 = browser.new_context(viewport={"width": 480, "height": 940}, device_scale_factor=2)
            pg = c3.new_page()
            pg.on("pageerror", lambda e: console_errors.append("pageerror: " + str(e)))

            def handle(route, request):
                if request.method == "POST" and "/api/ota/tasks" in request.url:
                    route.fulfill(status=200, content_type="application/json", body=json.dumps({
                        "code": 0, "message": "OK", "traceId": "t", "timestamp": int(time.time() * 1000),
                        "data": {"taskId": "fake-rollback-1", "sn": "device-001", "deviceId": 1, "ver": "1.59.749", "fromVer": "1.58.748",
                                 "status": "rollback", "confirmedChunk": 4, "totalChunk": 4, "percent": 100,
                                 "errorMsg": "CHECKSUM_MISMATCH", "createdAt": "2026-12-25T06:00:00", "updatedAt": "2026-12-25T06:00:01"}}))
                elif request.method == "GET" and "/api/ota/versions/latest" in request.url:
                    route.fulfill(status=200, content_type="application/json", body=json.dumps({
                        "code": 0, "message": "OK", "traceId": "t", "timestamp": int(time.time() * 1000),
                        "data": {"sn": "device-001", "currentVer": "1.58.748", "update": True, "ver": "1.59.749",
                                 "sha256": "c" * 64, "chunkSize": 1024, "chunkTotal": 4, "packageSize": 4096,
                                 "releaseNote": "e2e-rollback-branch", "grayCount": 0}}))
                else:
                    route.continue_()

            pg.route("**/api/ota/tasks*", handle)
            pg.route("**/api/ota/versions/latest*", handle)
            pg.goto(BASE + "/#/pkg-media/ota/index?sn=device-001")
            wait_mp(pg)
            pg.wait_for_function("document.querySelector('.ota-page') && document.querySelector('.ota-page').innerText.includes('发现新版本')", timeout=12000)
            pg.locator("button", has_text="立即升级").click()
            pg.wait_for_function("document.querySelector('.ota-page') && document.querySelector('.ota-page').innerText.includes('CHECKSUM_MISMATCH')", timeout=8000)
            txt = pg.locator(".ota-page").inner_text()
            check("已回滚到旧版本" in txt, "回滚分支应展示回滚文案：" + txt[:300].replace("\n", "|"))
            btn = pg.locator("button", has_text="重试升级")
            check(btn.count() == 1 and btn.is_visible(), "回滚后应出现「重试升级」按钮")
            shot(pg, "15_ota_rollback_branch.png")
            c3.close()
            return {"rollback": "CHECKSUM_MISMATCH"}

        def s15_runtime_clean():
            p = st["page"]
            errs = runtime_errors(p)
            check(len(errs) == 0, "运行时错误应清空，实际：" + json.dumps(errs[:3], ensure_ascii=False))
            ce = [e for e in console_errors if "Failed to load resource" not in e and "net::ERR" not in e and "WebSocket" not in e]
            check(len(ce) == 0, "不应有 console/page error：" + json.dumps(ce[:3], ensure_ascii=False))
            return {"runtimeErrors": len(errs)}

        plan = [
            ("01 首页设备列表（公开页·已登录）", s01_index),
            ("02 我的页（受保护页·已登录，openid 脱敏+统计）", s02_mine),
            ("03 路由守卫：公开页·未登录失败→错误态+重新登录", s03_guard_public),
            ("04 路由守卫：受保护页·未登录失败→reLaunch 首页带守卫提示", s04_guard_protected),
            ("05 设备详情：WS 实时连接+在线徽标+指标", s05_device_detail),
            ("06 参数越界前端拦截（亮度 150）", s06_param_validation),
            ("07 参数下发成功链路（WS cmd_result acked + 指令日志）", s07_param_acked),
            ("08 素材编辑：选图+两档压缩+canvas 预览", s08_editor_crop),
            ("09 素材导出：4:3→1080×810 且 ≤200KB", s09_editor_export),
            ("10 动画预览：translate 200–2000ms", s10_editor_anim),
            ("11 保存并下发：multipart 上传+deploy+ACK", s11_editor_save_deploy),
            ("12 OTA 页：版本检查发现 1.59.749", s12_ota_before),
            ("13 OTA 成功链路：立即升级→升级完成→固件 1.59.749", s13_ota_success),
            ("14 OTA 回滚分支展示：CHECKSUM_MISMATCH+重试按钮", s14_ota_rollback_branch),
            ("15 运行时零错误/零 console error", s15_runtime_clean),
        ]
        ok_all = True
        for name, fn in plan:
            ok = run_step(name, fn)
            if not ok:
                ok_all = False
                try:
                    shot(st.get("page") or page, "fail_" + str(len(steps)).zfill(2) + ".png")
                except Exception:  # noqa: BLE001
                    pass
        result = {
            "ok": ok_all,
            "base": BASE,
            "finishedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
            "steps": steps,
            "consoleErrors": console_errors[:20],
        }
        with open(os.path.join(EVIDENCE, "e2e_result.json"), "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
        browser.close()
        print("ALL_OK" if ok_all else "HAS_FAILURE", sum(1 for s in steps if s["ok"]), "/", len(steps))
        sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()