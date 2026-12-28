# -*- coding: utf-8 -*-
"""汇总 osv_maven.json 的 HIGH/CRITICAL 命中（第 8.5 步证据）"""
import json
import sys
from pathlib import Path

evidence = Path(__file__).resolve().parents[1] / "evidence"
p = Path(sys.argv[1]) if len(sys.argv) > 1 else evidence / "osv_maven.json"
out = Path(sys.argv[2]) if len(sys.argv) > 2 else evidence / "osv_high_summary.txt"
d = json.loads(p.read_text(encoding="utf-8"))
hi = [f for f in d["findings"] if f["db_severity"] in ("HIGH", "CRITICAL")]
mod = [f for f in d["findings"] if f["db_severity"] == "MODERATE"]
low = [f for f in d["findings"] if f["db_severity"] == "LOW"]
lines = [f"deps={d['dependency_count']} hits={d['hit_count']} CRITICAL={sum(1 for f in hi if f['db_severity']=='CRITICAL')} HIGH={sum(1 for f in hi if f['db_severity']=='HIGH')} MODERATE={len(mod)} LOW={len(low)} unknown={sum(1 for f in d['findings'] if not f['db_severity'])}"]
for f in sorted(hi, key=lambda x: (x["package"], x["id"])):
    lines.append("{}:{} | {} | {} | fix={} | {}".format(
        f["package"].split(":")[-1], f["version"], f["db_severity"], f["id"],
        ",".join(f["fixed_in"][-3:]), f["summary"][:110]))
out.write_text("\n".join(lines), encoding="utf-8")
print("\n".join(lines))