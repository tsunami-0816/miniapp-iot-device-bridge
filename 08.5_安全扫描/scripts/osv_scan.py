#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第 8.5 步 · 依赖 CVE 探针（Maven 运行时依赖 → OSV.dev 批量查询）

用法：py -3.11 scripts/osv_scan.py <maven_deps.txt> <out.json>
输入：mvn dependency:list -DincludeScope=runtime -DoutputFile=... 的输出
输出：evidence/*.json（含每个依赖的命中漏洞 id/summary/severity/CVSS/fixed）
"""
import json
import re
import sys
import urllib.request
from pathlib import Path

OSV_BATCH = "https://api.osv.dev/v1/querybatch"
OSV_VULN = "https://api.osv.dev/v1/vulns/"
LINE_RE = re.compile(r"^\s+([\w.\-]+):([\w.\-]+):jar:([\w.\-]+):(\w+)")


def parse_deps(path: Path):
    out = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = LINE_RE.match(line)
        if m:
            g, a, v, scope = m.groups()
            out.append({"name": f"{g}:{a}", "version": v, "scope": scope})
    return out


def post(url, payload):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get(url):
    with urllib.request.urlopen(url, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def cvss_of(detail):
    best = None
    for s in detail.get("severity") or []:
        sc = s.get("score", "")
        try:
            if sc.startswith("CVSS:4"):
                nums = sc.split("/")
                for n in nums:
                    pass
                # CVSS v4 向量没有直接分数：采用 database_specific 严重度
            else:
                # CVSS:3.x 向量：取 database_specific 或按基础分（OSV 常给 score 为向量）
                pass
        except Exception:
            pass
    dbsev = (detail.get("database_specific") or {}).get("severity")
    for s in detail.get("severity") or []:
        sc = s.get("score", "")
        if re.fullmatch(r"\d+(\.\d+)?", sc):
            val = float(sc)
            best = val if best is None else max(best, val)
    return best, dbsev


def main():
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    deps = parse_deps(src)
    queries = [{"package": {"name": d["name"], "ecosystem": "Maven"}, "version": d["version"]} for d in deps]
    hits = []
    for i in range(0, len(queries), 100):
        chunk = queries[i:i + 100]
        res = post(OSV_BATCH, {"queries": chunk})
        for q, r in zip(chunk, res.get("results", [])):
            for v in r.get("vulns", []) or []:
                hits.append((q["package"]["name"], q["version"], v["id"]))
    detail_map = {}
    findings = []
    for name, ver, vid in hits:
        if vid not in detail_map:
            try:
                detail_map[vid] = get(OSV_VULN + vid)
            except Exception as e:  # noqa
                detail_map[vid] = {"id": vid, "summary": f"(detail fetch failed: {e})"}
        d = detail_map[vid]
        score, dbsev = cvss_of(d)
        affected = []
        for aff in d.get("affected") or []:
            if aff.get("package", {}).get("name") == name:
                for r in aff.get("ranges") or []:
                    for ev in r.get("events") or []:
                        if "fixed" in ev:
                            affected.append(ev["fixed"])
        findings.append({
            "package": name,
            "version": ver,
            "id": vid,
            "aliases": d.get("aliases", []),
            "summary": d.get("summary", ""),
            "cvss": score,
            "db_severity": dbsev,
            "fixed_in": sorted(set(affected)),
            "published": d.get("published", ""),
        })
    result = {"source": str(src), "dependency_count": len(deps), "dependencies": deps,
              "hit_count": len(findings), "findings": findings}
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"deps={len(deps)} hits={len(findings)}")
    for f in findings:
        print(f"  {f['package']}:{f['version']} | {f['id']} | cvss={f['cvss']} sev={f['db_severity']} | fixed={f['fixed_in']} | {f['summary'][:90]}")


if __name__ == "__main__":
    main()