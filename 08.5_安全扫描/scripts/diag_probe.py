# -*- coding: utf-8 -*-
"""渗透诊断：打印关键响应原文（第 8.5 步证据补充）"""
import json
import requests

B = "http://127.0.0.1:8098"
s = requests.Session()
s.trust_env = False


def show(tag, r, n=500):
    print("=" * 20, tag, "http=", r.status_code)
    print(r.text[:n])


t = s.post(B + "/api/auth/login", json={"code": "dev001"}, timeout=10).json()["data"]["token"]
H = {"Authorization": "Bearer " + t}

show("devices list dev001", s.get(B + "/api/devices?page=1&size=10", headers=H, timeout=10))
r = s.get(B + "/api/assets/9", headers=H, timeout=10)
show("asset 9 detail", r)
try:
    p = r.json()["data"].get("path")
except Exception:
    p = None
print("asset path:", p)
if p:
    show("files unauth GET /files/" + p, s.get(B + "/files/" + p, timeout=10), 200)
    head = s.head(B + "/files/" + p, timeout=10)
    print("HEAD /files/...", head.status_code, dict(head.headers))

show("actuator", s.get(B + "/actuator", timeout=10), 400)
show("actuator/metrics", s.get(B + "/actuator/metrics", timeout=10), 400)
show("actuator/info", s.get(B + "/actuator/info", timeout=10), 200)
show("actuator/health", s.get(B + "/actuator/health", timeout=10), 400)
m = s.get(B + "/actuator/metrics/jvm.memory.used", timeout=10)
show("actuator/metrics/jvm.memory.used", m, 300)
show("v3/api-docs len", s.get(B + "/v3/api-docs", timeout=10), 160)
sw = s.get(B + "/swagger-ui/index.html", timeout=10, allow_redirects=True)
print("swagger-ui final:", sw.status_code, sw.url, len(sw.text))

# 畸形 JSON 两种 Content-Type
r1 = s.post(B + "/api/devices/device-001/commands", headers={**H, "Content-Type": "application/json"}, data="{bad json", timeout=10)
show("bad json (application/json)", r1, 300)
r2 = s.post(B + "/api/devices/device-001/commands", headers=H, data="{bad json", timeout=10)
show("bad json (no content-type)", r2, 300)
r3 = s.post(B + "/api/devices/device-001/commands", headers={**H, "Content-Type": "text/plain"}, data="hello", timeout=10)
show("text/plain body", r3, 300)

# 响应头
r = s.get(B + "/api/health", timeout=10)
print("health headers:", {k: v for k, v in r.headers.items()})
# CORS 预检头
r = s.options(B + "/api/devices", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "DELETE",
                                           "Access-Control-Request-Headers": "authorization"}, timeout=10)
print("preflight:", r.status_code, {k: v for k, v in r.headers.items() if k.lower().startswith("access-control")})
# 500 时是否泄露堆栈
print("bad json body has stack:", any(x in r1.text for x in ("at com.iot", "java.lang", "Exception")))
# 设备 001 归属：dev001 列表为空则确认 device-001 的 owner
e = s.get(B + "/api/devices/device-001", headers=H, timeout=10)
show("dev001 detail device-001", e, 200)