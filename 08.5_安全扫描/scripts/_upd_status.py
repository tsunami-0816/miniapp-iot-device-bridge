# -*- coding: utf-8 -*-
import io
p = r"W:\projects\miniapp-iot-device-bridge\_项目状态.md"
raw = io.open(p, encoding="utf-8").read()
t = raw.split("\n")

def line(i):  # 1-based
    return t[i - 1]

assert line(6).startswith("## ✅ 第 8 步全量测试已收口")
assert line(16).startswith("- **当前在**")
assert line(17).startswith("- **一句话现场**")
assert line(18).startswith("- **下一步动作**")
assert line(27).startswith("- 当前阶段：**第 8.5 步")
assert line(59).startswith("| 8.5 | 安全扫描 | 未开始 |")
assert line(76).startswith("- 累计失败记录数：3")
assert line(94).startswith("- 无（第 6 步")
assert line(122).startswith("| 2026-12-27 | 自动推进轮（夜间05 续轮")

top_block = """## 🛑 第 8.5 步安全扫描已跑完，P1 未清零 → 安全闸 fail，停在「等用户拍板」（2026-12-27 09:0x · 夜间05 轮）

- **结论**：五项扫描全部落盘；**P0 = 0**；**P1 = 1（Q-026 open）** → 安全闸 fail（`wf gate 8.5 --result fail` 已登记），**不进第 9 步**。
- **P1 是什么**：后端运行时依赖（`05_代码/backend/pom.xml`，96 条 runtime 依赖，打进 fat jar）OSV 命中 123 条 —— **CRITICAL 14 / HIGH 42** / MODERATE 52 / LOW 15。大头：tomcat-embed-core 10.1.30（8C/16H）、spring-webmvc 6.1.13（2C/3H，修复版本只列 Spring 7.0.9）、netty-handler 4.1.113.Final（1C/4H）、spring-boot-actuator-autoconfigure / spring-boot-autoconfigure 3.2.10（各 1C）、jackson-databind 2.15.4（5H）、amqp-client 5.19.0（4H）。
- **为什么没自动修**：本轮做了 10 分钟可行性试探（只改 pom → `mvn compile`），Boot 4.2.1 报 **92 条编译错误**：Jackson 2→3（`com.fasterxml.jackson.databind` 在 Boot 4 默认不存在，8 个源文件直用）、AMQP 4 包路径（`@EnableRabbit`）、MyBatis-Plus Boot4 starter 分页插件 API。属跨 8+ 文件大版本迁移 + 全量回归，不是自动轮能擅自做的；**pom 已还原 Boot 3.2.10，`mvn -o package` 重建成功（jar 49,382,281 B），产品代码 0 改动**。
- **其余全部 P2/P3 / 误报**：Q-018（既有，8.5 实测复核：actuator/metrics/info、v3/api-docs、swagger-ui、/files/assets 无 token 200，CORS/WS origin 回显）、Q-027（QA 测试工具链 pillow 10.4.0 / pytest 8.3.3 / pillow 13.0.0 未修复 CVE）、Q-028（演示默认口令 iot_bridge_pwd/root、AUTH_MOCK_LOGIN=true、固定 admin openid）、Q-029（text/plain 打 @RequestBody → 500/5002）、Q-030（缺安全头、WS token 走 query、登录无限流）；Q-010 误报 6 条不计。
- **渗透实测**：88 用例（真实 HTTP 打 8098）→ PASS 67 / INFO 19 / SKIP 2 / **FAIL 0**：未授权 11 接口全 401、水平/垂直越权全 403/1003、SQL 注入 8 向量无 500、上传/固件/路径穿越全拦、WS 假 token 拒握手。
- **证据/产物**：`08.5_安全扫描/docs/安全扫描报告.md`、`08.5_安全扫描/docs/安全扫描问题清单.md`、`08.5_安全扫描/evidence/`（osv_maven.json、osv_high_summary.txt、pentest_result.json、secrets_scan.log、env_diff.txt、pip_audit_*.json、osv_pypi_env.json、logs/boot4_spike_compile.log 等）、探针脚本 `08.5_安全扫描/scripts/`（osv_scan.py / summarize_osv.py / env_diff.py / osv_pypi_env.py / pentest.py / diag_probe.py）；顺手修 `.env.example` 漏项 `JMETER_BAT`（唯一源码改动）。
- **需要你回一句话**（见「当前卡点」）：方案 A 升 Spring Boot 4.2.1 迁移 / 方案 B 仅拉补丁版（清不干净）/ 方案 C 具名豁免 P1。
- **收尾**：测试库 reset RESET_OK；后端 pid 96688 已停；4 容器 `docker compose stop`；`W:` 映射已撤；auto_cleanup + auto_round end 已执行。
"""
new_recover = [
    "- **当前在**：**第 8.5 步安全扫描已跑完 → 安全闸 fail（P1=1 · Q-026 open）→ 卡在人工卡点：等用户拍板升级 or 豁免**；不得进第 9 步 —— 2026-12-27 夜间05 轮（07:15 起）",
    "- **一句话现场**：五项动作全落盘：密钥扫描 6 命中全为 Q-010 误报 + SAST 0；后端运行时依赖 OSV 123 命中（CRITICAL 14 / HIGH 42 → P1 Q-026 open）；QA/探针 Python 依赖过期（Q-027 P2）；`.env.example` 补 `JMETER_BAT` 后漏 0；AI 32 条读码清单＋88 例真实 HTTP 渗透 0 FAIL（67 PASS/19 INFO/2 SKIP）；P2/P3：Q-018 复核、Q-028、Q-029、Q-030；Boot 4.2.1 试探 92 编译错误已回退（pom 回 Boot 3.2.10 + 离线重建 jar ok，产品代码 0 改动）；`wf gate 8.5 fail`、`_失败日志.md` 1 行、库已 reset、后端/容器已停",
    "- **下一步动作**：**等用户拍板 Q-026**：A) 回第 5 步升 Spring Boot 4.2.1 + springdoc 3.3.1 + mybatis-plus-spring-boot4-starter 3.5.19（Jackson 3 / AMQP 4 迁移，8+ 文件，0.5–1.5 天）→ 复扫至 CRITICAL/HIGH=0 → 8.5 复测 pass → 进第 9 步；B) 仅拉 Boot 3.5.x 补丁（spring-webmvc 2C、spring-beans 1H 清不掉，仍不过）；C) 用户具名豁免 P1 转 deferred 后放行第 9 步。详细修复方案见 `08.5_安全扫描/docs/安全扫描问题清单.md`",
]
t[15] = new_recover[0]
t[16] = new_recover[1]
t[17] = new_recover[2]
t[26] = "- 当前阶段：**第 8.5 步 · 安全扫描（已扫完，安全闸 fail，卡在用户拍板 Q-026）** —— 已完成 1–8；下一步：按 `08.5_安全扫描/docs/安全扫描问题清单.md` 选方案 A/B/C，选 A 则回第 5 步迁移 Boot 4 后复扫"

t[58] = "| 8.5 | 安全扫描 | 卡在人工 | `08.5_安全扫描/docs/安全扫描报告.md` + `docs/安全扫描问题清单.md` + `evidence/` + `scripts/` | 2026-12-27 | 🤖 自动闸 **fail**：P0=0；**P1=1（Q-026 open：后端运行时依赖 CRITICAL 14/HIGH 42，Boot 3.2.10 依赖树）**；渗透 88 例 0 FAIL；Q-027/Q-028 P2 + Q-029/Q-030 P3 deferred、Q-018 复核；Q-010 误报豁免；`.env.example` 补 JMETER_BAT；「主流程已通」不再等用户；下一步需用户选 A/B/C（见当前卡点） |"
t[75] = "- 累计失败记录数：4（2026-12-25 第 5.5 步 评审打回 ×2 行 + 第 6 步 env-coverage ×1 行 + 2026-12-27 第 8.5 步 安全闸 P1 拦截 ×1 行，见 `_失败日志.md`）"

t[93] = """- 🔴 **第 8.5 步安全闸 fail：P1 = 1（Q-026 open，后端运行时依赖高危 CVE）→ 需用户拍板（回一句话即可）**
  - **到哪了**：五项扫描全部落盘（报告 `08.5_安全扫描/docs/安全扫描报告.md`、问题清单 `安全扫描问题清单.md`）；P0=0，P1=1（Q-026）；其余 P2/P3 已入台账；`wf gate 8.5 --result fail`；不进第 9 步。
  - **要你做什么（三选一，回一句就行）**：
    - 回「**按 A 修**」：回第 5 步把后端迁到 Spring Boot 4.2.1（连带 springdoc 3.3.1、mybatis-plus Boot4 starter 3.5.19、Jackson 2→3、AMQP 4 包路径，约 8+ 文件 + 全量回归 + 复扫 OSV），约 0.5–1.5 天；
    - 回「**按 C 豁免**」：具名认可「演示项目、依赖高危已披露」口径，Q-026 转 deferred 后放行第 9 步（默认红线是 P0/P1 清零，需你明确说）；
    - 回「**按 B 修**」：只拉 Boot 3.5.x + 覆盖 tomcat/jackson/amqp/netty/micrometer 补丁 —— 提前说清：spring-webmvc 2C/3H、spring-beans 1H 修不掉，P1 仍不过闸。
  - **上轮两条仍待你顺手回**：① 本机内存紧张，建议关不用的应用释放 ≥2GB；② 是否同意改 `scripts/auto_watchdog.py::kill_workflow_procs()` 只杀本轮记录 PID（目前按 cmdline 通配杀）。"""

t.insert(5, top_block + "")
# 变更日志：插在最早的位置之后（行号已因上面插入 +1 调整；重新定位）
idx = None
for i, l in enumerate(t):
    if l.startswith("| 2026-12-27 | 自动推进轮（夜间05 续轮"):
        idx = i
        break
assert idx is not None
newlog = "| 2026-12-27 | 自动推进轮（夜间05，07:15 起）：第 8.5 步「安全扫描与渗透检查」五项全部落盘 → **安全闸 fail（P0=0，P1=1 Q-026 open）→ 停人等用户拍板，不进第 9 步** | ① 密钥扫描 6 命中全为 Q-010 误报 + SAST 0；② 后端 Maven 96 依赖 OSV 123 命中（CRITICAL 14/HIGH 42）→ Q-026 P1 open；QA/探针 Python 依赖过期 → Q-027 P2；npm 零依赖不适用；③ `.env.example` 漏 JMETER_BAT 已补 + env_diff 跳过 .template → 漏 0；④ AI 读码 32 条；⑤ 渗透 88 例 0 FAIL（真实 HTTP 打 8098，67 PASS/19 INFO/2 SKIP）；P2/P3：Q-018 复核、Q-028、Q-029、Q-030；Boot 4.2.1 编译试探 92 错已回退（pom 还原 + mvn -o package ok，产品代码 0 改动）；`wf gate 8.5 fail` + `_失败日志.md` +1 + `run_log` +1；reset RESET_OK / 停后端 / 停 4 容器 / auto_cleanup / auto_round end |"
t.insert(idx + 1, newlog)

io.open(p, "w", encoding="utf-8", newline="\n").write("\n".join(t))
print("status updated", len(t))