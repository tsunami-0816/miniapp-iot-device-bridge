# -*- coding: utf-8 -*-
"""第 9 步 AI 预走：前置态矩阵（6 页 × 6 态）+ 核心链路 + C05/CORS/SQL 反射断言。
仅做验收测试，不改产品代码；所有结果写 09_验收/evidence/acceptance_ui.json。
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

BASE = "http://127.0.0.1:5188"
API = "http://127.0.0.1:8098"
HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "evidence"
SHOTS = OUT / "acceptance"
FIXTURE = HERE.parents[1] / "05_代码" / "frontend" / "tests" / "fixtures" / "sample-1600x1200.png"
OUT.mkdir(parents=True, exist_ok=True)
SHOTS.mkdir(parents=True, exist_ok=True)

CASES = []
CONSOLE = []
PAGE_ERRORS = []


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def record(cid, page_name, state, title, channel, layers, expected, actual, ok=True, status=None, evidence=""):
    st = status or ("pass" if ok else "fail")
    row = {
        "id": cid, "page": page_name, "state": state, "title": title,
        "channel": channel, "layers": layers, "expected": expected,
        "actual": actual, "ok": bool(ok), "status": st, "evidence": evidence,
    }
    CASES.append(row)
    print(st.upper(), cid, page_name, state, "-", title, "|", json.dumps(actual, ensure_ascii=False)[:220])


def run_case(cid, page_name, state, title, fn, channel="browser", layers="可见+加载+交互", expected=None, evidence=""):
    try:
        actual = fn()
        record(cid, page_name, state, title, channel, layers, expected or "", actual, True, evidence=evidence)
        return True
    except Exception as e:  # noqa: BLE001
        record(cid, page_name, state, title, channel, layers, expected or "", {"error": str(e)[:500]}, False, evidence=evidence)
        return False


def valid_image_check(page):
    return page.evaluate("""() => {
      const imgs = Array.from(document.querySelectorAll('img'));
      return imgs.map(i => ({src: i.getAttribute('src') || '', ok: i.complete && i.naturalWidth > 0,
        nw: i.naturalWidth, nh: i.naturalHeight, vis: !!(i.offsetWidth || i.offsetHeight || i.getClientRects().length)}));
    }""")


def shot(page, name):
    try:
        page.locator("#mp-shell").screenshot(path=str(SHOTS / name), timeout=5000)
    except Exception as e:  # noqa: BLE001
        CONSOLE.append("screenshot_fail:" + str(e))
    return "09_验收/evidence/acceptance/" + name


def wait_mp(page):
    page.wait_for_function("window.__mp && window.__mp.currentPage && window.__mp.currentPage()", timeout=15000)
    page.wait_for_timeout(250)


def fresh_goto(page, route):
    page.goto("about:blank")
    page.goto(BASE + "/" + route.lstrip("/"))
    wait_mp(page)


def new_ctx(browser, route_abort_login=False):
    ctx = browser.new_context(viewport={"width": 480, "height": 940}, device_scale_factor=2)
    if route_abort_login:
        ctx.route("**/api/auth/login", lambda route: route.abort())
    return ctx


def new_page(ctx):
    pg = ctx.new_page()
    pg.set_default_timeout(10000)
    pg.on("pageerror", lambda e: PAGE_ERRORS.append(str(e)))
    pg.on("console", lambda m: CONSOLE.append(m.text) if m.type == "error" else None)
    return pg


def sql(q):
    p = subprocess.run(
        ["docker", "exec", "-i", "iot-bridge-mysql", "mysql", "-uroot", "-piot_bridge_root",
         "--default-character-set=utf8mb4", "-N", "-B", "miniapp_iot", "-e", q],
        capture_output=True, text=True, timeout=20)
    if p.returncode != 0:
        raise RuntimeError("mysql failed: " + p.stderr[:300])
    return p.stdout.strip()


def back_entries(page):
    back_visible = False
    try:
        back_visible = page.locator("#mp-back").is_visible()
    except Exception:
        pass
    tab_visible = False
    try:
        tab_visible = page.locator("#mp-tabbar").is_visible()
    except Exception:
        pass
    btns = []
    for b in page.locator("button").all():
        try:
            if b.is_visible() and any(k in b.inner_text() for k in ("返回", "首页", "设备列表")):
                btns.append(b.inner_text().strip())
        except Exception:
            pass
    return {"mp_back_visible": back_visible, "tabbar_visible": tab_visible, "home_buttons": btns}


def main():
    if not FIXTURE.exists():
        raise RuntimeError("missing fixture: " + str(FIXTURE))
    from playwright.sync_api import sync_playwright

    # 前置条件：安全闸 + 数据重置
    gate = json.loads((HERE.parents[1] / "_闸门登记.json").read_text(encoding="utf-8"))
    security_pass = gate.get("8.5", {}).get("result") == "pass"
    reset_log = (OUT / "reset_before_acceptance.log").read_text(encoding="utf-8", errors="ignore") if (OUT / "reset_before_acceptance.log").exists() else ""
    reset_ok = "RESET_OK" in reset_log
    record("PRE-01", "全局", "前置条件", "第 8.5 安全闸 pass 且测试数据已重置", "node",
           "文件读取", "8.5=pass；reset log 含 RESET_OK",
           {"gate_8.5": gate.get("8.5", {}).get("result"), "reset_ok": reset_ok},
           security_pass and reset_ok, evidence="09_验收/evidence/reset_before_acceptance.log")
    base_devices = sql("SELECT COUNT(*) FROM device;")
    base_versions = sql("SELECT COUNT(*) FROM ota_version;")
    base_assets = sql("SELECT COUNT(*) FROM asset;")
    base_cmd = sql("SELECT COUNT(*) FROM cmd_log;")
    base_tasks = sql("SELECT COUNT(*) FROM ota_task;")
    record("PRE-02", "全局", "前置条件", "验收起跑基线为干净种子数据", "node",
           "SQL", "device=3 ota_version=3 asset=2 cmd_log=0 ota_task=0",
           {"device": base_devices, "ota_version": base_versions, "asset": base_assets, "cmd_log": base_cmd, "ota_task": base_tasks},
           base_devices == "3" and base_versions == "3" and base_assets == "2" and base_cmd == "0" and base_tasks == "0")

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)

        # ============ 前置态矩阵：6 页面 × 6 态 ============
        ctx = new_ctx(browser)
        p = new_page(ctx)

        # ---------- index ----------
        def u_index_normal():
            fresh_goto(p, "#/pages/index/index")
            p.wait_for_selector(".device-card", timeout=15000)
            p.wait_for_timeout(400)
            cards = p.locator(".device-card").count()
            txt = p.locator("#mp-body").inner_text()
            check(cards == 3, "cards != 3: %s" % cards)
            check("device-001" in txt and "在线" in txt, "首页缺 device-001 在线")
            ev = shot(p, "index_normal.png")
            return {"cards": cards, "route": p.evaluate("window.__mp.currentPage().route"), "_evidence": ev}
        run_case("U-01", "index", "正常入口", "首页正常加载 3 台设备", u_index_normal)

        def u_index_logged():
            token = p.evaluate("localStorage.getItem('iot_token')")
            txt = p.locator("#mp-body").inner_text()
            check(token and len(token) > 10, "token 未写入")
            check("账号 mock_o" in txt and "••••" in txt, "账号未脱敏展示")
            return {"token_present": True, "masked_account_visible": True}
        run_case("U-02", "index", "已登录", "首页已登录显示脱敏账号与设备", u_index_logged)

        def u_index_unauth():
            c = new_ctx(browser, True); pg = new_page(c)
            fresh_goto(pg, "#/pages/index/index")
            pg.wait_for_selector(".banner--error", timeout=12000)
            txt = pg.locator("#mp-body").inner_text()
            ok = "加载失败" in txt and pg.locator("button", has_text="重新登录").count() == 1
            ev = shot(pg, "index_unauth.png")
            c.close()
            check(ok, "未登录错误态/重登按钮缺失: " + txt[:120])
            return {"error_visible": True, "reLogin_btn": True, "_evidence": ev}
        run_case("U-03", "index", "未登录", "公开页登录失败落错误态+重新登录", u_index_unauth)

        def u_index_expired():
            c = new_ctx(browser); pg = new_page(c)
            pg.goto(BASE + "/#/pages/index/index"); wait_mp(pg)
            pg.evaluate("localStorage.setItem('iot_token', JSON.stringify('bad.token.expired'))")
            fresh_goto(pg, "#/pages/index/index")
            pg.wait_for_selector(".banner--error", timeout=12000)
            txt = pg.locator("#mp-body").inner_text()
            cleared = pg.evaluate("localStorage.getItem('iot_token') === null")
            ev = shot(pg, "index_token_expired.png")
            c.close()
            check("加载失败" in txt and ("token" in txt or "登录" in txt), "无过期提示: " + txt[:120])
            check(cleared, "token 未清除")
            return {"prompt": txt[:80].replace("\n", " | "), "token_cleared": cleared, "_evidence": ev}
        run_case("U-04", "index", "token 过期", "过期 token 触发可见失败提示并清除 token", u_index_expired)

        def u_index_direct():
            c = new_ctx(browser); pg = new_page(c)
            fresh_goto(pg, "#/pages/index/index")
            pg.wait_for_selector(".device-card", timeout=12000)
            b = back_entries(pg)
            c.close()
            check(b["tabbar_visible"], "首页直链无底部 tab 入口: %s" % b)
            return b
        run_case("U-05", "index", "直链(栈=1)", "首页直链有底部 tab 返回/切换入口", u_index_direct)

        def u_index_missing():
            c = new_ctx(browser); pg = new_page(c)
            fresh_goto(pg, "#/pages/index/index")
            pg.wait_for_selector(".device-card", timeout=12000)
            n = pg.locator(".device-card").count()
            c.close()
            check(n == 3, "无参数首页异常")
            return {"required_params": "无", "cards": n}
        run_case("U-06", "index", "缺参数直链", "首页无必填参数，无参数打开正常", u_index_missing)

        # ---------- device ----------
        def u_dev_normal():
            fresh_goto(p, "#/pages/index/index")
            p.wait_for_selector(".device-card", timeout=12000)
            p.locator(".device-card", has_text="device-001").locator("button", has_text="查看详情").click()
            p.wait_for_selector(".device-head", timeout=12000); wait_mp(p)
            p.wait_for_function("document.querySelector('.device-ws') && document.querySelector('.device-ws').innerText.includes('实时已连接')", timeout=10000)
            check(p.evaluate("window.__mp.currentPage().route") == "pages/device/index", "未进入 device")
            ev = shot(p, "device_normal.png")
            return {"route": "pages/device/index", "stack": p.evaluate("window.__mp.stack()"), "_evidence": ev}
        run_case("U-07", "device", "正常入口", "首页卡片点查看详情进入设备页", u_dev_normal)

        def u_dev_logged():
            txt = p.locator(".device-head").inner_text()
            token = p.evaluate("localStorage.getItem('iot_token')")
            check(token and "device-001" in txt and "在线" in txt and "实时已连接" in txt, "设备页已登录内容缺失")
            return {"badge": "在线", "ws": "实时已连接"}
        run_case("U-08", "device", "已登录", "已登录设备页有在线徽标与 WS 连接", u_dev_logged)

        def u_dev_unauth():
            c = new_ctx(browser, True); pg = new_page(c)
            fresh_goto(pg, "#/pages/device/index?sn=device-001")
            pg.wait_for_function("window.__mp.currentPage().route === 'pages/index/index'", timeout=12000)
            txt = pg.locator("#mp-body").inner_text()
            ok = "受保护页面需要登录" in txt
            ev = shot(pg, "device_unauth_guard.png")
            c.close()
            check(ok, "未登录未回首页守卫提示: " + txt[:120])
            return {"route": "pages/index/index", "guard_notice": True, "_evidence": ev}
        run_case("U-09", "device", "未登录", "受保护设备页未登录被守卫拦回首页", u_dev_unauth)

        def u_dev_expired():
            c = new_ctx(browser); pg = new_page(c)
            pg.goto(BASE + "/#/pages/index/index"); wait_mp(pg)
            pg.evaluate("localStorage.setItem('iot_token', JSON.stringify('bad.token.expired'))")
            fresh_goto(pg, "#/pages/device/index?sn=device-001")
            pg.wait_for_function("window.__mp.currentPage() && window.__mp.currentPage().data && window.__mp.currentPage().data.error", timeout=12000)
            err = pg.evaluate("window.__mp.currentPage().data.error")
            cleared = pg.evaluate("localStorage.getItem('iot_token') === null")
            ev = shot(pg, "device_token_expired.png")
            c.close()
            check(err and ("token" in err or "登录" in err), "设备页过期提示缺失: %s" % err)
            check(cleared, "token 未清除")
            return {"error": err, "token_cleared": cleared, "_evidence": ev}
        run_case("U-10", "device", "token 过期", "过期 token 设备页给出错误提示并清 token", u_dev_expired)

        def u_dev_direct():
            c = new_ctx(browser); pg = new_page(c)
            fresh_goto(pg, "#/pages/device/index?sn=device-001")
            pg.wait_for_selector(".device-head", timeout=12000)
            b = back_entries(pg)
            ev = shot(pg, "device_direct_stack1.png")
            c.close()
            check(b["mp_back_visible"] or b["tabbar_visible"] or bool(b["home_buttons"]), "直链设备页无可见返回入口: %s" % b)
            return dict(b, _evidence=ev)
        run_case("U-11", "device", "直链(栈=1)", "设备页直链有可见返回入口", u_dev_direct, evidence="09_验收/evidence/acceptance/device_direct_stack1.png")

        def u_dev_missing():
            c = new_ctx(browser); pg = new_page(c)
            fresh_goto(pg, "#/pages/device/index")
            pg.wait_for_timeout(500)
            txt = pg.locator("#mp-body").inner_text()
            has_retry = pg.locator("button", has_text="重试").count() >= 1
            ev = shot(pg, "device_missing_sn.png")
            c.close()
            check("缺少设备 SN 参数" in txt and has_retry, "缺 sn 无兜底: " + txt[:120])
            return {"text": txt[:80].replace("\n", " | "), "retry_btn": has_retry, "_evidence": ev}
        run_case("U-12", "device", "缺参数直链", "设备页缺 sn 显示错误与重试不空白", u_dev_missing)

        # ---------- provision ----------
        def u_prov_normal():
            fresh_goto(p, "#/pages/index/index")
            p.wait_for_selector(".device-card", timeout=12000)
            p.locator("button", has_text="配网").first.click()
            p.wait_for_selector(".provision-page", timeout=12000); wait_mp(p)
            txt = p.locator(".provision-page").inner_text()
            check("设备与 WiFi" in txt and "签发凭证" in txt and "开始配网" in txt, "配网页表单缺失")
            ev = shot(p, "provision_normal.png")
            return {"route": p.evaluate("window.__mp.currentPage().route"), "form_visible": True, "_evidence": ev}
        run_case("U-13", "provision", "正常入口", "首页点配网进入配网表单", u_prov_normal)

        def u_prov_logged():
            token = p.evaluate("localStorage.getItem('iot_token')")
            check(token and len(token) > 10, "token 缺失")
            return {"token_present": True, "form_visible": p.locator(".provision-page").count() == 1}
        run_case("U-14", "provision", "已登录", "已登录打开配网页表单可用", u_prov_logged)

        def u_prov_unauth():
            c = new_ctx(browser, True); pg = new_page(c)
            fresh_goto(pg, "#/pages/provision/index")
            pg.wait_for_function("window.__mp.currentPage().route === 'pages/index/index'", timeout=12000)
            txt = pg.locator("#mp-body").inner_text()
            c.close()
            check("受保护页面需要登录" in txt, "未登录守卫提示缺失: " + txt[:100])
            return {"route": "pages/index/index", "guard_notice": True}
        run_case("U-15", "provision", "未登录", "未登录打开配网页被守卫拦回首页", u_prov_unauth)

        def u_prov_expired():
            c = new_ctx(browser); pg = new_page(c)
            pg.goto(BASE + "/#/pages/index/index"); wait_mp(pg)
            pg.evaluate("localStorage.setItem('iot_token', JSON.stringify('bad.token.expired'))")
            fresh_goto(pg, "#/pages/provision/index")
            pg.wait_for_selector(".provision-page", timeout=12000)
            txt = pg.locator(".provision-page").inner_text()
            ev = shot(pg, "provision_token_expired.png")
            c.close()
            # 配网接口 auth:false，按设备签名鉴权，不依赖用户 token；页面仍可用不空白
            check("设备与 WiFi" in txt and "签发凭证" in txt, "token 过期配网页不可用")
            return {"note": "配网接口按设备签名鉴权(auth:false)，不依赖用户 token；页面正常可用", "_evidence": ev}
        run_case("U-16", "provision", "token 过期", "配网页不依赖用户 token，过期仍可展示表单", u_prov_expired)

        def u_prov_direct():
            c = new_ctx(browser); pg = new_page(c)
            fresh_goto(pg, "#/pages/provision/index")
            pg.wait_for_selector(".provision-page", timeout=12000)
            b = back_entries(pg)
            ev = shot(pg, "provision_direct_stack1.png")
            c.close()
            check(b["mp_back_visible"] or b["tabbar_visible"] or bool(b["home_buttons"]), "配网直链无可见返回入口: %s" % b)
            return dict(b, _evidence=ev)
        run_case("U-17", "provision", "直链(栈=1)", "配网页直链有可见返回入口", u_prov_direct, evidence="09_验收/evidence/acceptance/provision_direct_stack1.png")

        def u_prov_missing():
            c = new_ctx(browser); pg = new_page(c)
            fresh_goto(pg, "#/pages/provision/index")
            pg.wait_for_selector(".provision-page", timeout=12000)
            txt = pg.locator(".provision-page").inner_text()
            placeholder = pg.locator("input").first.get_attribute("placeholder")
            ev = shot(pg, "provision_missing_sn.png")
            c.close()
            check("设备与 WiFi" in txt and placeholder == "device-001", "缺 sn 页面空白/无提示: %s %s" % (txt[:80], placeholder))
            return {"placeholder": placeholder, "form_visible": True, "_evidence": ev}
        run_case("U-18", "provision", "缺参数直链", "配网页无 sn 显示占位提示不空白", u_prov_missing)

        # ---------- editor ----------
        def u_editor_normal():
            fresh_goto(p, "#/pages/device/index?sn=device-001")
            p.wait_for_selector(".device-head", timeout=12000)
            p.locator("button", has_text="素材编辑").click()
            p.wait_for_selector(".editor-page", timeout=12000); wait_mp(p)
            txt = p.locator(".editor-page").inner_text()
            check("选择图片" in txt and "最近素材" in txt, "编辑页元素缺失")
            ev = shot(p, "editor_normal.png")
            return {"route": p.evaluate("window.__mp.currentPage().route"), "choose_visible": True, "_evidence": ev}
        run_case("U-19", "editor", "正常入口", "设备页点素材编辑进入编辑页", u_editor_normal)

        def u_editor_logged():
            token = p.evaluate("localStorage.getItem('iot_token')")
            n = p.locator(".asset-row").count()
            check(token and n == 2, "已登录编辑页素材数不对: %s" % n)
            return {"assets": n, "token_present": True}
        run_case("U-20", "editor", "已登录", "已登录编辑页显示素材库 2 条种子", u_editor_logged)

        def u_editor_unauth():
            c = new_ctx(browser, True); pg = new_page(c)
            fresh_goto(pg, "#/pkg-media/editor/index?sn=device-001")
            pg.wait_for_function("window.__mp.currentPage().route === 'pages/index/index'", timeout=12000)
            txt = pg.locator("#mp-body").inner_text()
            c.close()
            check("受保护页面需要登录" in txt, "未登录守卫缺失: " + txt[:100])
            return {"route": "pages/index/index", "guard_notice": True}
        run_case("U-21", "editor", "未登录", "未登录打开编辑页被守卫拦回首页", u_editor_unauth)

        def u_editor_expired():
            c = new_ctx(browser); pg = new_page(c)
            pg.goto(BASE + "/#/pages/index/index"); wait_mp(pg)
            pg.evaluate("localStorage.setItem('iot_token', JSON.stringify('bad.token.expired'))")
            fresh_goto(pg, "#/pkg-media/editor/index?sn=device-001")
            pg.wait_for_timeout(1500)
            cleared = pg.evaluate("localStorage.getItem('iot_token') === null")
            err = pg.evaluate("window.__mp.currentPage() && window.__mp.currentPage().data ? (window.__mp.currentPage().data.assetsError || window.__mp.currentPage().data.error || '') : ''")
            ev = shot(pg, "editor_token_expired.png")
            c.close()
            check(cleared and err, "编辑页过期无提示或 token 未清: cleared=%s err=%s" % (cleared, err))
            return {"error": err, "token_cleared": cleared, "_evidence": ev}
        run_case("U-22", "editor", "token 过期", "过期 token 编辑页显示错误并清 token", u_editor_expired)

        def u_editor_direct():
            c = new_ctx(browser); pg = new_page(c)
            fresh_goto(pg, "#/pkg-media/editor/index?sn=device-001")
            pg.wait_for_selector(".editor-page", timeout=12000)
            b = back_entries(pg)
            ev = shot(pg, "editor_direct_stack1.png")
            c.close()
            check(b["mp_back_visible"] or b["tabbar_visible"] or bool(b["home_buttons"]), "编辑页直链无可见返回入口: %s" % b)
            return dict(b, _evidence=ev)
        run_case("U-23", "editor", "直链(栈=1)", "编辑页直链有可见返回入口", u_editor_direct, evidence="09_验收/evidence/acceptance/editor_direct_stack1.png")

        def u_editor_missing():
            c = new_ctx(browser); pg = new_page(c)
            fresh_goto(pg, "#/pkg-media/editor/index")
            pg.wait_for_selector(".editor-page", timeout=12000)
            txt = pg.locator(".editor-page").inner_text()
            sn = pg.locator(".editor-page .mono").first.inner_text()
            ev = shot(pg, "editor_missing_sn.png")
            c.close()
            check("选择图片" in txt and "device-001" in sn, "缺 sn 编辑页空白或无兜底: %s %s" % (txt[:80], sn))
            return {"fallback_sn": sn, "_evidence": ev}
        run_case("U-24", "editor", "缺参数直链", "编辑页缺 sn 兜底 device-001 不空白", u_editor_missing)

        # ---------- ota ----------
        def u_ota_normal():
            fresh_goto(p, "#/pages/device/index?sn=device-001")
            p.wait_for_selector(".device-head", timeout=12000)
            p.locator("button", has_text="OTA 升级").click()
            p.wait_for_selector(".ota-page", timeout=12000); wait_mp(p)
            p.wait_for_function("document.querySelector('.ota-page') && document.querySelector('.ota-page').innerText.includes('发现新版本')", timeout=10000)
            txt = p.locator(".ota-page").inner_text()
            check("1.59.749" in txt and "立即升级" in txt, "OTA 页缺版本/升级按钮: " + txt[:120])
            ev = shot(p, "ota_normal.png")
            return {"target": "1.59.749", "route": p.evaluate("window.__mp.currentPage().route"), "_evidence": ev}
        run_case("U-25", "ota", "正常入口", "设备页点 OTA 升级进入升级页并发现新版本", u_ota_normal)

        def u_ota_logged():
            token = p.evaluate("localStorage.getItem('iot_token')")
            t = p.locator(".ota-ver").inner_text().strip()
            check(token and t == "1.58.748", "OTA 页当前版本/登录异常: %s" % t)
            return {"current": t, "token_present": True}
        run_case("U-26", "ota", "已登录", "已登录 OTA 页显示当前固件 1.58.748", u_ota_logged)

        def u_ota_unauth():
            c = new_ctx(browser, True); pg = new_page(c)
            fresh_goto(pg, "#/pkg-media/ota/index?sn=device-001")
            pg.wait_for_function("window.__mp.currentPage().route === 'pages/index/index'", timeout=12000)
            txt = pg.locator("#mp-body").inner_text()
            c.close()
            check("受保护页面需要登录" in txt, "未登录守卫缺失: " + txt[:100])
            return {"route": "pages/index/index", "guard_notice": True}
        run_case("U-27", "ota", "未登录", "未登录打开 OTA 页被守卫拦回首页", u_ota_unauth)

        def u_ota_expired():
            c = new_ctx(browser); pg = new_page(c)
            pg.goto(BASE + "/#/pages/index/index"); wait_mp(pg)
            pg.evaluate("localStorage.setItem('iot_token', JSON.stringify('bad.token.expired'))")
            fresh_goto(pg, "#/pkg-media/ota/index?sn=device-001")
            pg.wait_for_timeout(1500)
            cleared = pg.evaluate("localStorage.getItem('iot_token') === null")
            err = pg.evaluate("window.__mp.currentPage() && window.__mp.currentPage().data ? (window.__mp.currentPage().data.error || '') : ''")
            ev = shot(pg, "ota_token_expired.png")
            c.close()
            check(cleared and err, "OTA 页过期无提示或 token 未清: cleared=%s err=%s" % (cleared, err))
            return {"error": err, "token_cleared": cleared, "_evidence": ev}
        run_case("U-28", "ota", "token 过期", "过期 token OTA 页显示错误并清 token", u_ota_expired)

        def u_ota_direct():
            c = new_ctx(browser); pg = new_page(c)
            fresh_goto(pg, "#/pkg-media/ota/index?sn=device-001")
            pg.wait_for_selector(".ota-page", timeout=12000)
            b = back_entries(pg)
            ev = shot(pg, "ota_direct_stack1.png")
            c.close()
            check(b["mp_back_visible"] or b["tabbar_visible"] or bool(b["home_buttons"]), "OTA 直链无可见返回入口: %s" % b)
            return dict(b, _evidence=ev)
        run_case("U-29", "ota", "直链(栈=1)", "OTA 页直链有可见返回入口", u_ota_direct, evidence="09_验收/evidence/acceptance/ota_direct_stack1.png")

        def u_ota_missing():
            c = new_ctx(browser); pg = new_page(c)
            fresh_goto(pg, "#/pkg-media/ota/index")
            pg.wait_for_timeout(1500)
            txt = pg.locator(".ota-page").inner_text() if pg.locator(".ota-page").count() else pg.locator("#mp-body").inner_text()
            ev = shot(pg, "ota_missing_sn.png")
            c.close()
            check("device-001" in txt and "发现新版本" in txt, "缺 sn OTA 空白: " + txt[:120])
            return {"fallback": "device-001", "text": txt[:90].replace("\n", " | "), "_evidence": ev}
        run_case("U-30", "ota", "缺参数直链", "OTA 页缺 sn 兜底 device-001 不空白", u_ota_missing)

        # ---------- mine ----------
        def u_mine_normal():
            fresh_goto(p, "#/pages/index/index")
            p.wait_for_selector(".device-card", timeout=12000)
            p.locator("#mp-tabbar button", has_text="我的").click()
            p.wait_for_selector(".mine-openid", timeout=12000); wait_mp(p)
            p.wait_for_function("document.querySelector('.mine-openid') && document.querySelector('.mine-openid').innerText.length > 5", timeout=10000)
            ev = shot(p, "mine_normal.png")
            return {"route": p.evaluate("window.__mp.currentPage().route"), "openid": p.locator(".mine-openid").inner_text().strip(), "_evidence": ev}
        run_case("U-31", "mine", "正常入口", "首页底部 tab 点我的进入我的页", u_mine_normal)

        def u_mine_logged():
            p.wait_for_function("document.querySelectorAll('.mine-stat__num')[0] && document.querySelectorAll('.mine-stat__num')[0].innerText.trim() !== ''", timeout=10000)
            nums = [e.inner_text().strip() for e in p.locator(".mine-stat__num").all()]
            txt = p.locator(".mine-page").inner_text()
            check("mock_o" in txt and "••••" in txt, "openid 未脱敏")
            check(nums == ["3", "1", "2"], "stats != [3,1,2]: %s" % nums)
            return {"stats": nums, "masked": True}
        run_case("U-32", "mine", "已登录", "已登录我的页脱敏账号与统计 3/1/2", u_mine_logged)

        def u_mine_unauth():
            c = new_ctx(browser, True); pg = new_page(c)
            fresh_goto(pg, "#/pages/mine/index")
            pg.wait_for_function("window.__mp.currentPage().route === 'pages/index/index'", timeout=12000)
            txt = pg.locator("#mp-body").inner_text()
            c.close()
            check("受保护页面需要登录" in txt, "未登录守卫缺失: " + txt[:100])
            return {"route": "pages/index/index", "guard_notice": True}
        run_case("U-33", "mine", "未登录", "未登录打开我的页被守卫拦回首页", u_mine_unauth)

        def u_mine_expired():
            c = new_ctx(browser); pg = new_page(c)
            pg.goto(BASE + "/#/pages/index/index"); wait_mp(pg)
            pg.evaluate("localStorage.setItem('iot_token', JSON.stringify('bad.token.expired'))")
            fresh_goto(pg, "#/pages/mine/index")
            pg.wait_for_selector("text=无法加载账号信息", timeout=12000)
            cleared = pg.evaluate("localStorage.getItem('iot_token') === null")
            ev = shot(pg, "mine_token_expired.png")
            c.close()
            check(cleared, "token 未清除")
            return {"error": "无法加载账号信息：token 无效或已过期", "token_cleared": cleared, "_evidence": ev}
        run_case("U-34", "mine", "token 过期", "过期 token 我的页可见错误并清 token", u_mine_expired)

        def u_mine_direct():
            c = new_ctx(browser); pg = new_page(c)
            fresh_goto(pg, "#/pages/mine/index")
            pg.wait_for_selector(".mine-openid", timeout=12000)
            b = back_entries(pg)
            c.close()
            check(b["tabbar_visible"], "我的页直链无 tabbar 返回入口: %s" % b)
            return b
        run_case("U-35", "mine", "直链(栈=1)", "我的页直链有底部 tab 切换入口", u_mine_direct)

        def u_mine_missing():
            c = new_ctx(browser); pg = new_page(c)
            fresh_goto(pg, "#/pages/mine/index")
            pg.wait_for_selector(".mine-openid", timeout=12000)
            ok = pg.locator(".mine-page").count() == 1
            c.close()
            check(ok, "无参数我的页异常")
            return {"required_params": "无", "page_visible": True}
        run_case("U-36", "mine", "缺参数直链", "我的页无必填参数，无参数打开正常", u_mine_missing)

        ctx.close()
        # 标记一个不适用项（Q-043）单独记录，不混入 PASS 数
        record("NA-01", "全局", "未登录填表→登录→回跳草稿", "Q-043 草稿回跳场景", "browser", "N/A",
               "填写草稿后登录回跳草稿仍在", {"note": "不适用：小程序无独立登录表单，wx.login 静默登录；开填前 requireLogin 已拦截，不存在未登录填表草稿"},
               True, status="na")

        # ============ 核心业务链路预走 ============
        c = new_ctx(browser); pg = new_page(c)
        fresh_goto(pg, "#/pages/index/index")
        pg.wait_for_selector(".device-card", timeout=15000)
        pg.wait_for_timeout(400)

        def f_first_click():
            pg.locator(".device-card").first.locator("button", has_text="查看详情").click()
            pg.wait_for_selector(".device-head", timeout=12000)
            check(pg.evaluate("window.__mp.currentPage().route") == "pages/device/index", "第一个可交互项点击无状态变化")
            return {"route": "pages/device/index", "stack_len": len(pg.evaluate("window.__mp.stack()"))}
        run_case("F-01", "index/device", "Q-042", "首屏第一个可交互项点击后路由真实变化", f_first_click)

        def f_ws():
            fresh_goto(pg, "#/pages/index/index")
            pg.wait_for_selector(".device-card", timeout=15000)
            pg.locator(".device-card", has_text="device-001").locator("button", has_text="查看详情").click()
            pg.wait_for_selector(".device-head", timeout=12000); wait_mp(pg)
            pg.wait_for_function("document.querySelector('.device-ws') && document.querySelector('.device-ws').innerText.includes('实时已连接')", timeout=10000)
            head = pg.locator(".device-head").inner_text()
            check("在线" in head and "88" in head and "96" in head, "设备详情指标缺失")
            return {"ws": "实时已连接", "head": head[:120].replace("\n", " | ")}
        run_case("F-02", "device", "核心链路", "设备详情实时推送连接+状态指标可见", f_ws)

        def f_param_invalid():
            before = pg.locator(".cmd-log").count()
            pg.locator("input[placeholder^='输入 0-100']").fill("150")
            pg.locator("button", has_text="下发参数").click()
            pg.wait_for_selector(".field-error", timeout=4000)
            err = pg.locator(".field-error").first.inner_text()
            after = pg.locator(".cmd-log").count()
            check("亮度需为" in err and before == after, "越界拦截无效: %s %s->%s" % (err, before, after))
            ev = shot(pg, "core_param_invalid.png")
            return {"fieldError": err, "cmd_rows_unchanged": True, "_evidence": ev}
        run_case("F-03", "device", "异常输入", "参数越界前端拦截不下发", f_param_invalid)

        def f_param_ack():
            pg.locator("input[placeholder^='输入 0-100']").fill("72")
            pg.locator("input[placeholder^='输入 10-3600']").fill("45")
            sw = pg.locator(".mp-switch")
            check(sw.count() == 1, "缺少轮播开关")
            sw.click()
            pg.locator("button", has_text="下发参数").click()
            pg.wait_for_function("document.querySelector('.device-page') && document.querySelector('.device-page').innerText.includes('设备已确认（acked）')", timeout=15000)
            body = pg.locator(".device-page").inner_text()
            check('"brightness":72' in body and '"refreshInterval":45' in body and '"carousel":false' in body, "payload 不符")
            logs = pg.locator(".cmd-log").count()
            check(logs >= 1, "指令日志无记录")
            ev = shot(pg, "core_param_acked.png")
            return {"acked": True, "logs": logs, "_evidence": ev}
        run_case("F-04", "device", "核心链路", "参数下发→设备 ACK→WS/日志三层可见", f_param_ack)

        def f_editor_upload():
            pg.locator("button", has_text="素材编辑").click()
            pg.wait_for_selector(".editor-page", timeout=12000)
            with pg.expect_file_chooser(timeout=8000) as fc:
                pg.locator("button", has_text="选择图片").click()
            fc.value.set_files(str(FIXTURE))
            pg.wait_for_function("document.querySelector('.editor-page') && document.querySelector('.editor-page').innerText.includes('原图 1600×1200')", timeout=15000)
            pg.wait_for_timeout(600)
            txt = pg.locator(".editor-page").inner_text()
            check("采用" in txt and pg.locator("#cropCanvas").count() == 1, "选图后无压缩信息/画布")
            return {"origin": "1600×1200", "compressed": "采用" in txt, "canvas": True}
        run_case("F-05", "editor", "核心链路", "上传图片自动两档压缩并绘制裁剪画布", f_editor_upload)

        def f_export_169():
            pg.locator("button", has_text="16:9").click(); pg.wait_for_timeout(250)
            pg.locator("button", has_text="导出（校验尺寸与体积）").click()
            pg.wait_for_function("document.querySelector('.editor-page').innerText.includes('导出成功')", timeout=30000)
            txt = pg.locator(".editor-page").inner_text()
            m = re.search(r"尺寸\s*(\d+)×(\d+)\s*·\s*体积\s*(\d+)B", txt)
            check(m is not None, "无导出尺寸体积")
            w, h, sz = int(m.group(1)), int(m.group(2)), int(m.group(3))
            check(w <= 1080 and h <= 1080 and sz <= 200 * 1024, "16:9 超限: %s×%s %sB" % (w, h, sz))
            ev = shot(pg, "core_export_169.png")
            return {"width": w, "height": h, "sizeBytes": sz, "limit": "1080px/204800B", "_evidence": ev}
        run_case("F-06", "editor", "C05", "16:9 导出边长≤1080 且体积≤200KB", f_export_169)

        def f_fade():
            pg.locator("button", has_text="淡入 fade").click()
            pg.locator("button", has_text="导出后预览").click()
            pg.wait_for_function("document.querySelector('.preview-img') && document.querySelector('.preview-img').className.includes('preview-img--fade')", timeout=3000)
            pg.wait_for_timeout(120)
            imgs = [x for x in valid_image_check(pg) if "preview-img" in (x["src"] or "") or x["nw"] > 0]
            img = pg.locator(".preview-img")
            nw = img.evaluate("el => el.naturalWidth") if img.count() else 0
            ev = shot(pg, "core_preview_fade.png")
            pg.wait_for_function("document.querySelector('.preview-img') && !document.querySelector('.preview-img').className.includes('preview-img--fade')", timeout=3000)
            check(nw > 0, "fade 预览图 naturalWidth=0")
            return {"class": "preview-img--fade", "naturalWidth": nw, "_evidence": ev}
        run_case("F-07", "editor", "C05", "淡入 fade 动画预览可见且图片 naturalWidth>0", f_fade)

        def f_export_43():
            pg.locator("button", has_text="4:3").click(); pg.wait_for_timeout(250)
            pg.locator("button", has_text="导出（校验尺寸与体积）").click()
            pg.wait_for_function("document.querySelector('.editor-page').innerText.includes('导出成功')", timeout=30000)
            txt = pg.locator(".editor-page").inner_text()
            m = re.search(r"尺寸\s*(\d+)×(\d+)\s*·\s*体积\s*(\d+)B", txt)
            check(m is not None, "无导出尺寸体积")
            w, h, sz = int(m.group(1)), int(m.group(2)), int(m.group(3))
            check(w == 1080 and h == 810 and sz <= 200 * 1024, "4:3 不符: %s×%s %sB" % (w, h, sz))
            ev = shot(pg, "core_export_43.png")
            return {"width": w, "height": h, "sizeBytes": sz, "_evidence": ev}
        run_case("F-08", "editor", "C05", "4:3 导出 1080×810 且体积≤200KB", f_export_43)

        def f_translate():
            pg.locator("button", has_text="位移 translate").click()
            pg.locator("button", has_text="导出后预览").click()
            pg.wait_for_function("document.querySelector('.preview-img') && document.querySelector('.preview-img').className.includes('preview-img--translate')", timeout=3000)
            pg.wait_for_timeout(120)
            nw = pg.locator(".preview-img").evaluate("el => el.naturalWidth")
            ev = shot(pg, "core_preview_translate.png")
            pg.wait_for_function("document.querySelector('.preview-img') && !document.querySelector('.preview-img').className.includes('preview-img--translate')", timeout=3000)
            check(nw > 0, "translate 预览图 naturalWidth=0")
            return {"class": "preview-img--translate", "naturalWidth": nw, "_evidence": ev}
        run_case("F-09", "editor", "C05", "位移 translate 动画预览可见且图片 naturalWidth>0", f_translate)

        def f_img_scan():
            imgs = valid_image_check(pg)
            bad = [i for i in imgs if i["vis"] and not i["ok"]]
            check(len(imgs) > 0, "编辑页无 img")
            check(not bad, "存在 naturalWidth=0 的可见图: %s" % bad[:2])
            return {"img_total": len(imgs), "all_visible_naturalWidth_gt0": True, "sample": imgs[:3]}
        run_case("F-10", "editor", "Q-039", "页面所有可见 img naturalWidth>0 无 404", f_img_scan)

        def f_deploy():
            pg.locator("button", has_text="保存并下发").click()
            pg.wait_for_function("document.querySelector('.editor-page').innerText.includes('已保存：素材 #')", timeout=15000)
            pg.wait_for_function("document.querySelector('.editor-page').innerText.includes('设备已确认，当前素材已更新')", timeout=25000)
            txt = pg.locator(".editor-page").inner_text()
            m = re.search(r"已保存：素材 #(\d+)", txt)
            check(m is not None and "设备已确认" in txt, "保存或下发确认缺失")
            ev = shot(pg, "core_saved_deployed.png")
            return {"assetId": int(m.group(1)), "acked": True, "_evidence": ev}
        run_case("F-11", "editor/device", "核心链路", "保存素材并下发→设备 ACK→当前素材更新", f_deploy)

        def f_ota_success():
            pg.locator("#mp-back").click()
            pg.wait_for_selector(".device-head", timeout=10000)
            pg.locator("button", has_text="OTA 升级").click()
            pg.wait_for_selector(".ota-page", timeout=12000)
            pg.wait_for_function("document.querySelector('.ota-page') && document.querySelector('.ota-page').innerText.includes('发现新版本')", timeout=10000)
            txt = pg.locator(".ota-page").inner_text()
            check("1.59.749" in txt, "无新版本")
            pg.locator("button", has_text="立即升级").click()
            pg.wait_for_function("document.querySelector('.ota-page').innerText.includes('升级中')", timeout=5000)
            pg.wait_for_function("document.querySelector('.ota-page').innerText.includes('升级完成：设备已切换到新固件')", timeout=90000)
            pg.wait_for_function("document.querySelector('.ota-ver') && document.querySelector('.ota-ver').innerText.trim() === '1.59.749'", timeout=12000)
            txt = pg.locator(".ota-page").inner_text()
            check("100%" in txt and "success" in txt, "OTA 进度/历史状态缺失")
            ev = shot(pg, "core_ota_success.png")
            return {"firmware": "1.59.749", "progress": "100%", "status": "success", "_evidence": ev}
        run_case("F-12", "ota", "核心链路", "OTA 成功链路：升级到 1.59.749，进度100%", f_ota_success)

        def f_logout_relogin():
            pg.locator("#mp-back").click(); pg.wait_for_selector(".device-head", timeout=10000)
            pg.locator("#mp-back").click(); pg.wait_for_selector(".device-card", timeout=10000)
            pg.locator("#mp-tabbar button", has_text="我的").click()
            pg.wait_for_selector(".mine-openid", timeout=12000)
            pg.wait_for_function("document.querySelectorAll('.mine-stat__num')[0] && document.querySelectorAll('.mine-stat__num')[0].innerText.trim() !== ''", timeout=10000)
            before = [e.inner_text().strip() for e in pg.locator(".mine-stat__num").all()]
            pg.locator("button", has_text="退出登录").click()
            pg.wait_for_selector(".mp-modal", timeout=4000)
            pg.locator(".mp-modal__btns button", has_text="退出").click()
            pg.wait_for_function("window.__mp.currentPage().route === 'pages/index/index'", timeout=10000)
            pg.wait_for_selector(".device-card", timeout=12000)
            pg.locator("#mp-tabbar button", has_text="我的").click()
            pg.wait_for_selector(".mine-openid", timeout=12000)
            pg.wait_for_function("document.querySelectorAll('.mine-stat__num')[0] && document.querySelectorAll('.mine-stat__num')[0].innerText.trim() !== ''", timeout=10000)
            after = [e.inner_text().strip() for e in pg.locator(".mine-stat__num").all()]
            check(before == ["3", "1", "3"], "退出前统计异常（核心链路已保存第 3 条素材）: %s" % before)
            check(after == ["3", "1", "3"], "重登录后统计异常（应 3/1/3）: %s" % after)
            ev = shot(pg, "core_relogin_persist.png")
            return {"before": before, "after": after, "persisted": True, "_evidence": ev}
        run_case("F-13", "mine", "基础可用性", "退出登录→自动重登后设备/素材数据仍在（3/1/3）", f_logout_relogin)

        c.close()

        # 浏览器内 CORS 401/403 + 可见提示
        def f_cors():
            c = new_ctx(browser); pg = new_page(c)
            pg.goto(BASE + "/#/pages/index/index"); wait_mp(pg)
            with pg.expect_response(lambda r: r.url.endswith("/api/devices") and r.request.method == "GET") as resp401_info:
                r401 = pg.evaluate("""async () => {
                  const r = await fetch('http://127.0.0.1:8098/api/devices', {headers: {'Authorization':'Bearer bad.token.cors'}});
                  let j = {}; try { j = await r.json(); } catch(e) {}
                  return {status: r.status, code: j.code, message: j.message};
                }""")
            h401 = {k.lower(): v for k, v in resp401_info.value.headers.items()}
            r401["acao"] = h401.get("access-control-allow-origin")
            r_login = pg.evaluate("""async () => {
              const r = await fetch('http://127.0.0.1:8098/api/auth/login', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({code:'dev002'})});
              return await r.json();
            }""")
            tok = r_login.get("data", {}).get("token", "")
            with pg.expect_response(lambda r: r.url.endswith("/api/ota/versions") and r.request.method == "POST") as resp403_info:
                r403 = pg.evaluate("""async (tok) => {
                  const fd = new FormData();
                  fd.append('ver', '9.9.998');
                  fd.append('chunkSize', '1024');
                  fd.append('releaseNote', 'cors-probe');
                  fd.append('file', new Blob([new Uint8Array(4096)], {type:'application/octet-stream'}), 'probe.bin');
                  const r = await fetch('http://127.0.0.1:8098/api/ota/versions', {method:'POST', headers:{'Authorization':'Bearer '+tok}, body: fd});
                  let j = {}; try { j = await r.json(); } catch(e) {}
                  return {status: r.status, code: j.code, message: j.message};
                }""", tok)
            h403 = {k.lower(): v for k, v in resp403_info.value.headers.items()}
            r403["acao"] = h403.get("access-control-allow-origin")
            c.close()
            check(r401["status"] == 401 and r401["acao"], "401 缺 CORS/状态异常: %s" % r401)
            check(r401["code"] == 1002 and r401["message"], "401 无业务错误码/消息: %s" % r401)
            check(r403["status"] == 403 and r403["acao"], "403 缺 CORS/状态异常: %s" % r403)
            check(r403["code"] == 1003, "403 业务码非 1003: %s" % r403)
            return {"401": r401, "403": r403}
        run_case("F-14", "全局", "Q-037", "浏览器内 401/403 响应带 CORS 且前端可读错误", f_cors, channel="browser", layers="加载+交互")

        # ============ SQL 反射断言（N3） ============
        def f_sql1():
            rows = {}
            for t in ("device", "device_credential", "cmd_log", "asset", "asset_anim", "ota_version", "ota_task", "state_event", "device_log"):
                rows[t] = int(sql("SELECT COUNT(*) FROM %s;" % t))
            check(rows["device"] == 3 and rows["asset"] >= 3 and rows["ota_version"] == 3 and rows["cmd_log"] >= 2 and rows["ota_task"] >= 1, "核心表行数异常: %s" % rows)
            return {"sql": "SELECT COUNT(*) FROM 9 张业务表", "rows": rows}
        run_case("SQL-01", "MySQL", "N3", "核心业务表存在且行数 >0（device/asset/cmd_log/ota_task 有真实数据）", f_sql1, channel="node", layers="SQL反射", expected="device=3 asset>=3 ota_version=3 cmd_log>=2 ota_task>=1")

        def f_sql2():
            cmd = sql("SELECT COUNT(*), COUNT(DISTINCT message_id) FROM cmd_log;")
            ota = sql("SELECT COUNT(*) FROM ota_task t JOIN ota_version v ON t.version_id=v.id WHERE t.status='success' AND t.confirmed_chunk=v.chunk_total;")
            asset = sql("SELECT COUNT(*) FROM asset WHERE status='active';")
            dev = sql("SELECT firmware_ver, current_asset_id FROM device WHERE sn='device-001';")
            cmd_rows, cmd_distinct = [x.strip() for x in cmd.split("\t")]
            check(cmd_rows == cmd_distinct and int(cmd_rows) >= 2, "cmd_log message_id 不唯一: %s" % cmd)
            check(int(ota) >= 1, "无 100% success OTA 任务")
            check(int(asset) == 3, "active asset != 3: %s" % asset)
            dev_parts = dev.split("\t")
            check(dev_parts[0] == "1.59.749", "device firmware 未升级: %s" % dev)
            return {"sql": "cmd_log count/distinct message_id + ota_task success 100% + asset active + device firmware",
                    "cmd_log_count_distinct": cmd, "ota_success_100": int(ota), "asset_active": int(asset), "device_001": dev_parts}
        run_case("SQL-02", "MySQL", "N3", "关键指标聚合行数与本次预走观测一致（幂等/OTA 100%/素材3/固件1.59.749）", f_sql2, channel="node", layers="SQL反射", expected="cmd_log 计数=去重数；ota success=1；asset=3；firmware=1.59.749")

        def f_sql3():
            cmd_range = sql("SELECT MIN(created_at), MAX(created_at) FROM cmd_log;")
            task_range = sql("SELECT MIN(created_at), MAX(created_at) FROM ota_task;")
            check("2026-12-29" in cmd_range and "2026-12-29" in task_range, "时间范围未覆盖今日: %s / %s" % (cmd_range, task_range))
            return {"cmd_log_range": cmd_range, "ota_task_range": task_range, "observed_date": "2026-12-29"}
        run_case("SQL-03", "MySQL", "N3", "数据日期范围覆盖基线观察区间（2026-12-29 当日）", f_sql3, channel="node", layers="SQL反射", expected="cmd_log/ota_task created_at min=max=2026-12-29")

        # 运行期错误汇总
        runtime_errs = pg.evaluate("window.__mp && window.__mp.state ? window.__mp.state.errors.slice() : []") if not pg.is_closed() else []
        record("OBS-01", "全局", "运行期", "运行期零 pageerror/业务控制台错误（预期 401 除外）",
               "browser", "页面错误", "runtimeErrors=0；无 pageerror",
               {"runtimeErrors": runtime_errs, "pageErrors": PAGE_ERRORS[:5], "consoleErrors": [x for x in CONSOLE if "401" not in x and "403" not in x and "Failed to load resource" not in x][:5]},
               len(runtime_errs) == 0 and len(PAGE_ERRORS) == 0)

        browser.close()

    passed = sum(1 for c in CASES if c["status"] == "pass")
    failed = sum(1 for c in CASES if c["status"] == "fail")
    na = sum(1 for c in CASES if c["status"] == "na")
    result = {
        "finishedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
        "base": BASE,
        "summary": {"total": len(CASES), "pass": passed, "fail": failed, "na": na},
        "cases": CASES,
        "pageErrors": PAGE_ERRORS[:20],
        "consoleErrors": CONSOLE[:40],
    }
    (OUT / "acceptance_ui.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("ACCEPTANCE_UI_DONE total=%d pass=%d fail=%d na=%d" % (len(CASES), passed, failed, na))
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()