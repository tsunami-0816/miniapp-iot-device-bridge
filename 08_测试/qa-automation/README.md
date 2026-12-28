# qa-automation · miniapp-iot-device-bridge 第 8 步全量测试

四层自动化测试工程（Python 3.11 + pytest），直连真实后端 `8098` 与真实中间件（MySQL 3310 / Redis 6381 / RabbitMQ 5674+15674 / Mosquitto 1883）。

## 目录结构

```
qa-automation/
├── config/config.yaml              # 测试配置（密码用 ${ENV:-默认} 占位，不写死明文）
├── common/
│   ├── config_loader.py            # 读取 YAML + 解析 ${ENV:-default}
│   ├── request_util.py             # ApiClient：自动带 Authorization: Bearer、统一计时/日志、支持 files 上传
│   ├── assert_util.py              # 统一信封断言：assert_ok / assert_fail（HTTP+业务码双断言）/ assert_page
│   └── data_util.py                # 内存生成 PNG/JPG、确定性固件字节、wait_until 终态轮询
├── api/                            # 接口封装：auth / device / command / asset / ota
├── testcases/
│   ├── conftest.py                 # fixtures：各角色 token、mysql/redis 直连、L4 sim（真实 SimDevice）
│   ├── l1_unit/                    # L1 单元测试（20 条）：复用产品 05_代码/simulator/test_sim_device.py 纯逻辑
│   ├── l2_api/                     # L2 接口测试（93 条）：auth/health、device、command、asset、ota
│   ├── l3_integration/             # L3 中间件集成（13 条）：真实 MySQL/Redis/RabbitMQ/MQTT
│   └── l4_e2e/                     # L4 端到端（6 条）：SimDevice 真实 MQTT + WS + 后端全链路
├── perf_test.py                    # 自研压测：并发 10/20/50 × 10s，读接口（devices 列表、ota latest）
├── jmeter/read_perf.jmx            # JMeter 交叉压测计划（线程数/时长/token/路径均可 -J 传入）
├── jmeter/run_jmeter.py            # 调本机 D:\tools\jmeter 跑交叉压测并解析 JTL
├── pytest.ini                      # testpaths + markers + --alluredir
└── requirements.txt
```

## 一键运行

```powershell
# 前置：4 个中间件容器 healthy + 后端 8098 UP（05_代码 下 java -jar backend/target/device-bridge-service.jar）
cd 08_测试\qa-automation
py -3.11 -m pip install -r requirements.txt
py -3.11 -m pytest                      # 全量 132 条（pytest.ini 已配 --alluredir=reports/allure-results）
py -3.11 -m pytest testcases/l1_unit     # 只跑某一层
py -3.11 -m pytest --collect-only -q     # 仅收集（CI 门禁用）
```

运行后生成 Allure 报告：

```powershell
& 'D:\tools\allure-2.27.0\bin\allure.bat' generate reports/allure-results -o reports/html --clean
# 打开 reports/html/index.html
```

压测：

```powershell
py -3.11 perf_test.py                    # Python 自研：全部级别约 60s
py -3.11 jmeter\run_jmeter.py            # JMeter 交叉（本机 D:\tools\jmeter）
```

## 分层与用例分布

| 层 | 文件 | 条数 | 覆盖 |
|---|---|---|---|
| L1 单元 | `l1_unit/test_sim_device_unit.py` | 20 | 设备模拟器纯逻辑（状态机/签名/OTA 分片/故障注入辅助） |
| L2 接口 | `l2_api/*.py` | 93 | 每个核心接口按「正向 / 反向 / 边界 / 未授权·越权」四象限；统一信封/分页/幂等/错误码 |
| L3 集成 | `l3_integration/test_middleware_l3.py` | 13 | MySQL 9 表/索引/事务回滚/凭证哈希不落明文/软删；Redis token TTL、nonce/配网键；RabbitMQ 重试队列 TTL+DLX 拓扑、AMQP 收发；MQTT 收发 |
| L4 端到端 | `l4_e2e/test_e2e_mainflow.py` | 6 | WS 快照 + 24 次 state 推送 P95≤300ms（C03）；param 指令 ACK；同 messageId 5 发只 1 条 acked（C04）；素材 ACK 后才切 currentAssetId；OTA 1024B×200 片 100% 成功（C06）；断线重连快照不丢 |

> 层占比说明：按**场景覆盖权重**近似 L1 纯逻辑 50%（20 条复用产品单测）、L2 接口 30%、L3 集成 10%、L4 端到端 10%；L2 包含大量 `@pytest.mark.parametrize` 边界参数化，所以**条数**占比偏高，不代表场景权重。

## 已知问题与降级说明（如实记录）

1. **L3 未使用 Testcontainers**：本机未安装 `testcontainers`，降级为直连 `05_代码/docker-compose.yml` 已拉起的 4 个真实中间件容器（MySQL/Redis/RabbitMQ/Mosquitto），验证数据一致性、缓存 TTL、队列拓扑与收发行为；隔离性由「用例自造数据自清理 + 全量后跑 07.5 重置脚本」兜底。
2. **已知 P2 缺陷 Q-025**：`POST /api/assets` 非 multipart 请求返回 HTTP 500/5002（`MultipartException` 未被全局异常处理映射），用例 `test_upload_missing_file_rejected` 用 `xfail(strict=True)` 固化预期，修复后移除标记即可转绿。
3. **环境工具**：Allure CLI 2.27.0 位于 `D:\tools\allure-2.27.0\bin\allure.bat`（未加入 PATH）；JMeter 位于 `D:\tools\jmeter\bin\jmeter.bat`；Python 额外安装了 `pika`（RabbitMQ AMQP 客户端）。
4. **压测口径**：自研脚本与 JMeter 均在本机回环（127.0.0.1）执行，客户端与服务端共享 CPU/内存（本机 ~3GB 可用），测得数字用于相对比较（并发拐点/瓶颈定位），不等同生产容量。结果见 `08_测试/qa-automation/perf-report.md`。