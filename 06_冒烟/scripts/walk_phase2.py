# -*- coding: utf-8 -*-
"""阶段二 Agent 代走补充脚本（2026-12-26 自动推进轮）
覆盖阶段一清单里「留给真人点」的两块，由 Agent 在真实环境（8098/5188 + 模拟器）代走留证：
  1) S2 我的页 → 退出登录 → 回首页自动重新登录（D-09）
  2) ④ 角色权限矩阵：dev002 越权 / 非管理员上传固件 / 未登录 1002（接口实测）
产出：06_冒烟/evidence/phase2_*.png + phase2_walk.json
"""
import json
import os
import sys
import time
import urllib.request
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
SMOKE = os.path.dirname(HERE)
EVID = os.path.join(SMOKE, "evidence")
os.makedirs(EVID, exist_ok=True)

BASE = "http://127.0.0.1:5188"
API = "http://127.0.0.1:8098"

results = []
errors = []


def rec(name, ok, detail):
    results.append({"name": name, "ok": bool(ok), "detail": detail})
    print(("PASS " if ok else "FAIL ") + name + " " + json.dumps(detail, ensure_ascii=False))


_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http(method, path, token=None, body=None, raw=None, ctype=None):
    url = API + path
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if raw is not None:
        data = raw
        headers["Content-Type"] = ctype
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with _opener.open(req, timeout=15) as r:
            txt = r.read().decode("utf-8", "replace")
            return r.status, json.loads(txt)
    except urllib.error.HTTPError as e:
        txt = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(txt)
        except Exception:
            return e.code, {"raw": txt}


def multipart(fields, files):
    boundary = "----walkphase2" + str(int(time.time() * 1000))
    parts = []
    for k, v in fields.items():
        parts.append(("--" + boundary + "\r\n").encode())
        parts.append(('Content-Disposition: form-data; name="%s"\r\n\r\n' % k).encode())
        parts.append(str(v).encode("utf-8") + b"\r\n")
    for k, (fn, data, ct) in files.items():
        parts.append(("--" + boundary + "\r\n").encode())
        parts.append(('Content-Disposition: form-data; name="%s"; filename="%s"\r\n' % (k, fn)).encode())
        parts.append(("Content-Type: " + ct + "\r\n\r\n").encode())
        parts.append(data + b"\r\n")
    parts.append(("--" + boundary + "--\r\n").encode())
    return b"".join(parts), "multipart/form-data; boundary=" + boundary


def main():
    # ---------- 1) 权限矩阵（接口实测） ----------
    st, r = http("GET", "/api/devices")
    rec("P1 未登录 GET /api/devices → 401/1002", st == 401 and r.get("code") == 1002, {"status": st, "code": r.get("code")})

    st, r = http("POST", "/api/auth/login", body={"code": "dev001"})
    tok1 = r["data"]["token"]
    st, r = http("GET", "/api/devices?page=1&size=20", token=tok1)
    rec("P2 管理员 dev001 设备列表 total=3", st == 200 and r["data"].get("total") == 3, {"status": st, "total": r["data"].get("total")})

    st, r = http("POST", "/api/auth/login", body={"code": "dev002"})
    tok2 = r["data"]["token"]
    st, r = http("GET", "/api/devices?page=1&size=20", token=tok2)
    rec("P3 普通用户 dev002 设备列表 total=0（按 openid 隔离）", st == 200 and r["data"].get("total") == 0, {"status": st, "total": r["data"].get("total")})

    st, r = http("GET", "/api/devices/device-001", token=tok2)
    rec("P4 dev002 看他人设备 → 403/1003", st == 403 and r.get("code") == 1003, {"status": st, "code": r.get("code"), "msg": (r.get("message") or "")[:40]})

    st, r = http("POST", "/api/devices/device-001/commands", token=tok2, body={"type": "param", "payload": {"brightness": 50}})
    rec("P5 dev002 向他人设备下发参数 → 禁止（403/1003/1004）", st in (403, 404) and r.get("code") in (1003, 1004), {"status": st, "code": r.get("code"), "msg": (r.get("message") or "")[:40]})

    bb, ct = multipart({"ver": "9.9.9", "releaseNote": "deny"}, {"file": ("fw.bin", os.urandom(64), "application/octet-stream")})
    st, r = http("POST", "/api/ota/versions", token=tok2, raw=bb, ctype=ct)
    rec("P6 dev002 上传固件版本 → 403/1003 仅管理员", st == 403 and r.get("code") == 1003 and "管理员" in (r.get("message") or ""), {"status": st, "code": r.get("code"), "msg": (r.get("message") or "")[:40]})

    # ---------- 2) S2 退出登录 → 自动重新登录（真实浏览器） ----------
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 480, "height": 940}, device_scale_factor=2)

        def new_page():
            pg = ctx.new_page()
            pg.set_default_timeout(12000)
            pg.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
            pg.on("console", lambda m: errors.append("console.error: " + m.text) if m.type == "error" else None)
            return pg

        # 首页：确认已自动登录并有设备卡片
        page = new_page()
        page.goto(BASE + "/#/pages/index/index")
        page.wait_for_selector(".device-card", timeout=15000)
        page.wait_for_timeout(500)
        page.screenshot(path=os.path.join(EVID, "phase2_20_index.png"))

        # 我的页用新开标签整页加载（自研 runtime 只在整页加载时按 hash 路由）
        mine = new_page()
        mine.goto(BASE + "/#/pages/mine/index")
        mine.wait_for_selector(".mine-openid", timeout=15000)
        mine.wait_for_function("document.querySelector('.mine-openid') && document.querySelector('.mine-openid').innerText.length > 5", timeout=15000)
        mine.wait_for_function("document.querySelectorAll('.mine-stat__num')[0] && document.querySelectorAll('.mine-stat__num')[0].innerText.trim() !== ''", timeout=10000)
        mine_txt = mine.locator(".mine-page").inner_text()
        openid = mine.locator(".mine-openid").inner_text().strip()
        stats = [e.inner_text().strip() for e in mine.locator(".mine-stat__num").all()]
        rec("S2-a 我的页：脱敏 openid + 统计", ("mock_o" in mine_txt and "••••" in mine_txt), {"openid": openid, "stats": stats})
        mine.screenshot(path=os.path.join(EVID, "phase2_21_mine_before_logout.png"))

        mine.locator("button", has_text="退出登录").click()
        mine.wait_for_selector(".mp-modal", timeout=5000)
        mine.wait_for_timeout(200)
        modal_txt = mine.locator(".mp-modal__box").inner_text().replace("\n", "|")
        mine.screenshot(path=os.path.join(EVID, "phase2_22_logout_modal.png"))
        rec("S2-b 点退出登录 → 弹确认框", "退出登录" in modal_txt and "退出" in modal_txt, {"modal": modal_txt[:80]})

        mine.locator(".mp-modal__btns button.ok").click()
        mine.wait_for_function("window.__mp && window.__mp.currentPage() && window.__mp.currentPage().route === 'pages/index/index'", timeout=10000)
        mine.wait_for_selector(".device-card", timeout=15000)
        mine.wait_for_timeout(600)
        idx_txt = mine.locator("#mp-body").inner_text()
        cards = mine.locator(".device-card").count()
        mine.screenshot(path=os.path.join(EVID, "phase2_23_after_logout_relogin.png"))
        rec("S2-c 退出后 reLaunch 首页并自动重新登录（设备列表恢复）",
            cards == 3 and ("device-001" in idx_txt),
            {"cards": cards, "has_device_001": "device-001" in idx_txt})

        # 重登后再进我的页（新标签整页加载），openid 应重新出现且与退出前一致
        mine2 = new_page()
        mine2.goto(BASE + "/#/pages/mine/index")
        mine2.wait_for_selector(".mine-openid", timeout=12000)
        mine2.wait_for_function("document.querySelector('.mine-openid') && document.querySelector('.mine-openid').innerText.length > 5", timeout=12000)
        openid2 = mine2.locator(".mine-openid").inner_text().strip()
        rec("S2-d 重新登录后我的页 openid 恢复显示", openid2 == openid, {"openid": openid2})
        mine2.screenshot(path=os.path.join(EVID, "phase2_24_relogin_mine.png"))
        browser.close()

    out = {"all_ok": all(x["ok"] for x in results), "passed": sum(1 for x in results if x["ok"]), "total": len(results), "results": results, "console_or_page_errors": errors}
    with open(os.path.join(EVID, "phase2_walk.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("RESULT " + json.dumps({"all_ok": out["all_ok"], "passed": out["passed"], "total": out["total"], "errors": errors[:3]}, ensure_ascii=False))
    sys.exit(0 if out["all_ok"] else 1)


if __name__ == "__main__":
    main()