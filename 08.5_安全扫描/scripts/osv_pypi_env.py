# -*- coding: utf-8 -*-
"""第 8.5 步 · 本机实际安装的 Python 依赖（QA 自动化 + 模拟器）版本 → OSV 批量查询

用法：py -3.11 scripts/osv_pypi_env.py <out.json>
"""
import importlib.metadata as md
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REQ = ROOT / "08_测试" / "qa-automation" / "requirements.txt"
EXTRA = ["requests", "websocket-client", "paho-mqtt"]  # 05_代码/simulator 实际 import 的第三方包

names = set()
for line in REQ.read_text(encoding="utf-8").splitlines():
    s = line.strip()
    if s and not s.startswith("#"):
        names.add(re.split(r"[<>=!~; ]", s)[0].strip().lower())
names.update(EXTRA)

deps = []
for n in sorted(names):
    try:
        v = md.version(n)
        deps.append({"name": n, "version": v})
    except md.PackageNotFoundError:
        deps.append({"name": n, "version": None})

queries = [{"package": {"name": d["name"], "ecosystem": "PyPI"}, "version": d["version"]} for d in deps if d["version"]]
req = urllib.request.Request("https://api.osv.dev/v1/querybatch",
                             data=json.dumps({"queries": queries}).encode(),
                             headers={"Content-Type": "application/json"})
with urllib.request.urlopen(req, timeout=60) as r:
    res = json.loads(r.read().decode())

findings = []
for q, r in zip(queries, res.get("results", [])):
    for v in r.get("vulns", []) or []:
        detail = None
        try:
            with urllib.request.urlopen("https://api.osv.dev/v1/vulns/" + v["id"], timeout=60) as rr:
                detail = json.loads(rr.read().decode())
        except Exception:
            detail = {}
        sev = (detail.get("database_specific") or {}).get("severity")
        fixed = []
        for aff in detail.get("affected") or []:
            for rg in aff.get("ranges") or []:
                for ev in rg.get("events") or []:
                    if "fixed" in ev:
                        fixed.append(ev["fixed"])
        findings.append({"name": q["package"]["name"], "version": q["version"], "id": v["id"],
                         "db_severity": sev, "fixed_in": sorted(set(fixed)),
                         "summary": detail.get("summary", "")})

out = Path(sys.argv[1])
out.write_text(json.dumps({"dependencies": deps, "findings": findings}, ensure_ascii=False, indent=2), encoding="utf-8")
print("checked", len(queries), "installed pkgs; findings", len(findings))
for f in findings:
    print(" ", f["name"], f["version"], f["id"], f["db_severity"], f["fixed_in"], f["summary"][:80])