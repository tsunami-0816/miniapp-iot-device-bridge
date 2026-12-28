# -*- coding: utf-8 -*-
"""用本机 JMeter（D:\\tools\\jmeter）对读接口做交叉验证压测，解析 JTL 生成 evidence/jmeter/jmeter_summary.json。

用法（后端 8098 已启动）：
    py -3.11 jmeter/run_jmeter.py
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

QA = Path(__file__).resolve().parents[1]
PROJECT = QA.parents[1]
JMETER = os.environ.get("JMETER_BAT", r"D:\tools\jmeter\bin\jmeter.bat")
OUT = PROJECT / "08_测试" / "evidence" / "jmeter"
OUT.mkdir(parents=True, exist_ok=True)
JMX = QA / "jmeter" / "read_perf.jmx"
BASE = "http://127.0.0.1:8098"
ENDPOINTS = [
    ("devices_list", "/api/devices?page=1&size=10"),
    ("ota_latest", "/api/ota/versions/latest?sn=device-001&currentVer=0.0.0"),
]
LEVELS = [10, 20, 50]
DURATION = 10


def login():
    r = requests.post(BASE + "/api/auth/login", json={"code": "dev001"}, timeout=10)
    r.raise_for_status()
    b = r.json()
    assert b.get("code") == 0, b
    return b["data"]["token"]


def pct(sorted_vals, p):
    if not sorted_vals:
        return 0.0
    k = min(len(sorted_vals) - 1, max(0, int(round((p / 100.0) * (len(sorted_vals) - 1)))))
    return sorted_vals[k]


def bake_jmx(path, threads, token, tmp_path):
    """把 ${__P(...)} 占位直接烘成字面量写临时 JMX。

    原因（2026-12-27 实测）：① ThreadGroup.num_threads 是 intProp，XStream 不接受函数表达式
    （NumberFormatException: For input string "${__P(threads,10)}"）；② 经 jmeter.bat(cmd.exe)
    传 -Jpath=...&size=10 时 & 被 cmd 当命令分隔符截断。烘字面量 + 只用无 & 的普通参数调用即可。
    """
    with open(JMX, encoding="utf-8") as fp:
        txt = fp.read()
    txt = txt.replace("${__P(threads,10)}", str(threads))
    txt = txt.replace("${__P(duration,10)}", str(DURATION))
    txt = txt.replace("${__P(token,)}", token)
    safe_path = path.replace("&", "&amp;")
    txt = txt.replace("${__P(path,/api/devices?page=1&amp;size=10)}", safe_path)
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as fp:
        fp.write(txt)
    return tmp_path


def run_one(name, path, threads, token):
    jtl = OUT / ("%s_c%d.jtl" % (name, threads))
    if jtl.exists():
        jtl.unlink()
    log = OUT / ("%s_c%d.log" % (name, threads))
    tmp_jmx = bake_jmx(path, threads, token, OUT / ("_tmp_%s_c%d.jmx" % (name, threads)))
    cmd = [JMETER, "-n", "-t", str(tmp_jmx), "-l", str(jtl), "-j", str(log)]
    env = dict(os.environ)
    env["HEAP"] = "-Xms64m -Xmx192m -XX:MaxMetaspaceSize=128m"   # 本机内存紧，覆盖 jmeter.bat 默认 1g 堆
    t0 = time.time()
    try:
        cp = subprocess.run(cmd, capture_output=True, timeout=90, env=env)
        rc_out = cp.returncode
        err_tail = (cp.stderr or cp.stdout or b"")[-400:].decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        rc_out = "timeout(90s)"
        err_tail = "JMeter 90s 未退出"
    elapsed = time.time() - t0
    if not jtl.exists():
        return {"name": name, "endpoint": path, "concurrency": threads, "error": "JMeter 未产出 JTL（rc=%s）：%s" % (rc_out, err_tail)}
    lat, ok_cnt, total = [], 0, 0
    first_ts, last_ts = None, None
    with open(jtl, encoding="utf-8", errors="ignore") as fp:
        lines = fp.read().splitlines()
    if not lines:
        return {"name": name, "endpoint": path, "concurrency": threads, "error": "JTL 为空"}
    header = [h.strip() for h in lines[0].split(",")]
    idx = {h: i for i, h in enumerate(header)}
    for line in lines[1:]:
        parts = line.split(",")
        if len(parts) < len(header):
            continue
        try:
            ts = int(parts[idx["timeStamp"]])
            el = int(parts[idx["elapsed"]])
            ok = parts[idx["success"]].strip().lower() == "true"
        except Exception:
            continue
        total += 1
        lat.append(el)
        ok_cnt += 1 if ok else 0
        first_ts = ts if first_ts is None else min(first_ts, ts)
        last_ts = ts if last_ts is None else max(last_ts, ts)
    lat.sort()
    wall = ((last_ts - first_ts) / 1000.0 + DURATION) if first_ts is not None else elapsed
    return {
        "name": name, "endpoint": path, "concurrency": threads, "duration_s": DURATION,
        "requests": total, "tps": round(total / wall, 1) if wall > 0 else 0,
        "avg_ms": round(sum(lat) / total, 2) if total else 0,
        "p50_ms": pct(lat, 50), "p95_ms": pct(lat, 95), "p99_ms": pct(lat, 99), "max_ms": lat[-1] if lat else 0,
        "error_rate_pct": round((total - ok_cnt) * 100.0 / total, 3) if total else 0.0,
        "jmeter_wall_s": round(elapsed, 1), "rc": rc_out,
    }


def main():
    token = login()
    results = []
    for name, ep in ENDPOINTS:
        for c in LEVELS:
            r = run_one(name, ep, c, token)
            results.append(r)
            if "error" in r:
                print("ERROR", name, c, r["error"])
            else:
                print("JMeter concurrency=%-3d %-12s req=%-5d TPS=%-7.1f avg=%-7.1fms p95=%-7.1fms err=%s%%" % (
                    c, name, r["requests"], r["tps"], r["avg_ms"], r["p95_ms"], r["error_rate_pct"]))
    doc = {"generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "tool": "Apache JMeter (本机 D:\\tools\\jmeter)",
           "jmx": "jmeter/read_perf.jmx", "duration_s": DURATION, "results": results}
    (OUT / "jmeter_summary.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    for tmp in OUT.glob("_tmp_*.jmx"):
        tmp.unlink()
    print("saved:", OUT / "jmeter_summary.json")


if __name__ == "__main__":
    sys.exit(main())