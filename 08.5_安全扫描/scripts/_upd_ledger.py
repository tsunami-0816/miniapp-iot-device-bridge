# -*- coding: utf-8 -*-
import io, sys

ledger = r"W:\projects\miniapp-iot-device-bridge\_问题台账.md"
s = io.open(ledger, encoding="utf-8").read()
orig = s

# 1) 主表新增 Q-026..Q-030（插在 Q-025 行之后）
anchor = "| Q-025 | P2 | 8 | 第 8 步 L2 全量测试发现：`POST /api/assets` 未带 multipart 文件字段（非 multipart 请求）时，Spring 抛 `MultipartException: Current request is not a multipart request` 未被 GlobalExceptionHandler 映射，返回 HTTP 500 / 业务码 5002「服务内部错误」，而非契约要求的 HTTP 400 / 1001 INVALID_PARAM | 全局异常处理未覆盖 MultipartException | deferred | 8 R1 | P2 不阻塞交付；已用 `xfail(strict=True)` 固化预期（test_asset_api.py::test_upload_missing_file_rejected），下版本在 GlobalExceptionHandler 补 `MultipartException`→400/1001 后可去掉 xfail |"
assert s.count(anchor) == 1, "anchor Q-025 count=%d" % s.count(anchor)
rows = [
    "| Q-026 | P1 | 8.5 | 后端运行时依赖存在高危 / 严重 CVE（随 fat jar 交付）：`05_代码/backend/pom.xml` 96 条 runtime 依赖经 OSV 查询命中 123 条 —— CRITICAL 13 / HIGH 42 / MODERATE 52 / LOW 15 / 未分级 1（GHSA-h3x4-894j-xpx5 补查 CVSS=CRITICAL，按严重度计 CRITICAL 14）；高危集中 tomcat-embed-core 10.1.30（8C/16H）、spring-webmvc 6.1.13（2C/3H）、netty-handler 4.1.113.Final（1C/4H）、spring-boot-actuator-autoconfigure & spring-boot-autoconfigure 3.2.10（各 1C）、jackson-databind 2.15.4（5H）、amqp-client 5.19.0（4H）、jackson-core 2.15.4（2H）、netty-codec 4.1.113.Final（2H）、spring-boot / spring-beans / spring-core / spring-expression / spring-boot-starter-actuator / micrometer-core（各 1H）；`spring-webmvc` 2C/3H、`spring-beans` 1H 的修复版本只列 Spring Framework 7.0.9（Boot 4 线） | 依赖版本过期（大版本落后） | open | 8.5 R1 | **阻断第 9 步**；回第 5 步升 Spring Boot 4.2.1 + springdoc 3.3.1 + mybatis-plus-spring-boot4-starter 3.5.19（已做 compile 试探：92 条编译错误，涉 Jackson 2→3 / AMQP 4 / MyBatis-Plus 分页插件，pom 已还原 Boot 3.2.10 并重建 jar）后复跑 `osv_scan.py` 至 CRITICAL/HIGH=0；或由用户具名拍板其他口径（详见 08.5_安全扫描/docs/安全扫描问题清单.md） |",
    "| Q-027 | P2 | 8.5 | QA 测试工具链（不随产品交付）依赖过期：`08_测试/qa-automation/requirements.txt` 20 包 pip-audit 仅 pillow 13.0.0 命中 CVE-2026-137940（GHSA-rr9w-vmjp-9cg9，无修复版本）；本机环境 OSV：pillow 10.4.0（CRITICAL 4 / HIGH 数十，可升 ≥13.0.0）、pytest 8.3.3（GHSA-6w46-j5rx-g56g MODERATE，fix 9.0.3）；设计探针清单 `02_架构设计/_deps/requirements.txt` requests 2.32.3→2.33.0、pytest 8.3.3→9.0.3 | 依赖版本过期（dev-only） | deferred | 8.5 R1 | 仅本机测试工具链，不阻断；QA 机器升级 Pillow ≥13.0.0（13.0.0 仍有 1 条未修复 CVE，按需关注上游）+ pytest 9.0.3 |",
    "| Q-028 | P2 | 8.5 | 演示默认值偏弱：docker-compose.yml / application.yml 默认口令 `iot_bridge_pwd` / `iot_bridge_root` 明文默认；`AUTH_MOCK_LOGIN` 默认 true（任意 code 可换 token，含 admin）；`ADMIN_OPENIDS` 默认固定 `mock_openid_38811c92`；`07_联调/scripts/reset_test_data.py` 硬编码 MySQL root 口令 | 演示默认配置未收敛 | deferred | 8.5 R1 | 上线前：`.env` 强口令、AUTH_MOCK_LOGIN=false + 真实 code2session、ADMIN_OPENIDS 换真实管理员、reset 脚本读 env |",
    "| Q-029 | P3 | 8.5 | 渗透实测：`text/plain` 打 `@RequestBody` 接口返回 HTTP 500 / 5002（`HttpMediaTypeNotSupportedException` 未在 GlobalExceptionHandler 映射，应 415/400），无堆栈泄露 | 全局异常处理未覆盖 HttpMediaTypeNotSupportedException（同 Q-025 家族） | deferred | 8.5 R1 | 下版本 GlobalExceptionHandler 补映射 → 415/1001 |",
    "| Q-030 | P3 | 8.5 | 缺安全响应头（无 X-Content-Type-Options / X-Frame-Options / CSP / HSTS）；WS 鉴权 token 走 query string；登录接口无速率限制 | 安全加固项 | deferred | 8.5 R1 | 生产收敛项：加安全头过滤器、WS 改 Sec-WebSocket-Protocol 或一次性 ticket、登录限流 |",
]
s = s.replace(anchor, anchor + "\n" + "\n".join(rows), 1)

# 2) 轮次日志：在「| 9 | R1 | retry | | | | |」前插 8.5 行
anchor2 = "| 9 | R1 | retry | | | | |"
assert s.count(anchor2) == 1, "anchor2 count=%d" % s.count(anchor2)
row85 = "| 8.5 | R1 | human | 1 | 1 | 0（仅补 `05_代码/.env.example` 漏项 JMETER_BAT + env_diff.py 跳过 .template；产品代码/pom 未改，Boot 4.2.1 试探已回退） | 不收敛（P1=1 Q-026 open，停人等拍板，回第 5 步） |"
s = s.replace(anchor2, row85 + "\n" + anchor2, 1)

# 3) 遗留表：Q-018 去向补复核注；追加 Q-027..Q-030
a3 = "| Q-018 | P2 | 5.5 | 未鉴权面 actuator/files/swagger + CORS/WS origin `*`（I-07） | 第 8.5 步/生产收敛 |"
assert s.count(a3) == 1, "anchor3 count=%d" % s.count(a3)
s = s.replace(a3, "| Q-018 | P2 | 5.5 | 未鉴权面 actuator/files/swagger + CORS/WS origin `*`（I-07） | 第 8.5 步已实测复核仍开放（08.5 报告 A14–A19/H6/H7/J1/J2）：生产收敛 |", 1)

a4 = "| Q-025 | P2 | 8 | `POST /api/assets` 非 multipart 请求返回 500/5002 而非 400/1001（MultipartException 未映射） | 下版本 GlobalExceptionHandler 补映射后移除 xfail |"
assert s.count(a4) == 1, "anchor4 count=%d" % s.count(a4)
tail = "\n".join([
    a4,
    "| Q-027 | P2 | 8.5 | QA 测试工具链依赖过期（pillow 10.4.0 / pytest 8.3.3，pip-audit：pillow 13.0.0 1 条未修复 CVE-2026-137940），不随产品交付 | 测试机升级（deferred） |",
    "| Q-028 | P2 | 8.5 | 演示默认弱口令（iot_bridge_pwd / iot_bridge_root）、AUTH_MOCK_LOGIN=true、固定 admin openid、reset 脚本硬编码口令 | 上线前改默认（deferred） |",
    "| Q-029 | P3 | 8.5 | text/plain 打 @RequestBody 返回 500/5002（HttpMediaTypeNotSupportedException 未映射，同 Q-025 家族） | 下版本补映射（deferred） |",
    "| Q-030 | P3 | 8.5 | 缺安全响应头、WS token 走 query、登录无限流 | 生产收敛（deferred） |",
])
s = s.replace(a4, tail, 1)

assert s != orig
io.open(ledger, "w", encoding="utf-8", newline="\n").write(s)
print("ledger updated, len", len(s))