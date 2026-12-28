# -*- coding: utf-8 -*-
"""miniapp-iot-device-bridge 第 8 步 · 读接口并发压测脚本。

用法（后端 8098 已启动）：
    py -3.11 perf_test.py [--seconds 10] [--token <可选，不传则自动登录 dev001>]

口径：并发 10 / 20 / 50 各持续 10s，压 2 个核心读接口：
  1) GET /api/devices?page=1&size=10                              （设备列表，首页高频）
  2) GET /api/ota/versions/latest?sn=device-001&currentVer=0.0.0  （OTA 最新版本查询，含灰度过滤+版本比较）
输出：打印 markdown 表 + 写 evidence/perf/perf_result.json。
"""
import argparse
import json
import statistics
import threading
import time
from datetime import datetime
from pathlib import Path

import requests

BASE = "http://127.0.0.1:8098"
PROJECT = Path(__file__).resolve().parents[2]
OUT = PROJECT / "08_测试" / "evidence" / "perf"
OUT.mkdir(parents=True, exist_ok=True)

ENDPOINTS = [
    ("devices_list", "/api/devices?page=1&size=10"),
    ("ota_latest", "/api/ota/versions/latest?sn=device-001&currentVer=0.0.0"),
]
LEVELS = [10, 20, 50]


def login():
    r = requests.post(BASE + "/api/auth/login", json={"code": "dev001"}, timeout=10)
    r.raise_for_status()
    body = r.json()
    assert body.get("code") == 0, body
    return body["data"]["token"]


def percentile(sorted_vals, p):
    if not sorted_vals:
        return 0.0
    k = min(len(sorted_vals) - 1, max(0, int(round((p / 100.0) * (len(sorted_vals) - 1)))))
    return sorted_vals[k]


def run_level(endpoint, token, concurrency, seconds):
    lat, errors, codes = [], [0], [0]
    lock = threading.Lock()
    barrier = threading.Barrier(concurrency)
    stop_at = [0.0]

    def worker():
        s = requests.Session()
        s.trust_env = False
        s.headers.update({"Authorization": "Bearer " + token})
        barrier.wait()
        while time.time() < stop_at[0]:
            t0 = time.perf_counter()
            try:
                r = s.get(BASE + endpoint, timeout=10)
                ms = (time.perf_counter() - t0) * 1000.0
                try:
                    ok = r.status_code == 200 and r.json().get("code") == 0
                except Exception:
                    ok = False
                with lock:
                    lat.append(ms)
                    if not ok:
                        errors[0] += 1
            except Exception:
                ms = (time.perf_counter() - t0) * 1000.0
                with lock:
                    lat.append(ms)
                    errors[0] += 1
                    codes[0] += 1

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(concurrency)]
    t_start = time.time()
    stop_at[0] = t_start + seconds
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=seconds + 15)
    elapsed = time.time() - t_start
    lat.sort()
    total = len(lat)
    return {
        "endpoint": endpoint,
        "concurrency": concurrency,
        "seconds": round(elapsed, 2),
        "requests": total,
        "tps": round(total / elapsed, 1) if elapsed > 0 else 0,
        "avg_ms": round(statistics.mean(lat), 2) if lat else 0,
        "p50_ms": round(percentile(lat, 50), 2),
        "p95_ms": round(percentile(lat, 95), 2),
        "p99_ms": round(percentile(lat, 99), 2),
        "max_ms": round(lat[-1], 2) if lat else 0,
        "error_rate_pct": round(errors[0] * 100.0 / total, 3) if total else 0.0,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=int, default=10)
    ap.add_argument("--token", default="")
    args = ap.parse_args()
    token = args.token or login()
    results = []
    for name, ep in ENDPOINTS:
        for c in LEVELS:
            res = run_level(ep, token, c, args.seconds)
            res["name"] = name
            results.append(res)
            print("concurrency=%-3d %-12s req=%-5d TPS=%-7.1f avg=%-6.1fms p95=%-6.1fms p99=%-6.1fms max=%-7.1fms err=%s%%" % (
                res["concurrency"], name, res["requests"], res["tps"], res["avg_ms"], res["p95_ms"], res["p99_ms"], res["max_ms"], res["error_rate_pct"]))
    doc = {"generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "base_url": BASE,
           "client": "Python3.11 requests + threading（同机回环）", "seconds_per_level": args.seconds, "results": results}
    (OUT / "perf_result.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print("saved:", OUT / "perf_result.json")


if __name__ == "__main__":
    main()