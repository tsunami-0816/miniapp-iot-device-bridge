# 性能压测报告（perf-report · 第 8 步全量测试）

> 项目：miniapp-iot-device-bridge（小程序智能屏 + 后端 bridge）
> 时间：2026-12-27 06:27–06:32（夜间05 轮）
> 被测：`http://127.0.0.1:8098`，后端 `device-bridge-service.jar`，JVM `-Xms64m -Xmx224m -XX:MaxMetaspaceSize=160m -XX:+UseSerialGC`（低内存演示参数）
> 中间件：真实 compose 4 容器（iot-bridge-mysql 3310 / iot-bridge-redis 6381 / iot-bridge-rabbitmq 5674 / iot-bridge-mosquitto 1883）
> 压测机：与服务端**同机同回环**（Windows 11 16GB，本轮可用内存约 0.76–1.0GB）

## 1. 口径

| 项 | 值 |
|---|---|
| 并发级 | 10 / 20 / 50 线程（JMeter）/ 并发（Python 线程） |
| 每级时长 | 10 s（循环请求，不设思考时间） |
| 被测接口（1–2 个核心读接口） | ① `devices_list` = `GET /api/devices?page=1&size=10`（管理员 token） ② `ota_latest` = `GET /api/ota/versions/latest?sn=device-001&currentVer=0.0.0` |
| 主压测工具 | `qa-automation/perf_test.py`（Python 3.11 + requests + threading，自记请求数/延迟分位）→ `08_测试/evidence/perf/perf_result.json` |
| 交叉验证工具 | Apache JMeter 5.6.3（`qa-automation/jmeter/read_perf.jmx` + `run_jmeter.py`，HTTP GET + Bearer，JTL 解析）→ `08_测试/evidence/jmeter/jmeter_summary.json` |
| 指标 | 请求数、TPS、平均 RT、P50/P95/P99/max、错误率（非 HTTP 200 或连接失败计错） |

## 2. 主压测（Python perf_test.py）

| 接口 | 并发 | 请求数 | TPS | avg (ms) | P50 (ms) | P95 (ms) | P99 (ms) | max (ms) | 错误率 |
|---|---|---|---|---|---|---|---|---|---|
| devices_list | 10 | 10187 | 1018.1 | 9.78 | 9.29 | 14.83 | 19.02 | 37.74 | 0.0% |
| devices_list | 20 | 11531 | **1152.0** | 17.29 | 15.58 | 32.38 | 42.45 | 88.55 | 0.0% |
| devices_list | 50 | 9947 | 991.8 | 50.08 | 44.27 | 107.91 | 142.56 | 233.48 | 0.0% |
| ota_latest | 10 | 12266 | **1226.0** | 8.13 | 7.37 | 14.74 | 19.08 | 30.04 | 0.0% |
| ota_latest | 20 | 9630 | 961.7 | 20.72 | 18.61 | 42.08 | 55.30 | 88.01 | 0.0% |
| ota_latest | 50 | 8515 | 848.5 | 58.54 | 52.85 | 118.49 | 157.80 | 250.78 | 0.0% |

**拐点（Python 口径）**
- `devices_list`：10→20 并发 TPS 1018→1152（+13%），avg 9.8→17.3ms；20→50 并发 TPS 反降 1152→992（−14%），avg 17.3→50.1ms（×2.9）、P95 32.4→107.9ms（×3.3）→ **拐点 = 20 并发（≈1150 TPS）**。
- `ota_latest`：10 并发已达 1226 TPS；20 并发 TPS 降到 962 且 P95 14.7→42.1ms → **拐点 = 10~20 并发之间（≈1200 TPS）**。
- 全档错误率 0.0%（13 万+ 请求 0 失败），无超时/5xx，服务稳定。

## 3. 交叉验证（JMeter 5.6.3，同口径同样两接口）

JMeter 以 `-Xms64m -Xmx192m` 运行（覆盖 jmeter.bat 默认 1g 堆），每级 10 s，JTL 逐样本解析。

| 接口 | 并发 | 请求数 | TPS | avg (ms) | P50 (ms) | P95 (ms) | P99 (ms) | max (ms) | 错误率 |
|---|---|---|---|---|---|---|---|---|---|
| devices_list | 10 | 14303 | 723.4 | 6.56 | 6 | 9 | 11 | 71 | 0.0% |
| devices_list | 20 | 22263 | 1120.7 | 8.46 | 8 | 11 | 14 | 62 | 0.0% |
| devices_list | 50 | 26073 | **1313.6** | 18.16 | 18 | 25 | 29 | 75 | 0.0% |
| ota_latest | 10 | 23605 | 1186.6 | 3.96 | 4 | 6 | 7 | 50 | 0.0% |
| ota_latest | 20 | 34691 | **1746.2** | 5.41 | 5 | 9 | 11 | 56 | 0.0% |
| ota_latest | 50 | 33888 | 1702.6 | 13.97 | 13 | 27 | 37 | 100 | 0.0% |

**拐点（JMeter 口径）**
- `devices_list`：TPS 随并发继续抬升 723→1121→1314，50 并发 avg 仍只有 18.2ms、P95 25ms → **50 并发内未见明显拐点**（未饱和），按斜率外推饱和点在 50 并发以上。
- `ota_latest`：20 并发到峰值 1746 TPS（P95 9ms），50 并发 TPS 1703 持平、P95 27ms → **拐点 ≈ 20 并发（饱和吞吐 ≈ 1700 TPS）**。
- 错误率 0.0%，与 Python 口径一致。

## 4. 两种工具交叉对照结论

| 维度 | Python requests+threads | JMeter(Java) | 结论 |
|---|---|---|---|
| 错误率 | 0.0%（全档） | 0.0%（全档） | 服务端在 10/20/50 并发下均稳定、无错误 |
| 50 并发 devices_list | TPS 992、P95 107.9ms | TPS 1314、P95 25ms | Python 侧 50 并发明显「客户端先饱和」（GIL + 每请求封装/计时开销 + 同机 CPU 竞争），把服务端延迟放大了约 4 倍 |
| 峰值 TPS | 1152（devices）/1226（ota） | 1314（devices，仍在上升）/1746（ota） | 服务端真实吞吐 ≥ 1.3k–1.7k TPS（同机回环、224m 堆的保守下限） |
| ota_latest 饱和点 | 10~20 并发 ≈1200 TPS | 20 并发 ≈1750 TPS | 两者都指向「20 并发左右出现平台」，量级差异来自客户端效率 |

**判定**：Python 口径看到的「20→50 TPS 下降 + 延迟 ×3」不是服务端退化，而是同机压测客户端在 50 线程下的调度/GIL/内存压力先到顶；JMeter 交叉验证下服务端 50 并发仍保持 25~27ms 的 P95 与 ~0 错误。容量口径以 JMeter 为准，Python 口径用来做相对趋势与回归基线。

## 5. 瓶颈分析

1. **压测客户端与服务端同机**（首要干扰项）：本轮本机可用内存只有 0.76–1.0GB（看门狗 92% 阈值附近），Python 50 线程 + requests 对象分配与 GC、JVM、4 容器、系统其他进程抢同一份 CPU/内存；这是 Python 侧 50 并发 TPS 回落的直接原因。
2. **数据库连接池是服务端第一约束**：`application.yml` 的 HikariCP `maximum-pool-size: 8`、`connection-timeout: 5000`。每个读请求一条 SQL（设备列表分页 / 版本查询 + 灰度判断），8 条连接已足够撑 ~1200–1700 TPS（每请求 DB 占用 <5ms），到 50 并发时连接池排队开始成为 P95 抬升的一部分（JMeter 侧 18→25ms 的主要来源）。
3. **Tomcat 线程池未显式配置**：走 Spring Boot 默认（max-threads 200、accept-count 100），50 并发远未触顶，不是当前瓶颈；但高并发时默认值缺乏观测与上限保护。
4. **JVM 堆只有 224MB（SerialGC）**：本轮因本机内存紧张刻意压低（正常演示 384m）。压测期间未 OOM/未 Full GC 卡顿（P99 ≤ 160ms），但对象分配密集时 SerialGC 停顿会放大尾延迟。
5. **数据量太小掩盖了查询瓶颈**：库里只有 3 设备 / 3 版本 / 2 素材，分页查询几乎全在 InnoDB buffer pool 命中；数据量上来后无索引/回表问题才会暴露（`05_代码/docs/performance_index_explain.md` 已有慢查询优化 ≥50% 证据 C08）。

## 6. 调优建议（按收益/成本排序，本轮不改进产品代码——无 P0/P1 性能缺陷）

| # | 建议 | 预期收益 | 代价/风险 |
|---|---|---|---|
| 1 | 压测客户端与服务端分机部署，或至少错开 CPU 核绑定；正式容量数据用 JMeter 独立机跑 | 去掉同机干扰，Python 口径 50 并发回落应消失 | 仅测试环境调整 |
| 2 | `spring.datasource.hikari.maximum-pool-size` 8 → 16（配合 `connection-timeout` 3000ms 与监控 HikariCP pending/active），前提是 MySQL `max_connections` 放宽（默认 151，8→16 完全够） | 读接口 50+ 并发 P95 可再降 20–40% | 每连接内存开销小；需回归一轮连接池耗尽场景 |
| 3 | 对低频变的只读数据（版本列表/latest 灰度结果、设备列表首屏）加 Redis 短 TTL 缓存（1–5s）或在发布版本/绑定设备时主动失效 | 热点读 TPS 可翻倍、DB 连接池压力减半 | 需要失效策略，避免灰度发布后缓存不一致（可只缓存版本元数据） |
| 4 | 显式配置 `server.tomcat.threads.max`（如 200）、`accept-count`（如 200）并接 Micrometer/Actuator 暴露指标 | 有上限可观测，防突发打爆 | 低 |
| 5 | 生产部署 JVM `-Xms/-Xmx` 512m–1g + G1GC；演示/压测不要长期用 224m SerialGC 下结论 | 降低尾延迟、消除 GC 放大 | 需要生产内存预算；低内存演示机保持现状 |
| 6 | 压测数据量扩到千级设备/百级版本后重跑（JMeter 口径），验证分页 SQL 与灰度查询在高基数下仍满足 P95 ≤ 50ms | 把容量结论从「小库回环」升级到「接近生产形态」 | 需准备造数脚本（属于后续迭代轮 I2 的测试资产） |

## 7. 证据与复现命令

```powershell
# 前置：4 容器 healthy + 后端 8098 UP；建议先复位测试库
cd 05_代码; py -3.11 -X utf8 ..\07_联调\scripts\reset_test_data.py
cd ..\08_测试\qa-automation
py -3.11 -X utf8 perf_test.py              # → ..\evidence\perf\perf_result.json (+ perf_run.log)
py -3.11 -X utf8 jmeter\run_jmeter.py      # → ..\evidence\jmeter\jmeter_summary.json (+ *.jtl / *.log)
```

- `08_测试/evidence/perf/perf_result.json`、`perf_run.log`
- `08_测试/evidence/jmeter/jmeter_summary.json`、`jmeter_run.log`、`devices_list_c{10,20,50}.jtl`、`ota_latest_c{10,20,50}.jtl`
- 压测脚本：`qa-automation/perf_test.py`、`qa-automation/jmeter/read_perf.jmx`、`qa-automation/jmeter/run_jmeter.py`

## 8. 局限声明（如实）

- 同机回环 + 10 秒/级短样本 + 演示小库（3 设备/3 版本/2 素材）+ 224m 小堆，结论只能用于**相对拐点与回归基线**，不能当作生产容量承诺。
- 06:27–06:32 期间本机内存占用 92–95%，看门狗于 06:30:02 强收了一次轮锁（不影响已启动的 java / JMeter 进程，汇总数字均来自完整跑完的 6 档 × 10 s）；内存压力可能让延迟略偏高，属于保守估计。
- JMeter 首跑（06:27）曾因 JMX 用 `${__P(threads,10)}` 填 intProp 报 `NumberFormatException` 且 `-Jpath` 带 `&` 被 cmd 截断而失败；已改为烘焙字面量到临时 JMX + `HEAP` 环境变量压到 192m 堆后重跑成功（上述数字均来自修正后 06:31:52 的完整运行），修复过程写在 `run_jmeter.py::bake_jmx` 注释里。