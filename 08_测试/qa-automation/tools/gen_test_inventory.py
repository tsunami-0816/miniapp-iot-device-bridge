# -*- coding: utf-8 -*-
"""用例清单生成器：以 pytest --collect-only 的真实收集结果为准（含参数化展开），docstring 从源码 AST 取。

- L1：testcases/l1_unit/test_sim_device_unit.py 复用产品单测 05_代码/simulator/test_sim_device.py（from ... import *）
- P0 标记：函数装饰器含 pytest.mark.p0（参数化用例继承函数标记）
用法：py -3.11 -X utf8 tools/gen_test_inventory.py
退出码：0 正常；非 0 表示收集失败/数量与预期不符
"""
import ast
import io
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
QA = os.path.dirname(HERE)
OUT = os.path.join(os.path.dirname(QA), "全量测试用例清单.md")
PROJ = os.path.dirname(os.path.dirname(QA))
PROD_L1 = os.path.join(PROJ, "05_代码", "simulator", "test_sim_device.py")

LAYERS = [
    ("l1_unit", "L1 单元测试", "纯函数逻辑（SimDevice 签名材料/分片校验/乱序续发/ACK 组包），不碰 DB/HTTP/中间件"),
    ("l2_api", "L2 接口集成测试", "真实 HTTP 打 127.0.0.1:8098 后端 + 真实 MySQL/Redis/MQTT/RabbitMQ"),
    ("l3_integration", "L3 中间件集成测试", "直连真实 MySQL 3310 / Redis 6381 / RabbitMQ 5674 / Mosquitto 1883"),
    ("l4_e2e", "L4 端到端测试", "SimDevice 真机 MQTT + WebSocket + OTA 全链路（真实 compose 中间件）"),
]
EXPECT = {"l1_unit": 20, "l2_api": 93, "l3_integration": 13, "l4_e2e": 6}


def scan(path):
    """返回 {test_name: (is_p0, doc_first_line)}"""
    out = {}
    with io.open(path, "r", encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename=path)
    mod_doc = (ast.get_docstring(tree) or "").strip().splitlines()
    mod_doc0 = mod_doc[0] if mod_doc else ""
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
            deco = ",".join(ast.unparse(d) for d in node.decorator_list)
            doc = (ast.get_docstring(node) or "").strip().splitlines()
            out[node.name] = ("p0" in deco, doc[0] if doc else mod_doc0)
    return out


def main():
    proc = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-o", "addopts="],
                          cwd=QA, capture_output=True, text=True, encoding="utf-8", errors="replace")
    ids = []
    for ln in (proc.stdout or "").splitlines():
        ln = ln.strip()
        if ln.startswith("testcases/") and "::" in ln:
            ids.append(ln)
        elif ln.startswith("testcases/") and ln.endswith(".py"):
            ids.append(ln)  # 收集失败行（无 ::）
    items = []
    for nid in ids:
        path, _, rest = nid.partition("::")
        if not rest:
            continue
        base = rest.split("[", 1)[0]
        param = "[" + rest.split("[", 1)[1] if "[" in rest else ""
        items.append((path, base, param, nid))
    docs = {}
    for path in sorted({i[0] for i in items}):
        p = os.path.join(QA, path)
        docs[path] = scan(p)
        if path.startswith("testcases/l1_unit/"):
            # L1 是 import * 复用产品单测，docstring 去产品文件补
            if os.path.exists(PROD_L1):
                for k, v in scan(PROD_L1).items():
                    docs[path].setdefault(k, v)
    lines = []
    lines.append("# 全量测试用例清单（miniapp-iot-device-bridge · 第 8 步）")
    lines.append("")
    lines.append("> 自动生成：`cd 08_测试/qa-automation && py -3.11 -X utf8 tools/gen_test_inventory.py`（以 `pytest --collect-only` 真实收集结果为准，参数化逐条展开；docstring 取源码 AST）。")
    lines.append("> 运行方式：`cd 08_测试/qa-automation && py -3.11 -m pytest`（`pytest.ini`：`-q -p no:cacheprovider --alluredir=reports/allure-results --clean-alluredir`，`testpaths=testcases`）。")
    lines.append("> 最近一次全量实跑（2026-12-27 06:26，日志 `08_测试/evidence/pytest/full_run.log`）：**131 passed, 1 xfailed, 0 failed, 2 warnings in 25.04s**。")
    lines.append("> 1 条 xfailed = `l2_api/test_asset_api.py::test_upload_missing_file_rejected`（`@pytest.mark.xfail(strict=True)`，对应 `_问题台账.md` **Q-025**，P2 deferred：非 multipart 的 `POST /api/assets` 返回 500/5002 而非 400/1001）。")
    lines.append("")
    total = 0
    p0_total = 0
    detail = []
    summary = []
    for d, title, desc in LAYERS:
        rows = [i for i in items if i[0].startswith("testcases/%s/" % d)]
        n = len(rows)
        n_p0 = sum(1 for (path, base, _p, _n) in rows if docs.get(path, {}).get(base, (False, ""))[0])
        total += n
        p0_total += n_p0
        summary.append((title, d, desc, n, n_p0))
        detail.append("## %s（%d 条，其中 P0 %d 条）" % (title, n, n_p0))
        detail.append("")
        detail.append("- 目录：`testcases/%s/` —— %s" % (d, desc))
        if d == "l1_unit":
            detail.append("- 来源：`testcases/l1_unit/test_sim_device_unit.py` 通过 `from test_sim_device import *` 复用产品单测 `05_代码/simulator/test_sim_device.py`（同一份断言，不复制不改写）。")
        detail.append("")
        detail.append("| # | 文件 | 用例节点 | P0 | 验证点（docstring 首行） |")
        detail.append("|---|---|---|---|---|")
        for i, (path, base, param, nid) in enumerate(rows, 1):
            is_p0, doc = docs.get(path, {}).get(base, (False, ""))
            doc = doc.replace("|", "\\|").replace("\n", " ")
            name = base + (param if param else "")
            detail.append("| %d | %s | `%s` | %s | %s |" % (i, os.path.basename(path), name, "P0" if is_p0 else "", doc))
        detail.append("")
    lines.append("## 分层汇总")
    lines.append("")
    lines.append("| 层级 | 位置 | 验证内容 | 用例数 | 其中 P0 |")
    lines.append("|---|---|---|---|---|")
    for (title, d, desc, n, n_p0) in summary:
        lines.append("| %s | `testcases/%s/` | %s | %d | %d |" % (title, d, desc, n, n_p0))
    lines.append("| **合计** | — | `py -3.11 -m pytest` 全量一键 | **%d** | **%d** |" % (total, p0_total))
    lines.append("")
    lines.extend(detail)
    lines.append("## 说明")
    lines.append("")
    lines.append("- 四象限（正向/反向/边界/越权）按核心接口分布：`auth/login`、`auth/me`、`health`、`devices`（列表/详情/快照/日志/凭证/配网）、`commands`（参数校验/下发/回执/幂等/超时）、`assets`（上传/列表/部署/删除/校验）、`ota`（版本上传/列表/latest 灰度/任务创建/分片进度/结果上报/错误分支）、`ws` 状态推送与快照。")
    lines.append("- P0 用例（`@pytest.mark.p0`）已同步沉淀为 `08_测试/p0_cases.json`，可用 `py -3.11 scripts/p0_regression_test.py 08_测试/p0_cases.json` 脱离 pytest 引擎独立回归（实跑结果见 `08_测试/测试报告.md`）。")
    lines.append("- 已知缺陷走 `xfail(strict=True)` 而不是 skip：修掉后 strict 会变 XPASS→失败，倒逼摘掉标记（Q-025 关闭条件见 `_问题台账.md`）。")
    lines.append("- 降级说明：L3 未装 testcontainers（离线本机不拉新镜像），按 prompt 允许降级为直连真实 compose 中间件（3310/6381/5674/1883），详见 `qa-automation/README.md`。")
    lines.append("")
    with io.open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))
    print("WROTE %s total=%d p0=%d" % (OUT, total, p0_total))
    for d, _t, _desc in LAYERS:
        got = sum(1 for i in items if i[0].startswith("testcases/%s/" % d))
        print("  %s collected=%d expect=%d" % (d, got, EXPECT[d]))
        if got != EXPECT[d]:
            print("MISMATCH", d)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())