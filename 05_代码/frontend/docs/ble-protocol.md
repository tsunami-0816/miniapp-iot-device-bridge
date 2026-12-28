# BLE 配网协议骨架说明（对应任务 T05，映射 D-06 / D-33）

> 落盘位置同上（G2 scope 落 `05_代码/frontend/docs/`）。
> 诚实边界：**本项目不含真实蓝牙配网实现**。BLE 只做协议骨架与降级提示；实际配网走「凭证签名 + MQTT 模拟通道」，因为开发者工具/本机环境不支持真机蓝牙，且设备为软件模拟。

## 1. 目标链路（真机形态）

配网页 `pages/provision/index` 的四步进度条：**连接热点 → 写入凭证 → 等待上线 → 上线成功**。

1. **连接热点（AP）**：设备首次上电进入 SoftAP 模式（SSID 形如 `IoTBridge-<SN后4位>`），用户手机连接该热点。
2. **写入凭证（BLE，可选通道）**：手机通过 BLE GATT 把 `{ssid, password, nonce, ts, sign}` 写给设备；设备校验签名后保存 WiFi 配置并尝试联网。
3. **等待上线**：设备连上路由器后向平台发起 MQTT 连接并入网，平台把配网会话置为成功（设备 `online=true`）。
4. **上线成功**：小程序轮询/推送看到 `online` 即完成。

## 2. BLE 协议骨架（约定，未实现）

| 项 | 约定值（示例，真机接入前与固件对齐） |
|---|---|
| GATT Service UUID | `0000FF01-0000-1000-8000-00805F9B34FB` |
| 写特征（Write） | `0000FF02-...`：分帧写入配网配置（JSON UTF-8，≤20B/帧或协商 MTU） |
| 通知特征（Notify） | `0000FF03-...`：设备回执 `{stage:'AP'|'AUTH'|'WIFI'|'MQTT', ok, code}` |
| 配置帧格式 | `{ssid, password, nonce, ts, sign}`，其中 `sign = HMAC-SHA256(SHA256_HEX(secret), SN+ts+nonce)`（与 HTTP 配网签名同源） |
| 超时 | 单步 10s，整体配网会话 30s（与后端 Redis 会话 TTL 对齐） |
| 失败码 | 2002 凭证/签名错；1004 设备不存在；2003 30 秒未上线 |

## 3. 本工程实际实现（降级路径）

- `utils/ble.js`：提供 `bleSupportReason()`（返回「开发者工具不支持真机蓝牙，走 MQTT 模拟」）与 `openAdapter / connect / write` 骨架方法——调用时若环境不支持直接返回降级原因，由页面文案提示，不阻塞流程。
- 配网页的真实动作：
  1. `POST /api/devices/{sn}/credential/issue`（Bearer）签发一次性 `secret`（仅本次响应显示，库内只存哈希）；
  2. 纯 JS `utils/crypto.js` 在本地计算 `key=SHA256_HEX(secret)`、`X-Sign=HMAC-SHA256(key, SN + X-Timestamp + X-Nonce)`（不依赖 Node/SubtleCrypto；已用 Node `crypto` 对拍一致）；
  3. `POST /api/devices/provision`，请求头 `X-Device-Id / X-Timestamp / X-Nonce / X-Sign`，body 只传 `{sn}`——**WiFi 密码不上送后端**（后端参数校验会拒绝空 SSID/密码：1001）；
  4. 轮询 `GET /api/devices/{sn}`（1.5s × 20 次 = 30s）直到 `online=1`，超时落 2003 错误态；失败重试最多 2 次，每次重发新 nonce。
- 模拟设备侧（5A 已交付）：`05_代码/simulator/sim_device.py` 订阅 `iot/dev/{sn}/down/provision`，收到后发布 `online` 上线消息——等价替代了「设备连线入网」这一步。

## 4. 上线前替换清单

1. 固件侧实现上表 GATT 服务与配置帧校验（与 2 节一致），签名算法复用 `X-Sign` 规则；
2. `utils/ble.js` 把骨架替换为真实 `wx.openBluetoothAdapter → createBLEConnection → getBLEDeviceServices / Characteristics → writeBLECharacteristicValue → notify` 流程；
3. 配网页第 1 步接入 `wx.startWifi / connectWifi`（微信小程序仅 Android 可编程连热点；iOS 需引导用户到系统设置手动连接），连接热点成功后再走 BLE 写配置；
4. 把 `# MOCK:` 标注的模拟设备替换为真机联调，并同步更新 `_问题台账.md`。