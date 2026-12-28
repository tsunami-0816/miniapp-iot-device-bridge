# 第 5.5 步 独立代码 Review · R2 复核报告（miniapp-iot-device-bridge）

- reviewer 上下文：新对话（2026-12-25 白天 40 自动推进轮新开的独立会话，未参与 5A/5B 编写，也未参与夜间 35 轮的返工 R2；只读复查 + 独立重跑）
- 复核时间：2026-12-25 白天 40 轮（10:45 起）
- 复核对象：R1 报告 `代码Review报告.md` 的 5 个 P1（I-01～I-05）+ P2（I-06/I-08/I-09/I-10），以及返工后更新的映射表/台账/README
- 复核方式：只读代码逐条比对；独立起环境重跑全部机器回归（JUnit / 打包 / 前端静态校验 / pytest / 后端 e2e 62 步 / 前端 H5 e2e 15 步 / design_impl_check）
- **结论：🟢 通过（R2 复核通过，放行进入第 6 步本地运行与冒烟）**

---

## 一、R1 问题逐条复核

| 编号 | 级别 | R1 问题 | 复核落点（本次实读） | 判定 | 复核证据（本次独立重跑） |
|---|---|---|---|---|---|
| I-01 | P1 | `list()` 先分页再内存过滤 online，`total` 未重算 | `DeviceService.java:127-149`：先 `selectList(owner_openid)` 全量 → 按 Redis online 过滤 → 内存切页，`total=filtered.size()`，空页返回空 items | ✅ 已修 | e2e L2.6：`all=3 online=1 onlineTotal=1 onlineItems=1 offlineTotal=2`（PASS）；H5 e2e s02：`stats=['3','1','7']` 精确断言 设备=3 / 在线=1 |
| I-02 | P1 | 素材 `dispatch` 即改 `current_asset_id` + L5.9 假绿断言 | `AssetService.java:220-222` 已删即时更新；`CommandService.java:241-247` `onCmdAck` 中 ok=true 且 cmdType=asset 时先 `applyAssetAck`（:266-277，取 payload.assetId）再落 acked；`DeviceService.updateCurrentAsset:408-411`；ok=false/超时/离线不改 | ✅ 已修 | e2e L5.9a 未 ACK `currentAssetId=15` 不变 / L5.9b ACK 后 `('acked',16,1)` / L5.9c ACK(ok=false) `('failed',16)` 保持旧素材（三条均 PASS，L5.9 恒 True 断言已不存在） |
| I-03 | P1 | MQTT 重连后不重订阅 | `MqttGateway.java:58-63` 回调改 `MqttCallbackExtended`，`connectComplete(reconnect, uri)` → `subscribeUp`（:103-114）重订阅 `iot/dev/+/up/+`；`:95` 首连不再单独 subscribe；仍 `setAutomaticReconnect(true)`、`cleanSession(true)`（:88-89） | ✅ 已修 | e2e L6.19：`docker restart iot-bridge-mosquitto` rc=0，`seq 86→87 round=1` 上行 state 继续入库（PASS） |
| I-04 | P1 | 任意登录用户可上传固件、可直发 asset/ota | `AuthService.java:27/34-48`：`app.auth.admin-openids` 注入 + `isAdmin()`；`application.yml` 新增 `admin-openids: ${ADMIN_OPENIDS:mock_openid_38811c92}`；`OtaService.java:104-109` 非管理员抛 403/1003；`OtaController.java:42` 传 openid；`CommandService.java:81-84` 拒绝 type≠param → 1001 | ✅ 已修（默认口径=补管理员白名单） | e2e L6.1b `(403, 1003, '仅管理员可上传固件版本')`、L4.2b 直发 ota `(400, 1001, '…请走专用业务接口…')`（PASS）；`AuthServiceAdminTest` 3 条 passed |
| I-05 | P1 | nonce 重放未去重；2003/复用会话服务端未实现 | `DeviceService.java:254-267` 验签通过后 `SETNX iot:device:nonce:{sn}:{nonce}` TTL 600s，重复 → 2002 + WARN + `PROVISION_REPLAY`；`:271-300` 30s 窗内 PENDING 复用（retry+1、reused=true、mqttSent=false）；`:308-364` await 标记 + 30s 定时器 `markProvisionTimeout` → 会话 TIMEOUT + `PROVISION_TIMEOUT(code=2003)`；`onOnline:399-403` 删 await 标记 | ✅ 已修（默认口径=补实现） | e2e L2.5 重放 `(0,2002,'nonce 已使用，疑似重放请求，已拒绝')`；L8.1 `reuse=True` + device_log id=282 `WARN/PROVISION_TIMEOUT/code=2003 30s 内未收到 up/online`（PASS） |
| I-06 | P2 | 弱断言/假绿断言 4 处 | e2e L6.7 只接受 `409/1005`；L7.0 停设备前先 `publish_up('heartbeat')` 顶满 TTL 且断言 code=0 进 pending（原 else 接受 2001 分支已删）；L5.9a/b/c 三重真实断言；`frontend/tests/e2e_preview.py:137-138` 精确 `==3 / ==1` | ✅ 已修 | 见 I-01/I-02 实测取值；L6.7 `(409, 1005)`、L7.0 `(200, 0)`（PASS） |
| I-08 | P2 | OTA 版本号只 equals 比较 | `OtaService.java:202-227` `compareVer`（x.y.z 数值比较）；`:176` latest 只推 `compareVer>0`；`:265` createTask 拒绝目标≤当前（409/1005）；`OtaServiceVersionTest` 3 条单测 | ✅ 已修 | 单测 passed；e2e L6.5/L6.17/L6.18/L6.13 全 PASS（本轮 DB 版本池只留 v9 灰度 + 新上传版本，semver 过滤路径实测有效） |
| I-09 | P2 | `runTask` 乱序续发无轮次上限 | `OtaService.java:398-404` `rounds/maxRounds=total*3+5`，超限 `failTask(CHUNK_LOOP_LIMIT)` | ✅ 已修 | L6.11 out_of_order 续发仍 success（6/6），未误触上限 |
| I-10 | P2 | 前端 dead ternary / crypto key>64 | `pages/provision/index.js:170-175` `fail()` 文案正确拼接 err.message；`utils/crypto.js:84-90` key>64 取 `sha256Hex` 原始字节 | ✅ 已修 | H5 e2e 15/15 通过（含 06 越界文案、07 下发链路） |

**R1 其余项**：I-07（未鉴权面/CORS）仍按演示口径暂留（Q-018 deferred，`application.yml` actuator 曝光已回退原样，D-61 证据不受影响）；I-11 命名差异（`hasUpdate` vs `update`）保留并在 D-35 注明（Q-020 deferred）。

---

## 二、本次独立重跑的回归（reviewer 亲自执行，非引用返工方结果）

| 项 | 命令 | 结果 |
|---|---|---|
| 后端单测 | `mvn -o -B test`（cwd `05_代码/backend`，JDK17） | **31 passed，BUILD SUCCESS**（AuthServiceAdminTest 3 / AuthServiceMockOpenidTest 4 / CryptoUtilTest 5 / ErrorCodeTest 6 / OtaServiceVersionTest 3 / ResultAndPagingTest 10） |
| 后端打包 | `mvn -o -B -q -DskipTests package` | rc=0（`backend/target/device-bridge-service.jar` 为本次重打包） |
| 前端静态校验 | `node tools/build.mjs --check-only`（cwd `05_代码/frontend`） | ok=true，pages=6 components=4，errors=[] warnings=[] |
| 模拟器单测 | `py -3.11 -m pytest -q test_sim_device.py` | **20 passed**（0.51s） |
| 后端桥接 e2e | `py -3.11 -X utf8 e2e_bridge.py`（4 容器 healthy + jar 8098 起服，DB 预置 device-001 firmware=1.0.0、版本池仅 v9 灰度 active） | **62/62 passed，63.7s**，`simulator/e2e_result.json` 已由本次运行重写 |
| 前端 H5 e2e | `py -3.11 -X utf8 tests/e2e_preview.py`（device-001 firmware=1.58.748、current_asset_id=9、版本池 v7/v8/v9 active，sim + serve.mjs 5188） | **15/15 ALL_OK**，`frontend/evidence/e2e_result.json` + 01–15 截图已重写；s02 `stats=['3','1','7']` |
| 映射结构闸 | `design_impl_check.py --stage 4` | rc=0（✅50 / ⚠️10 / ❌1） |
| 映射结构闸 | `design_impl_check.py --stage 6` | rc=1，唯一 ❌ 仍为 D-55（属第 07 步联调，非本轮缺口） |

e2e 关键步骤实测值（`05_代码/simulator/e2e_result.json`）：

- L2.5 `(0, 2002, 'nonce 已使用，疑似重放请求，已拒绝')`
- L2.6 `all=3 online=1 onlineTotal=1 onlineItems=1 offlineTotal=2`
- L4.2b `asset/ota 指令请走专用业务接口（POST /api/assets/{id}/deploy 或 POST /api/ota/tasks）`（1001）
- L5.9a `15` / L5.9b `('acked', 16, 1)` / L5.9c `('failed', 16)`
- L6.1b `(403, 1003, '仅管理员可上传固件版本')`
- L6.7 `(409, 1005)`
- L6.19 `docker_rc=0 seq 86→87 round=1`
- L7.0 `(200, 0)`；L7.1 `('timeout', 3)`；L7.2 `failed`
- L8.1 `reuse=True log={'id': 282, 'deviceId': 2, 'level': 'WARN', 'event': 'PROVISION_TIMEOUT', 'detail': 'code=2003 30s 内未收到 up/online'}`

---

## 三、复核中新发现（不阻塞，登记台账 deferred）

| 编号 | 级别 | 位置 | 描述 | 建议 |
|---|---|---|---|---|
| Q-021 | P3 | `CommandService.java:241-249` | `onCmdAck` 先调 `applyAssetAck` 再做 `pending→acked` 条件更新（`rows==0` 才返回）；若指令已 timeout/failed 后才收到迟到 ACK（ok=true），仍会写 `current_asset_id` | 后续把 `applyAssetAck` 移到 `rows>0` 之后（一行位置调整），第 6 步冒烟顺手加固 |
| Q-022 | P3 | `DeviceService.java:399-403 / 413-446` | 只有 `onOnline` 清 `iot:provision:await:{sn}`；若配网后设备仅以 heartbeat/state 上线（无 online 事件），30s 仍会写一条 `PROVISION_TIMEOUT` 误报日志 | 后续在 `onHeartbeat/onState` 置在线态处同样删 await 标记 |

两项均为边界防御/日志口径问题，不影响本轮 P1 判定。

---

## 四、结论

- R1 的 5 个 P1（I-01～I-05）全部修复且经独立实测验证；P2 的 I-06/I-08/I-09/I-10 已修；I-07 按演示口径暂留（Q-018）。
- 映射表：本轮复核不新增降级，维持 `✅50 / ⚠️10 / ❌1`（唯一 ❌ 为 D-55，属 07 联调）。
- **判定：🟢 通过** → `wf gate miniapp-iot-device-bridge --step 5.5 --result pass`，`wf done --step 5.5` → 进入第 6 步「本地运行与冒烟」。
- 未做（按规则）：未 git push、未改契约/openapi、未删数据、未改设计口径。