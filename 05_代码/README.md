# miniapp-iot-device-bridge · 05_代码 运行说明（5A 后端）

微信小程序 + IoT 智能屏设备桥接服务：小程序侧管理设备/下发参数与素材/OTA 升级，设备侧通过 MQTT 上下行，小程序侧通过 WebSocket 实时看状态。
当前 5A 已落地 **后端服务 + 模拟设备 + 联调脚本 + 文档 + 单元测试**；小程序前端（`05_代码/frontend`）属 5B。

## 0. 架构图

```mermaid
flowchart LR
  MP[小程序 5B<br/>登录/设备/素材/OTA] -- REST /api/* Bearer<br/>WS /ws/device?token --> API[iot-bridge-api<br/>Spring Boot 8098]
  SIM[模拟设备 sim_device.py<br/>MQTT 上行 online/heartbeat/state/cmd_ack/ota_ack<br/>HTTP 设备签名配网] -- HTTP /api/devices/provision --> API
  API -- down/provision·cmd·ota_chunk·ota_verify·ota_rollback<br/>QoS1 --> MQ[MQTT Mosquitto 1883]
  MQ -- up/+ --> API
  API <--> DB[(MySQL 8.0:3310<br/>9 表)]
  API <--> RD[(Redis 7:6381 db0<br/>token/在线/provision/指令幂等/OTA 锁与进度)]
  API --> RMQ[[RabbitMQ 5674<br/>iot.cmd.retry TTL30s → DLX → iot.cmd.dlq]]
  API -- 文件 --> FS[(data/assets · data/firmware · data/logs)]
```

数据流一句话：小程序/模拟设备 → API（鉴权→校验→落库→发 MQTT）→ 设备 ACK → WS 实时推给小程序；指令超时走 RabbitMQ 延迟重试与死信；OTA 分片逐片 ACK、校验失败回滚保留旧固件。

## 1. 组件与端口（已登记 `WORKFLOW_端口分配表.md`）

| 组件 | 容器/进程 | 端口 | 凭据（本机演示默认） |
|---|---|---|---|
| API（Spring Boot） | 本地 `java -jar` 或 `iot-bridge-api` 容器 | 8098 | — |
| MySQL 8.0 | `iot-bridge-mysql` | 3310→3306 | root `iot_bridge_root` / 应用 `iot` / `iot_bridge_pwd` / 库 `miniapp_iot` |
| Redis 7 | `iot-bridge-redis` | 6381→6379 | 密码 `iot_bridge_pwd`，db0 |
| RabbitMQ 3.13 | `iot-bridge-rabbitmq` | 5674→5672 / 管理 15674→15672 | `iot` / `iot_bridge_pwd` |
| Mosquitto 2.0 | `iot-bridge-mosquitto` | 1883 | 匿名（仅本机回环） |

## 2. 快速开始

```powershell
cd D:\lg\project\工作流测试\projects\miniapp-iot-device-bridge\05_代码

# ① 起中间件（4 容器，healthcheck 就绪约 30s）
docker compose up -d iot-bridge-mysql iot-bridge-redis iot-bridge-rabbitmq iot-bridge-mosquitto

# ② 首次/重建库后初始化表与 seed 设备（9 表 + device-001/002/003，owner=mock_openid_38811c92）
docker exec -i iot-bridge-mysql mysql -uroot -piot_bridge_root miniapp_iot < backend\sql\init.sql

# ③ 打包（JDK17；离线用 -o，首次拉 websocket 依赖需联网）
$env:JAVA_HOME='D:\java\jdk-17'
cd backend
& 'D:\Maven\apache-maven-3.9.16\bin\mvn.cmd' -o -B -DskipTests package

# ④ 启动 API（8098）
D:\java\jdk-17\bin\java.exe -Xms256m -Xmx768m -jar target\device-bridge-service.jar --server.port=8098
```

也可以整栈容器化：`docker compose up -d --build`（会把 API 也构建成 `iot-bridge-api:local`；本机内存吃紧时未验证构建，5A 联调用本地 java 进程）。

首次联调（另开一个窗口）：

```powershell
cd D:\lg\project\工作流测试\projects\miniapp-iot-device-bridge\05_代码\simulator
py -3.11 health_check.py            # 四组件健康检查，退出码 0
py -3.11 e2e_bridge.py              # 53 步端到端联调，约 60s，结果写 e2e_result.json
py -3.11 -m pytest test_sim_device.py -q
```

## 3. 环境变量

- 模板：`.env.example`（复制为 `.env` 并按需改值；真实 `.env` 不入库，`.gitignore` 已忽略）。
- 代码读取键：`APP_PORT`、`SPRING_PROFILES_ACTIVE`、`MYSQL_HOST/MYSQL_PORT/MYSQL_DB/MYSQL_USER/MYSQL_PASSWORD`、`REDIS_HOST/REDIS_PORT/REDIS_DB/REDIS_PASSWORD`、`RABBITMQ_HOST/RABBITMQ_PORT/RABBITMQ_USER/RABBITMQ_PASSWORD`、`MQTT_HOST/MQTT_PORT`、`AUTH_MOCK_LOGIN`、`ADMIN_OPENIDS`（管理员 openid 白名单，逗号分隔；仅白名单可上传 OTA 固件，否则 403/1003）、`DATA_DIR`；compose 另用 `MYSQL_ROOT_PASSWORD`。
- 联调脚本可选覆盖：`E2E_BASE`（默认 `http://127.0.0.1:8098`）、`E2E_WS`（默认 `ws://127.0.0.1:8098`）、`NO_PROXY=127.0.0.1,localhost`（避免系统代理拦 WS 握手）。
- `AUTH_MOCK_LOGIN=true` 是本地 mock 微信登录（见 §7 Mock 台账）；上线前改 `false` 并接入真实 code2session。

## 4. 目录结构

```
05_代码/
├─ backend/        Spring Boot 源码、sql/init.sql、Dockerfile、input_card.yaml
├─ simulator/      sim_device.py（模拟设备）、e2e_bridge.py、health_check.py、test_sim_device.py、e2e_result.json
├─ docs/           openapi.json、api.md、后端开发实现文档.md、performance_index_explain.md
├─ docker/         mosquitto.conf
├─ data/           运行时数据（assets/firmware/logs，gitignore，不删既有数据）
├─ docker-compose.yml / .env.example / .gitignore
└─ README.md
```

## 5. 健康检查与监控

| 方式 | 说明 |
|---|---|
| `GET /api/health` | 白名单，返回 `{status, service, version, components:{db,redis,mqtt,rabbitmq}, wsSessions, time}`；四组件全 `UP` 才 `status=UP` |
| `python simulator/health_check.py [--watch 10] [--json]` | 调 `/api/health`，逐组件打印，全 UP 退出码 0，否则 1；`--watch` 轮询，`--json` 给采集器 |
| `/actuator/health`、`/actuator/metrics`、`/actuator/info` | Spring Actuator（只暴露 health/metrics/info） |
| RabbitMQ 管理页 | http://127.0.0.1:15674 （`iot` / `iot_bridge_pwd`）看 `iot.cmd.retry`、`iot.cmd.dlq` 队列堆积 |
| 日志 | 应用控制台日志（本机 `05_代码/data/logs/app-5A.console.log`）；行内带 `traceId`，响应体同字段 |
| 关键监控点 | 容器健康（`docker ps`）、`iot.cmd.dlq` 消息数（指令最终失败量）、`health.components` 任一非 UP、WS `wsSessions` 异常归零、cmd_log/ota_task 中 `timeout/failed` 比例 |

## 6. 排障手册（Troubleshooting，6 类）

| # | 现象 | 可能原因 | 处理 |
|---|---|---|---|
| 1 | 启动报 `Communications link failure` / `Access denied for user 'iot'` | MySQL 容器未就绪，或卷已存在但没跑过 `init.sql`（表缺失） | `docker ps` 看 `iot-bridge-mysql` 是否 healthy；`docker exec -i iot-bridge-mysql mysql -uroot -piot_bridge_root miniapp_iot < backend\sql\init.sql` 重跑；确认 `.env`/默认密码一致 |
| 2 | `/api/health` 里 `redis` 或 `mqtt` DOWN | 容器未起 / 密码不一致 / Mosquitto 配置未挂载 | `docker logs iot-bridge-redis`；确认 `REDIS_PASSWORD` 与 `--requirepass` 一致；`docker restart iot-bridge-mosquitto`；`docker/mosquitto.conf` 需允许匿名 + 1883 监听 |
| 3 | 接口返回 `401` / `{"code":1002}` | 未带 `Authorization: Bearer <token>` 或 token 过期（7 天） | 先 `POST /api/auth/login {"code":"dev001"}` 取 token；确认 `AuthInterceptor` 白名单外均需 token |
| 4 | 配网返回 `2002 DEVICE_CRED_INVALID` | 签名算法不一致 / 时间戳偏差 >5 分钟 / 用了 secret 明文当 key | key 用 `SHA-256_HEX(secret)`，签 `HMAC-SHA256(key, sn+timestamp+nonce)`；校准系统时间；确认凭证签发后 30s 内完成配网（Redis `iot:provision:{sn}`） |
| 5 | 指令一直 `pending` 或最终 `failed` | 设备离线（`2001`）；设备未订阅 `iot/dev/{sn}/down/+`；ACK 丢失导致 5s×3 重发后进 DLQ | 看 `cmd_log.status/retry_count`；RabbitMQ 管理页看 `iot.cmd.dlq`；用 `sim_device.py --sn device-001 --secret <secret>` 复现；WS 推 `cmd_result` 可判断是 ack 还是 timeout |
| 6 | OTA 任务 `failed`（`CHECKSUM_MISMATCH`）或卡住 / WS 连不上 | 固件损坏或分片乱序/丢失；设备已被其他任务占用（`1005` 锁）；WS 握手 token 失效或被系统代理拦截 | 看 `ota_task.error_msg/confirmed_chunk/retry_count`；重新上传固件算 sha256；等 300s 锁过期或 `redis-cli -p 6381 -a iot_bridge_pwd DEL iot:ota:lock:{deviceId}`；WS 用 `ws://127.0.0.1:8098/ws/device?token=` 且设 `NO_PROXY=127.0.0.1,localhost` |

补充：Maven 离线构建失败提示找不到 `spring-boot-starter-websocket` → 先在联网环境 `mvn -B -DskipTests compile` 拉一次依赖，之后 `-o` 可用。

## 7. Mock 台账（摘要，详见 `docs/后端开发实现文档.md` §7）

| 编号 | 位置 | 内容 | 替换 |
|---|---|---|---|
| M-01 | `AuthService` | 微信 code2session → `mock_openid_ + sha256(code)[:8]` | `AUTH_MOCK_LOGIN=false` + 真实接口 |
| M-02 | `simulator/sim_device.py` | 模拟智能屏（MQTT 上下行/OTA/故障注入） | 真机接入同协议 |

## 8. 测试与验证结果（5.5 定向返工后 · 2026-12-25 夜间35轮）

- JUnit5：`mvn -o -B test` → 31 passed（CryptoUtil 5 / ErrorCode 6 / Result&Paging 10 / AuthMock 4 / AuthAdmin 3 / OtaVersion 3）
- pytest：`test_sim_device.py` → 20 passed
- 端到端：`e2e_bridge.py` → 62/62 passed，65.9s（`e2e_result.json`；新增 nonce 重放 2002 / online 过滤 / 直发 asset·ota 被拒 / 非管理员上传 403 / 素材 ACK 时序 / broker 重启重连 / 配网 30s→2003）
- 前端走查：`frontend/tests/e2e_preview.py` → 15/15 passed（`frontend/evidence/e2e_result.json`）
- 冒烟：`env_preflight.py --smoke`（`/api/health`、`/v3/api-docs` 均 200）
- 安全：`security_scan_secrets.py <项目> --sast` → 0 命中
- 慢查询：`docs/performance_index_explain.md`（3 条 EXPLAIN 无全表扫描/无 filesort）

## 9. 诚实边界

- 微信登录是本地 mock；未生成真实 `.env`（用演示默认值）；`iot-bridge-api` 的 Docker 镜像未实际构建（本机内存紧张，用本地 java 进程跑通 8098）；BLE 配网与小程序前端属后续阶段；e2e 数据留在演示库中不清理。
- 接口清单见 `docs/api.md`（23 个操作）与 `docs/openapi.json`；字段与规则以代码与本文档为准。