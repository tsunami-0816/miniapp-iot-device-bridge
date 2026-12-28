# 排障手册（Troubleshooting · 6 类问题）

> 对应架构 D-58。每类含：现象 / 判定标准 / 排查命令 / 修复动作 / 演练记录（本轮 5A 实测到哪一步）。
> 通用前置：`docker ps` 看 4 个容器 healthy；`python simulator/health_check.py` 看 `db/redis/mqtt/rabbitmq` 四组件；应用日志带 `traceId`（与响应体一致）。

| # | 问题 | 现象 | 判定标准 | 排查命令（可复制） | 修复动作 | 演练记录（2026-12-25 5A） |
|---|---|---|---|---|---|---|
| 1 | 设备不上线 | `GET /api/devices` 里 `online=false`；配网返回 2002/2003；`device_log` 无 ONLINE | 配网后 30s 内 Redis 无 `iot:provision:{sn}` 或 `iot:device:online:{sn}`；`up/online` 未到 | `docker logs iot-bridge-mosquitto --tail 50`；`redis-cli -p 6381 -a iot_bridge_pwd keys "iot:*:{sn}"`（注：Redis 在容器内 6379，宿主机 6381）；`docker exec -i iot-bridge-mysql mysql -uroot -piot_bridge_root miniapp_iot -e "select sn,online,last_seen,firmware_ver from device; select * from device_log where device_id=1 order by id desc limit 20;"` | 核对签名 key=`SHA-256_HEX(secret)`、`X-Sign=HMAC(sn+timestamp+nonce)`、时间窗 ±5min；确认设备订阅 `iot/dev/{sn}/down/+`；凭证签发后 30s 内重配网 | ✅ e2e 实测：错签名返回 2002；正确签名配网 `PENDING→down/provision→up/online` 后上线成功 |
| 2 | 指令不回 ACK | 指令停在 `pending`，15s 后 `timeout`，30s 后 `failed`；WS 无 `cmd_result` | `cmd_log.status=pending/timeout/failed`；`retry_count` 递增；`iot.cmd.dlq` 有消息 | `docker exec -i iot-bridge-mysql mysql -uroot -piot_bridge_root miniapp_iot -e "select message_id,type,status,retry_count,error_msg from cmd_log order by id desc limit 10;"`；RabbitMQ 管理页 http://127.0.0.1:15674 看 `iot.cmd.retry` / `iot.cmd.dlq`；`docker logs iot-bridge-mosquitto --tail 50` | 设备离线先看第 1 类；确认模拟设备 `sim_device.py` 在跑并订阅 down 主题；ACK 丢失为设计内降级（5s×3 重发→timeout→DLQ→failed），无需手工干预；DLQ 堆积说明对端确实不可用 | ✅ e2e 实测：正常 `pending→acked`；设备 `ack_loss` 时 `timeout(retry=3)`→30s 后 DLQ `failed`（`e2e_result.json`） |
| 3 | WebSocket 频繁断连 | 小程序/调试端连接被拒或 1s 内断开；页面状态不刷新 | 握手返回 401 或关闭码 1013；慢消费队列满会主动断开 | `py -3.11 -c "import websocket; ws=websocket.create_connection('ws://127.0.0.1:8098/ws/device?token=<token>',timeout=5); print(ws.recv()[:200])"`；`curl "http://127.0.0.1:8098/api/health"` 看 `wsSessions`；确认环境变量 `NO_PROXY=127.0.0.1,localhost` | token 失效→重新 `POST /api/auth/login`；系统代理拦 WS→设 `NO_PROXY`；1013 是慢消费保护（队列上限 100 帧，state 帧自动合并），重连后以 `state` 快照帧补齐即可 | ✅ e2e 实测：带 token 握手成功并收到 `state` 快照帧；无 token 握手被拒（代码审查 `DeviceWebSocketHandshakeInterceptor`）；"频繁断连"长时压测未做 |
| 4 | 素材上传失败 | `POST /api/assets` 返回 `4001 ASSET_UNSUPPORTED` 或 413 | 非 jpg/png、>2MB、单边 >4000px、空文件；或 `multipart.max-file-size` 25MB 上限 | `ls -l 05_代码/data/assets`；`docker exec -i iot-bridge-mysql mysql -uroot -piot_bridge_root miniapp_iot -e "select id,name,mime,size_bytes,width,height,deleted from asset order by id desc limit 10;"`；看应用日志 traceId 对应报错 | 换成 jpg/png 且 ≤2MB、单边 ≤4000px；动画 `durationMs` 200–2000、`type` 仅 fade/translate；比例仅 16:9/4:3；小程序侧先压缩（5B D-29/31）再上传 | ✅ e2e 实测：正常上传/下载/列表/详情/deploy/软删 404；超 2MB→4001；非图（txt）→4001 |
| 5 | OTA 卡在某片 / 失败 | 任务长时间 `running`，`confirmed_chunk` 不动；或 `failed(CHECKSUM_MISMATCH)` | 单片 3s×3 重发仍无 ACK；或 `error_msg=CHECKSUM_MISMATCH`；或 Redis 锁 `iot:ota:lock:{deviceId}` 残留导致新任务 1005 | `docker exec -i iot-bridge-mysql mysql -uroot -piot_bridge_root miniapp_iot -e "select task_id,device_id,version,status,confirmed_chunk,total_chunks,retry_count,error_msg from ota_task order by id desc limit 10;"`；`redis-cli -p 6381 -a iot_bridge_pwd hgetall iot:ota:progress:<taskId>`；`redis-cli -p 6381 -a iot_bridge_pwd ttl iot:ota:lock:<deviceId>` | 设备在线且订阅 down 主题；乱序/丢片由后端按 `expected`/`confirmedChunk` 续发；校验失败按设计回滚并保留旧固件，重传正确固件重新发起；锁残留 300s 自动过期（看门狗 120s 续期） | ✅ e2e 实测：`drop_once` 重发 8/8 success；`out_of_order` 回退续发 6/6 success；`bad_checksum` rollback + `CHECKSUM_MISMATCH` 旧版本保留；防重锁并发 1005；灰度 device-001 不推 / device-003 推 |
| 6 | 进度不更新 | `GET /api/ota/tasks/{taskId}` 的 `confirmedChunk` 与 WS `ota_progress` 帧停留在旧值 | 设备 `up/ota_ack` 未到或 index 不匹配；Redis `iot:ota:progress:{taskId}` 与 DB `confirmed_chunk` 不一致 | 同第 5 类 SQL + `hgetall`；看应用日志中 `ota_progress` 推送与 `ota_ack` 接收；WS 重连应收到快照（含进行中任务进度） | 进度以 DB `ota_task.confirmed_chunk` 为准、Redis 为加速与断点（TTL 1h）；重连后 WS 快照/`GET /api/ota/tasks/{taskId}` 补齐；确认设备 ACK 的 `index` 与发送片一致 | ✅ e2e 实测：分片过程中任务详情 `confirmedChunk` 递增，终态 success/rollback 一致；WS 快照含设备状态（跨重连进度补齐的极限场景未单独压测） |

## 附：常用排障命令速查

```powershell
# 容器状态
docker ps --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}" | Select-String "iot-bridge"

# 健康
curl http://127.0.0.1:8098/api/health
py -3.11 05_代码\simulator\health_check.py

# Redis（容器内）
docker exec -it iot-bridge-redis redis-cli -a iot_bridge_pwd keys "iot:*"

# RabbitMQ 队列
# 管理页 http://127.0.0.1:15674 (iot / iot_bridge_pwd) → Queues: iot.cmd.retry / iot.cmd.dlq

# MQTT 抓包（订阅全部上行）
docker exec -it iot-bridge-mosquitto mosquitto_sub -h 127.0.0.1 -t "iot/dev/+/up/#" -v
```