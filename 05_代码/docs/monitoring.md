# 监控与告警说明（D-61 · 5A）

- 采集入口：`GET /api/health`（白名单）、`/actuator/metrics`、`/actuator/health`、`python simulator/health_check.py --json`（可被外部定时任务/监控采集器调用）。
- 排查入口：`docs/troubleshooting.md`（6 类问题）；日志带 `traceId`（响应体同字段，可直接 grep）。

## 1. 指标清单（7 项）

| # | 指标 | 口径 / 来源 | 建议阈值（演示项目） | 越界排查入口 |
|---|---|---|---|---|
| 1 | 在线设备数 | `GET /api/devices?online=true` 的 `data.total`；或 MySQL `SELECT COUNT(*) FROM device WHERE online=1`；Redis `KEYS iot:device:online:*` 数 | 演示基线：seed 3 台中已配网设备应在线；**在线数 < 已配网设备数** 即告警 | 排障手册 #1（设备不上线）；看 `device_log` 最近 ONLINE/心跳 |
| 2 | 指令 ACK 率 | `SELECT SUM(status='acked')/COUNT(*) FROM cmd_log WHERE created_at >= NOW()-INTERVAL 1 HOUR`（或按 messageId 时间窗） | 1 小时窗口 < 95% 告警 | 排障手册 #2；看 `cmd_log.status/retry_count`、`iot.cmd.dlq` |
| 3 | 指令超时数 | `SELECT COUNT(*) FROM cmd_log WHERE status IN ('timeout','failed') AND created_at >= NOW()-INTERVAL 1 HOUR` | 1 小时 ≥ 3 条或连续 2 个窗口上升告警 | 排障手册 #2；RabbitMQ 管理页 `iot.cmd.dlq` 堆积 |
| 4 | WS 连接数 | `/api/health` 的 `data.wsSessions`；Actuator `tomcat.sessions.active.current` 仅作参考 | 归零且小程序端应有在线用户 → 告警；`wsSessions` 异常飙升 → 查慢消费 1013 踢断 | 排障手册 #3；看应用日志握手拒绝/1013 |
| 5 | OTA 进行中任务数 | `SELECT COUNT(*) FROM ota_task WHERE status IN ('pending','running')` | 单设备 >1 即异常（防重锁应拦 1005）；全库长时间 >0 且 `confirmed_chunk` 10 分钟未变 → 告警 | 排障手册 #5/#6；看 `ota_task.confirmed_chunk/retry_count` |
| 6 | MQTT 发布失败数 | `/api/health` `components.mqtt != UP` 即视为链路异常；应用日志 `WARN/ERROR` 中 `mqtt` 关键字计数（`data/logs/app-*.log`）；`iot.cmd.dlq` 消息数间接反映下行不可达 | mqtt 状态非 UP 立即告警；DLQ 队列深度 > 0 持续 1 分钟告警 | 排障手册 #1/#2；`docker logs iot-bridge-mosquitto`；Actuator `health` |
| 7 | 接口 P95 时延 | Actuator `/actuator/metrics/http.server.requests`（`uri` 维度）；或用 `e2e_bridge.py` 的 `elapsed` 作基线（53 步 60.1s 含 30s DLQ 等待，实际业务接口毫秒级） | P95 > 500ms 关注，> 1s 告警 | 排障手册 #4/#5；`docs/performance_index_explain.md` 查慢 SQL；慢查询阈值 `long_query_time` 默认 10s |

## 2. 组件级健康（`/api/health.components`）

| 组件 | UP 判定 | 非 UP 时 |
|---|---|---|
| db | 能执行 `SELECT 1`（Hikari 连接可用） | 看 `docker ps` iot-bridge-mysql、密码/端口 3310；排障手册 #1 |
| redis | `PING` 成功 | 看 iot-bridge-redis、密码/端口 6381；排障手册 #2 |
| mqtt | paho 客户端已连 broker（1883） | 看 iot-bridge-mosquitto；`MqttGateway` 已开 `setAutomaticReconnect(true)`、keepAlive 30s |
| rabbitmq | 能连接 5674 | 看 iot-bridge-rabbitmq；DLQ/retry 队列依赖它 |

`python simulator/health_check.py --json` 输出原样 JSON，退出码 0=全 UP、1=任一 DOWN，可直接接监控脚本；`--watch 10` 每 10s 轮询。

## 3. 告警阈值与通知（演示项目边界）

- 本项目为单机演示，不接真实短信/邮件告警通道；告警以「脚本退出码 + 日志/队列可见」为准：
  - `health_check.py` 退出码非 0 → 调度方（如定时任务/CI）标红；
  - RabbitMQ `iot.cmd.dlq` 深度 > 0 → 管理页/HTTP API `/api/queues/%2F/iot.cmd.dlq`（15674，`iot`/`iot_bridge_pwd`）查看；
  - 指令超时/OTA 失败通过 `cmd_log` / `ota_task` SQL 聚合，接入外部监控时按上表阈值配置即可。
- 指标无数据（如尚无 OTA 任务）→ 视作 0，不误报。

## 4. 快速自检命令

```powershell
curl http://127.0.0.1:8098/api/health
curl http://127.0.0.1:8098/actuator/metrics/http.server.requests

docker exec -i iot-bridge-mysql mysql -uroot -piot_bridge_root miniapp_iot -e "SELECT COUNT(*) online_devices FROM device WHERE online=1; SELECT status, COUNT(*) c FROM cmd_log GROUP BY status; SELECT status, COUNT(*) c FROM ota_task GROUP BY status;"

# RabbitMQ 队列深度（管理 API）
curl -u iot:iot_bridge_pwd http://127.0.0.1:15674/api/queues/%2F/iot.cmd.dlq
```