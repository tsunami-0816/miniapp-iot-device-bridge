# miniapp-iot-device-bridge · 接口文档（5A 后端实际实现，OpenAPI 3 导出）

- 来源：`http://127.0.0.1:8098/v3/api-docs` → `docs/openapi.json`（机器可读）
- 统一响应：`{code,message,data,traceId,timestamp}`；成功 `code=0`；分页 `data={items,total,page,size}`
- 鉴权：`Authorization: Bearer <token>`（登录接口返回；WS 用 `?token=`）；`/api/health`、`/api/auth/login`、`/api/devices/provision` 白名单
- 设备签名（仅配网）：`X-Device-Id` / `X-Timestamp`（毫秒，±5 分钟窗口）/ `X-Nonce` / `X-Sign=HMAC-SHA256(key, X-Device-Id+X-Timestamp+X-Nonce)`，`key=SHA-256_HEX(secret)`

## 接口清单（23 个操作）

| # | 方法 | 路径 | 鉴权 | 摘要 |
|---|---|---|---|---|
| 1 | POST | `/api/auth/login` | 白名单 | 小程序登录（mock code2session，返回 token 与 openid） |
| 2 | GET | `/api/health` | 白名单 | 健康检查 |
| 3 | POST | `/api/devices/{sn}/credential/issue` | Bearer | 为设备签发凭证（secret 仅本次响应返回明文，DB 只存 SHA-256） |
| 4 | POST | `/api/devices/provision` | 白名单 | 设备配网（设备签名头校验，白名单免登录；校验通过后 MQTT 下发 down/provision，30s 会话） |
| 5 | GET | `/api/devices` | Bearer | 设备列表（当前用户归属） |
| 6 | GET | `/api/devices/{sn}` | Bearer | 设备详情（含最新状态） |
| 7 | GET | `/api/devices/{sn}/snapshot` | Bearer | 设备状态快照（seq 用于推送补漏） |
| 8 | GET | `/api/devices/{sn}/logs` | Bearer | 设备日志（分页，可按 level 过滤） |
| 9 | POST | `/api/devices/{sn}/commands` | Bearer | 下发指令（type=param/asset/ota；messageId 幂等） |
| 10 | GET | `/api/devices/{sn}/commands` | Bearer | 设备指令记录（分页） |
| 11 | GET | `/api/commands/{messageId}` | Bearer | 按 messageId 查指令状态 |
| 12 | POST | `/api/assets` | Bearer | 上传素材（jpg/png ≤2MB ≤4000px；可带动画参数） |
| 13 | GET | `/api/assets` | Bearer | 素材列表（分页） |
| 14 | GET | `/api/assets/{id}` | Bearer | 素材详情（含动画参数） |
| 15 | DELETE | `/api/assets/{id}` | Bearer | 删除素材（软删 status=deleted） |
| 16 | POST | `/api/assets/{id}/deploy` | Bearer | 下发素材到设备（走指令通道，5s 等 ACK） |
| 17 | POST | `/api/ota/versions` | Bearer | 上传固件版本（multipart：file + ver + releaseNote + grayList + chunkSize） |
| 18 | GET | `/api/ota/versions` | Bearer | 固件版本列表（分页） |
| 19 | GET | `/api/ota/versions/latest` | Bearer | 查询设备可升级的最新版本（含灰度判定） |
| 20 | POST | `/api/ota/tasks` | Bearer | 创建 OTA 任务（防重锁 + 异步分片下发） |
| 21 | GET | `/api/ota/tasks` | Bearer | 设备 OTA 任务列表（deviceId 或 sn） |
| 22 | GET | `/api/ota/tasks/{taskId}` | Bearer | OTA 任务详情（含进度） |
| 23 | POST | `/api/ota/tasks/{taskId}/report` | Bearer | 设备上报升级结果（success/rollback） |

## 错误码（12 个业务错误码 + 0=OK）

| code | 枚举 | HTTP | 含义 |
|---|---|---|---|
| 0 | OK | 200 | 成功 |
| 1001 | INVALID_PARAM | 400 | 参数缺失或格式错误 |
| 1002 | UNAUTHORIZED | 401 | 未登录或 token 失效 |
| 1003 | FORBIDDEN | 403 | 无权访问该资源 |
| 1004 | NOT_FOUND | 404 | 资源不存在 |
| 1005 | CONFLICT | 409 | 状态冲突（版本/任务/幂等冲突） |
| 2001 | DEVICE_OFFLINE | 200 | 设备离线 |
| 2002 | DEVICE_CRED_INVALID | 200 | 设备凭证或签名错误 |
| 2003 | PROVISION_TIMEOUT | 200 | 配网超时（Redis 会话 30s 过期） |
| 3001 | CMD_TIMEOUT | 200 | 指令 ACK 超时（5s×4 次） |
| 4001 | ASSET_UNSUPPORTED | 400 | 素材类型/大小/尺寸不支持 |
| 5001 | OTA_CHECKSUM_MISMATCH | 200 | 固件校验失败，已回滚 |
| 5002 | INTERNAL_ERROR | 500 | 服务内部错误 |

## WebSocket

- 地址：`ws://127.0.0.1:8098/ws/device?token=<token>`（握手鉴权，失败拒绝）
- 帧：`{type: "state"|"cmd_result"|"ota_progress", data:{...}, ts}`；连接建立即推 `state` 快照帧（`data.snapshot=true`，含每设备 `seq` 与最新 state）
- 心跳：服务端每 25s 发 ping；客户端可发文本 `ping` 得 `pong` + 快照，发 `snapshot` 得当前快照
- 慢消费保护：每连接发送队列上限 100 帧；队列内 `state` 帧自动合并为最新 seq；超限以 1013 断开，重连由快照补齐

## MQTT 主题（QoS1）

- 上行：`iot/dev/{sn}/up/{online|heartbeat|state|cmd_ack|ota_ack}`
- 下行：`iot/dev/{sn}/down/{provision|cmd|ota_chunk|ota_verify|ota_rollback}`
- 报文示例见 `05_代码/simulator/sim_device.py` 与 `05_代码/simulator/e2e_result.json`

## 关键业务规则（实现对齐）

- 指令：`messageId` 幂等（重复返回原记录并带 `idempotentHit=true`）；设备离线返回 `2001`；ACK 5s 超时重发 ≤3 次 → `timeout` → RabbitMQ `iot.cmd.retry`（TTL 30s + DLX）→ `iot.cmd.dlq` 消费者置 `failed`
- 参数校验：`brightness` 0–100、`refreshInterval` 10–3600、`carousel` 布尔；素材：jpg/png、≤2MB、单边 ≤4000px，动画 `fade/translate` 时长 200–2000ms
- OTA：版本号 `x.y.z` 唯一；`grayList` 为空=全量；任务防重锁 Redis `iot:ota:lock:{deviceId}` 300s（看门狗 120s 续期）；分片 1024B，单片 3s 重发 ≤3；`out_of_order` 按 `expected` 续发；校验失败 `errorMsg=CHECKSUM_MISMATCH` 且 `firmwareVer` 保留旧值；`report` 终态幂等
