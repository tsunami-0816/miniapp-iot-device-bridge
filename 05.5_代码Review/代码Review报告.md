# 第 5.5 步 独立代码 Review 报告 · miniapp-iot-device-bridge

- reviewer 上下文：新对话（夜间自动推进轮新开的独立会话，未参与 5A 后端 / 5B 前端编写；仅读 `05.5_代码Review/评审输入包.md` 列出的源码、映射表、证据与上游设计）
- 审查时间：2026-12-25（夜间 05 轮）
- 审查对象：`05_代码/backend`（Java 17 / Spring Boot 3.2.10，51 个 Java 源文件）、`05_代码/frontend`（原生微信小程序 6 页面 + 4 组件 + tools 预览运行时）、`05_代码/simulator`（模拟设备 + e2e）、`05_代码/docs/openapi.json`、`05_代码/docker-compose.yml`
- 审查方式：只读审查；按模板「只审不改」，唯一写操作为修订 `_设计实施映射表.md` 的状态/证据列 + 本报告
- 结论：🔴 **需返工（定向）** —— 核心链路端到端可运行，但存在 4 处映射表 `✅` 名不副实（1 处用户可见统计错误、1 处设计时序偏差 + 假绿断言、1 处重连后上行断收、2 处设计异常分支未实现），以及 5 处测试断言偏弱/假绿（G6）。不推翻 5A/5B 主体，打回 5A 做 3 个定向修复 + 5B 做 1 个统计修正 + 模拟器 e2e 补 4 条真断言，返工面约 80–120 行。

> 重跑命令与结果（本 reviewer 实跑，2026-12-25）：
> - `cd 05_代码/backend && mvn -o -B -q test` → exit 0；surefire 25 passed（AuthServiceMockOpenidTest 4 / CryptoUtilTest 5 / ErrorCodeTest 6 / ResultAndPagingTest 10）
> - `cd 05_代码/frontend && node tools/build.mjs --check-only` → exit 0；`{"ok":true,"pages":6,"components":4,"counts":{"js":19,"wxml":10,"wxss":11,"json":14},"errors":[],"warnings":[]}`
> - `py -3.11 scripts/design_impl_check.py projects/miniapp-iot-device-bridge --stage 4` → exit 0（61 行结构闸通过）
> - `py -3.11 scripts/design_impl_check.py projects/miniapp-iot-device-bridge --stage 6` → exit 1，唯一 `❌` 为 D-55（`07_联调/联调检查清单.md`，属第 07 步联调，不属于 5A/5B 实现缺口）
> - `evidence/e2e_result.json`：`ok=true`，15/15 步通过（2026-12-25 06:43:52，第 6 次运行）
> - `simulator/e2e_result.json`（5A 产物）：53/53 通过（见 2.3 对其中 3 条断言的复核）

---

## 一、审查范围与输入材料

| 类别 | 文件 |
|---|---|
| 后端源码 | `common/*`、`config/*`、`controller/*`、`service/*`、`mqtt/*`、`ws/*`、`mapper/*`、`entity/*`、`util/*`、`sql/init.sql`、`application.yml` |
| 后端测试 | `src/test/java/com/iot/devicebridge/{AuthServiceMockOpenidTest,CryptoUtilTest,ErrorCodeTest,ResultAndPagingTest}.java` |
| 前端源码 | `app.js/json/wxss`、`pages/{index,mine,device,provision}`、`pkg-media/{editor,ota}`、`components/{status-badge,device-card,progress-bar,crop-canvas}`、`utils/{request,auth,ws,crypto,image,export,util,ble}.js`、`tools/{build.mjs,serve.mjs,runtime.js,wxml.mjs,index.html}`、`project.config.json` |
| 前端证据与测试 | `tests/e2e_preview.py`、`evidence/e2e_result.json`、`evidence/01..15_*.png` |
| 模拟器与接口契约 | `simulator/{sim_device.py,e2e_bridge.py,test_sim_device.py,health_check.py}`、`05_代码/docs/openapi.json`、`05_代码/docker-compose.yml` |
| 过程材料（只用于核对，不当作证据） | `_设计实施映射表.md`、`_问题台账.md`、`_项目状态.md`、`05_代码/frontend/前端开发实现文档.md`、`04_任务拆解与开发规范.md` 相关行 |

---

## 二、三层审查

### 2.1 需求正确性（设计条目 → 实现落点 → 判定，逐项给证据）

| 设计条目 | 实现落点（文件:行） | 判定 | 证据与说明 |
|---|---|---|---|
| D-01 工程骨架 / 6 页面路由 | `frontend/app.json`（pages + subpackages pkg-media）、`tools/build.mjs` | 符合 | `node tools/build.mjs --check-only` → ok，pages=6；分包 4 件套齐全 |
| D-02 请求封装 | `utils/request.js:1-208`（baseUrl、Bearer 注入、重试 1 次、loading 计数） | 部分偏差（P3） | `onUnauthorized` 仅清 token + toast，未主动 `reLaunch` 回首页（与 5A 映射表描述「401→清 token 回登录」有措辞差） |
| D-03/D-44 登录与鉴权 | `service/AuthService.java:22`（`TOKEN_PREFIX="iot:auth:token:"`）、`config/AuthInterceptor.java`、`config/WebConfig.java:24-51` | 符合（含更正） | 白名单：`/api/health`、`/api/auth/login`、`/api/devices/provision` + springdoc；mock openid 确定性有 4 条单测。映射表 D-44 旧备注「前缀 iot:token:」与代码不符，本轮已更正 |
| D-04 设备列表页 | `pages/index/index.js`（分页/刷新/在线徽标）、`components/device-card/*` | 符合 | 前端 e2e 01 实跑：3 张卡片、device-001 在线徽标 |
| D-05 设备详情页 | `pages/device/index.js:1-309`、`utils/ws.js`、`utils/util.js` | 符合 | e2e 05：WS 实时已连接 + 在线徽标 + 信号 88 / 电量 96；e2e 06/07：越界拦截 + acked |
| D-06 配网页 | `pages/provision/index.js:1-194`、`utils/crypto.js` | 已实现未全量验证（原 ⚠️ 保留） | 签发凭证 → SHA-256(secret) → HMAC(sn+ts+nonce) → `POST /api/devices/provision`；`crypto.js` 与 Node `crypto` 对拍一致（5B 记录）。配网整页未进 15 步 e2e（诚实边界） |
| D-07/D-29/D-30/D-31/D-32 素材编辑 | `pkg-media/editor/index.js:1-220`、`utils/image.js`、`utils/export.js`、`components/crop-canvas/index.js:1-192` | 符合 | e2e 08 center px `[163,163,139]`；09 导出 `1080×810 / 117502B / attempts=2 / quality=0.6`；10 translate 动画；11 保存+下发+ACK |
| D-09 我的页统计 | `pages/mine/index.js:29-39`、`pages/mine/index.wxml:18-31` | **不符合（功能缺陷）** | `onlineCount` 取 `GET /api/devices?online=true&page=1&size=1` 的 `total`；后端 `DeviceService.java:114-126` 先分页再在内存按 online 过滤且 `total` 仍是未过滤总数 → 「当前在线」实际显示的是设备总数（3 台全在线时 e2e 02 看不出） |
| D-17/D-18/D-20/D-21 配网后端与上下线 | `service/DeviceService.java:195-264`（provision）、`:268-338`（online/heartbeat/state/sweepOffline） | 部分缺失（原 ⚠️ 保留） | 签名/时间窗/会话 TTL 30s/PENDING 已实现并 e2e 验证；异常分支「30s 超时 → 2003」「重复提交复用会话」「重试 2 次」服务端未实现（`2003` 仅由前端轮询 30s 自行报）；nonce 仅入会话，无重放去重 |
| D-19 MQTT 网关 | `mqtt/MqttGateway.java:43-99`、`:58`、`:83`、`:89` | **偏差（本轮降级）** | `setAutomaticReconnect(true)` + 首连 `subscribe(TOPIC_UP_WILDCARD,1)`（:89）；但回调是 `MqttCallback`（:58）而非 `MqttCallbackExtended`，重连成功后无 `connectComplete` 重订阅（cleanSession 默认 true）→ broker 重启/闪断后上行永久断收；无重连 e2e |
| D-22 WS 推送 | `ws/DeviceWebSocketHandler.java`、`ws/DeviceWebSocketHandshakeInterceptor.java`、`config/WebSocketConfig.java` | 符合（部分未压测） | e2e 03：带 token 握手 + 首帧 `state` 快照；`:71-92` 有界队列（100）+ state 合并 + 超限 1013；25s 心跳/慢消费清理为代码实现未压测（原注保留） |
| D-23/D-24/D-25/D-49 指令通道 | `service/CommandService.java:90`、`:131`、ACK 检查/重试/超时、`TaskScheduler` 等 | 符合（措辞已修正） | e2e：越界 1001、pending→acked、同 messageId 幂等（`idempotentHit:true`）、离线 2001、WS cmd_result+state；`messageId` 仅校验长度 1..36（未做 UUID 格式校验）；幂等由 `uk_cmd_message` + `redis.set(:131)` 保证（非 SETNX，行为等价） |
| D-27/D-28 素材上传/列表/删除 | `service/AssetService.java:1-184`、`:229-240`、`sql/init.sql`（asset/asset_anim） | 符合 | e2e L5.1–5.7、L5.10–5.11：白名单、2MB/4001、缩略图、软删后 404；15 步前端 e2e 11 素材行数 5 |
| D-33 素材下发 | `service/AssetService.java:186-225`、`:220-223` | **偏差（本轮降级）** | `dispatch` 后**立即** `set current_asset_id`，不是设计要求的「设备 ACK 后更新」；e2e `e2e_bridge.py:249` L5.9 断言硬编码 `True`，ACK 与字段更新未被真实断言 |
| D-34 OTA 版本管理 | `controller/OtaController.java`、`service/OtaService.java`（uploadVersion） | **偏差（本轮降级）** | 版本号正则、落盘、SHA-256、1024B 分片、重复 1005、列表可查（e2e L6.1–6.4）；但系统无角色/管理员模型（全局 grep 无 admin/role），任意登录用户可上传固件，「非管理员→1003」未实现 |
| D-35 版本检查 | `service/OtaService.java:155-189`（`data.put("update", …)` :171/175/188） | 符合（P3 命名偏差） | e2e L6.5/L6.17/L6.18 灰度判定通过；契约/后端/前端统一用 `update`，架构文档写 `hasUpdate`（P3）；仅 `ver.equals(currentVer)` 判同，未比版本号大小 |
| D-36~D-40 OTA 任务/下发/乱序/回滚/进度 | `service/OtaService.java`（createTask、runTask、report、failTask）、`ws/DeviceWebSocketHandler` | 符合 | e2e L6.6–L6.15：drop_once 重发 8/8 success、out_of_order 断点续发 6/6、bad_checksum → rollback + CHECKSUM_MISMATCH 且旧固件保留、任务列表可查；e2e 前端 12/13 真实成功链路（固件 1.59.749）、14 仅 UI 回滚分支（见 2.3） |
| D-41 防重锁 | `service/OtaService.java:237`（`setIfAbsent(LOCK_KEY+deviceId,…)`）、`pkg-media/ota/index.js:203/214` | 符合（断言偏弱，见 2.3） | 后端 SETNX 防重锁存在；e2e L6.7 断言接受 `code==0` 导致防重锁未被严格验证 |
| D-42/D-43 错误码与统一响应 | `common/ErrorCode.java`（13 枚举 = 0 + 12 业务码）、`common/Result.java`、`common/GlobalExceptionHandler.java`、`common/PageData.java` | 符合 | `mvn -o -B -q test` 重跑 25 passed（ErrorCodeTest 6 条校验码值与 HTTP 映射/唯一性/非空） |
| D-45 设备签名 | `service/DeviceService.java:200-250`、`util/CryptoUtil.java` | **偏差（本轮降级）** | 四头校验、HMAC-SHA256(sn+ts+nonce)、±5min、只存 secret_hash 已实现并 e2e 验证；「nonce 重放→拒绝并 WARN」未实现（全项目无 replay/去重判断），无独立 `DeviceSignFilter`（校验在 provision 内） |
| D-46/D-47 数据库与慢查询 | `sql/init.sql`（9 表、`uk_cmd_message`、`uk_ota_version`、`uk_ota_task` 等） | 符合 | 实读 init.sql；表名/唯一约束与设计一致；`cmd_log.message_id CHAR(36)` 与 1..36 长度校验兼容 |
| D-48 设备接口 | `controller/DeviceController.java`、`service/DeviceService.java:114-165`、`:169-191` | 基本符合（含 1 个过滤缺陷） | 签发一次性 secret、详情、/logs、分页已 e2e；`online` 筛选在分页后内存过滤且 `total` 未同步（同 D-09 缺陷）；`size>100` 抛 1001（映射表已注差异） |
| D-50/D-51 管理端最小视图 | `config/OpenApiConfig.java`、Swagger UI | 符合（落点更正） | 映射表 D-51 原引用 `controller/LogController.java` 不存在，本轮已删；无独立管理页符合设计 |
| D-52 测试 | `backend/src/test/**`、`simulator/test_sim_device.py`、`simulator/e2e_bridge.py`、`frontend/tests/e2e_preview.py` | 口径偏差 | 实际 25 单测 + 20 pytest + 53 步 e2e 脚本 + 15 步前端 e2e；JUnit 为纯单元（非 MockMvc 集成），映射表已注明 |
| D-54/D-55 联调 | — | 属第 7 步 | D-55 ❌ 是 `design_impl_check --stage 6` 唯一红项，属 07 联调，不在 5A/5B 范围 |
| D-56/D-57 部署 | `05_代码/docker-compose.yml`、`docker/mosquitto.conf` | 原 ⚠️ 保留 | 未构建过 API 镜像（不在 5A/5B 范围） |
| 前端组件 D-10/D-11/D-12/D-15 | `components/{device-card,status-badge,progress-bar}/`、`components/README.md` | 符合 | build 4 组件通过，e2e 首页卡片/在线徽标/进度条渲染正常 |

### 2.2 系统一致性

**一致项**

1. **数据库 ↔ 后端**：`sql/init.sql` 9 张表（device / device_credential / cmd_log / asset / asset_anim / ota_version / ota_task / state_event / device_log）与 MyBatis-Plus 实体/mapper 一一对应；`uk_cmd_message`、`uk_ota_version`、`uk_ota_task` 等唯一键支撑幂等/重复建任务 1005；软删 `asset.status='deleted'` 后详情 1004（`AssetService.java:229-240`）。
2. **Redis 键**：`iot:auth:token:`（`AuthService.java:22`）、`iot:device:online:` TTL 30s（`DeviceService.java:46/274/297/322`）、`iot:cmd:idem:` 24h（`CommandService.java:42/131`）、`iot:device:provision:` 30s（`DeviceService.java:240`）、`iot:ota:lock:`（`OtaService.java:237`）——命名、TTL 与设计/映射表一致（D-44 旧备注误写已更正）。
3. **契约 ↔ 实现 ↔ 前端**：`05_代码/docs/openapi.json` 18 paths / 23 operations（`e2e_bridge.py:136` L1.7 实测 ops=23）；前端 `utils/request.js` 统一 `/api` 前缀 + 错误码转中文；OTA 字段 `update/ver/sha256/chunkSize/chunkTotal/packageSize/releaseNote/grayCount` 在契约、`OtaService`、`pkg-media/ota/index.js:15-31,209-217` 三处一致。
4. **WS 帧 ↔ 前后端**：后端 `state`/`cmd_result`/`ota_progress` 帧（`DeviceWebSocketHandler`）与 `utils/ws.js` 分发、`pages/device/index.js`（state/cmd_result）、`pkg-media/ota/index.js:95-140`（ota_progress + `applyTask` 单调防乱序 + `ver/fromVer` 保留）一致。
5. **错误码 ↔ 前端**：后端 12 个业务码（1001–1005、2001–2003、3001、4001、5001–5002，0=OK）与前端 `utils/request.js` 文案映射、`pages/provision/index.js:16-24` 的 1001/1004/2002/2003 文案一致；e2e 06 越界文案「亮度需为 0–100 的整数（越界会被后端拒绝 1001）」实拍。

**不一致/缺口**

1. **在线过滤与统计口径不一致（P1，I-01）**：`DeviceService.java:114-126` `list()` 对 `selectPage` 的结果做内存 `online` 过滤，`total=p.getTotal()` 未按 online 重算；`GET /api/devices?online=true&page=1&size=1` 的 `total` 等于全部设备数。前端 `pages/mine/index.js:33-37` 用它当「当前在线」→ 显示必然等于设备总数；同时若第 1 页含离线设备，`items` 会少于 size。修法：把 online 条件交给 SQL（需 join Redis 或在 SQL 里 join 在线表），或 `list()` 在内存全量过滤后再切页并返回过滤后的 total（设备量小可行）。
2. **权限模型缺口（P1，I-04）**：设计 D-34 写「非管理员→1003」，但系统只有 openid 归属校验（`DeviceService.requireOwned` / `AssetService.requireOwned`），无 role/admin 概念：任意登录用户可 `POST /api/ota/versions` 上传固件、`POST /api/devices/{sn}/commands` 用 `type=asset|ota` 发任意 payload（绕过 AssetService 校验）。演示环境影响有限，生产不可接受；需在 5A 补管理员名单校验或回改 04/02 设计为「所有登录用户可上传（演示）」。
3. **未鉴权面（P2，I-07）**：`WebConfig.java:24-38` 拦截器只覆盖 `/api/**` 并排除白名单；`/files/assets/**`（:51 静态映射）、`/actuator/**`（application.yml 暴露 health,metrics,info）、`/swagger-ui/**`、`/v3/api-docs/**` 不在鉴权范围；CORS `allowedOriginPatterns("*")`（:38）、WS `setAllowedOriginPatterns("*")`。本地演示可接受，需登记并限额（actuator 至少收敛为内网/移除 metrics）。
4. **字段命名偏差（P3，I-11）**：架构 D-35 写 `hasUpdate`，实现/契约/前端统一为 `update`；`OtaService.java:155-189` 仅 `v.ver.equals(currentVer)`，设备版本高于线上 active 版本时会给出「可升级」的降级提示（建议改为版本号比较，或至少要求 currentVer 等于/小于）。
5. **前端与后端错误处理口径（P3，I-10）**：`pages/provision/index.js:170-173` `fail()` 的三元表达式两分支都返回 `''`（`err.message` 永远拼不上，死代码）；`utils/request.js` 401 不清路由不跳转（仅 toast），与「回登录」描述有差。
6. **代码/文档引用一致性（P3，I-11）**：D-51 原引用 `LogController.java` 不存在（已删）；D-44 备注 token 前缀（已更正）；`crypto.js:85` `key.length>64` 分支把 hex 字符串当 key 字节（实际入口 key 恒为 64 hex，不触发，仅备注）；`OtaService.runTask` 乱序续发 `next=exp` 无最大轮次上限（畸形设备可让 worker 空转，建议加 maxRounds=总片数×3）。

### 2.3 回归（已有测试复核 + 风险面）

| 项 | 位置/命令 | 复核结果 |
|---|---|---|
| 后端单测 | `mvn -o -B -q test`（重跑） | 25/25 passed：CryptoUtilTest 5（SHA-256/HMAC 标准向量、随机长度）、ErrorCodeTest 6、ResultAndPagingTest 10、AuthServiceMockOpenidTest 4 |
| 前端静态校验 | `node tools/build.mjs --check-only`（重跑） | ok=true，errors=[] warnings=[]；页面/分包四件套、usingComponents、WXML parse、JSON parse、JS 语法、页面/组件禁裸调 `wx.request(` 全部通过 |
| 前端 e2e | `tests/e2e_preview.py`（第 6 次产物 `evidence/e2e_result.json`） | 15/15 ok；12/13 为真实后端 OTA 升级（1.59.749），14 为 route 拦截的 UI 分支（见下方 G6） |
| 后端 e2e | `simulator/e2e_bridge.py`（5A 产物 `simulator/e2e_result.json`） | 53/53 ok；本 reviewer 未重启容器重跑，按脚本逐行复核断言有效性（发现 3 处弱断言，见下） |
| 模拟器单测 | `simulator/test_sim_device.py` | 未重跑（需 pytest 环境）；5A 记录 20 passed |
| 前端测试桩规模 | `tools/runtime.js`（1132 行） | 自研 H5 预览运行时仅用于本机走查，不在 `dist/mp-weixin`（build 打包只含 .js/.json/.wxml/.wxss + 配置）；与原生 WXML/WXSS 有语义差异风险（Q-008 已登记） |

**回归风险**：返工只动 `DeviceService.list`、`AssetService.deploy`、`MqttGateway`、`OtaController/OtaService` 鉴权与 3 处 e2e 断言 + 1 处前端 mine 统计；改动面小，返工后必须重跑：`mvn test`、`e2e_bridge.py`（全 53 步，重点 L5.8–L5.9、L6.7、L7）、`frontend/tests/e2e_preview.py`（全 15 步，重点 02/11/13/14）。

---

## 三、映射表审计（P0 / ✅ 行抽检 + 应降级行）

抽检方式：对映射表全部 61 行做「实现落点是否存在 + ✅ 声称的主路径/异常分支是否有代码 + 验证证据是否真实」三问复核；重点深挖全部含 `✅已实现已验证` 且带命令/用例/截图的行。共 48 个 ✅ 行：44 行属实（证据与代码吻合，部分措辞经本轮修正），**4 行不实，已由 reviewer 直接降级为 ⚠️已实现未验证并改写证据**：

| 行 | 原状态 | 复核后 | 降级理由（文件:行） |
|---|---|---|---|
| D-19 | ✅已实现已验证 | ⚠️已实现未验证 | `MqttGateway.java:58` 回调是 `MqttCallback`；`:83` `setAutomaticReconnect(true)`；仅 `:89` 首连订阅 → 重连后不重订阅，上行断收；无重连 e2e |
| D-33 | ✅已实现已验证 | ⚠️已实现未验证 | `AssetService.java:220-223` 在 dispatch 后立即改 `current_asset_id`，非 ACK 后；`e2e_bridge.py:249` 断言写死 `True`，`:250` `wait_until` 结果被丢弃 |
| D-34 | ✅已实现已验证 | ⚠️已实现未验证 | 全项目无 admin/role 校验（grep 0 命中），「非管理员→1003」未实现；`OtaController` 上传接口仅要求登录 |
| D-45 | ✅已实现已验证 | ⚠️已实现未验证 | `DeviceService.java:200-250` 只验签+时间窗，nonce 仅入会话，无重放去重；设计异常分支「nonce 重放→拒绝并 WARN」未实现 |

本轮同步修正证据（不改状态的 5 行）：D-44（token 前缀恢复到 `iot:auth:token:`）、D-51（删除不存在的 `LogController.java` 落点）、D-23 / D-49（`messageId` 仅长度校验、未做 UUID 校验；幂等为唯一索引 + SET 非 SETNX）、D-52（JUnit 为纯单元，重跑 25 passed）。

映射表底部已追加「统计（5.5 独立代码 Review 复核后 · 2026-12-25）」：`✅ 44 / ⚠️ 16 / ❌ 1`（唯一 ❌ 仍为 D-55，属第 07 步联调）。

---

## 四、test-design 效果抽查（G6）

| 用例/断言 | 位置 | 结论 | 说明 |
|---|---|---|---|
| L5.9「素材指令 ACK 且设备 currentAssetId 更新」 | `simulator/e2e_bridge.py:249` | **假绿（高）** | 断言值硬编码 `True`；上一行 `wait_until`（:248）结果未校验，下一行 `:250` 的 `wait_until(currentAssetId)` 返回值被丢弃 → 该步必过，没有测任何业务字段 |
| L6.7「同设备并发建任务被防重锁拦截 1005」 | `simulator/e2e_bridge.py:294` | **偏松（中）** | 条件 `r2.get('code') in (1005, 409) or r2.get('code') == 0` → 建任务成功也算过；应去掉 `== 0`（或在首任务已成功后才允许 0，并在脚本中区分） |
| L7.1 / L7.2「ACK 丢失 → 3 次重发 → timeout → 30s 后 failed」 | `simulator/e2e_bridge.py:356-358` | **条件跳过（中）** | 若设备已先离线（返回 2001），L7.1 以「2001 可接受」判过、L7.2 直接 `step(..., True, 'skip')` 判过 → 超时/延迟队列链路可能实际没测到；应在启动前确认在线键仍有效（或单独起一个短 TTL 设备）确保走 `code==0` 分支 |
| s02 我的页「当前在线」 | `frontend/tests/e2e_preview.py:137` | **偏松（中）** | 只断言 `int(nums[1]) >= 1`；在 3 台全在线时与错误的 `total` 结果相同 → 盖不住 I-01 在线统计缺陷。修后应断言「在线数 = 离线/在线造数后的精确值」 |
| s14 OTA 回滚分支展示 | `frontend/tests/e2e_preview.py:315-349` | **mock 替代（低，已声明）** | 用 `pg.route` 伪造 `POST /api/ota/tasks` 返回 rollback 与 `latest` 返回 update=true，只验证 UI 分支渲染与重试按钮；真实回滚链路由后端 e2e L6.13/L6.14 覆盖。建议在报告/映射表注明「UI 分支」而非「回滚链路」 |
| Java 单测 | `backend/src/test/**` | **真实断言，但覆盖层浅（中）** | 向量/错误码/分页/traceId/openid 派生都是真值断言；但不含 MockMvc 集成，对 Controller/Service 行为无回归保护（设计 D-52 原写 MockMvc） |
| 正面样例 | `e2e_bridge.py` L1–L6 主体、`e2e_preview.py` 01–13 | **合格** | 断言打在业务字段/状态上：`confirmedChunk==8/6`、`percent==100`、`firmwareVer`、`errorMsg=='CHECKSUM_MISMATCH'`、`grayList==['device-003']`、`idempotentHit is True`、导出 `1080×810/≤200KB`、实际 WS 帧与页面文案 |

---

## 五、问题清单（按严重度）

**P0（阻断交付）**：无。主链路（登录→设备→参数→素材→OTA→回滚）端到端可运行，53+15 步 e2e 通过。

**P1（需返工）**

- **I-01 在线筛选/统计错误**：`DeviceService.java:114-126` 分页后内存过滤且 `total` 未重算；`pages/mine/index.js:33-37`「当前在线」恒等于设备总数。修：`list()` 先按 owner 全量查→online 过滤→再切页并返回过滤后 total（或 SQL 层过滤）；同步修 `DeviceController` 语义。
- **I-02 素材下发时序偏差 + 假绿**：`AssetService.java:220-223` 在 dispatch 时即改 `current_asset_id`；应在 `CommandService` 收到 `up/cmd_ack` 且 `type=asset` 时再更新（或超时回退），并把 `e2e_bridge.py:249` 改为断言 ACK 后 `currentAssetId`、失败场景断言不变。
- **I-03 MQTT 重连断收**：`MqttGateway.java:58/83/89` 改为 `MqttCallbackExtended`，在 `connectComplete(reconnect=true)` 里重新 `subscribe`，并加 broker 重启后上行恢复的 e2e/自测；或把映射表 D-19 设计口径降为「仅首连可用（演示）」。
- **I-04 固件上传无管理员校验**：补管理员 openid 白名单/配置项并在 `OtaController` 上传与 `CommandService` 对 `type=asset|ota` 的直发做校验（要求走业务接口），或回改 02/04 设计明确「演示版所有登录用户可上传」并同步 D-34。
- **I-05 nonce 重放未实现**：`DeviceService.provision` 用 Redis `SET NX iot:device:nonce:{deviceId}:{nonce}` TTL 10min，冲突返回 2002 + WARN 日志；或在 D-45 映射表/设计写清演示版不做重放保护。同样处理 D-17/D-18 的 2003（后端在 session 过期后显式返回 2003 或文档化由前端判定）。

**P2（建议本轮一并修，不单独阻塞）**

- **I-06 e2e 弱/假绿断言 3 处**：见第四节（`e2e_bridge.py:249/294/357-358`）＋前端 s02 改为精确在线数（`e2e_preview.py:137`）。
- **I-07 未鉴权面与过宽 CORS**：`/files/assets/**`、`/actuator/**`（metrics/info）、springdoc 在 `/api/**` 拦截器之外；`WebConfig.java:38` 与 WS `*`。演示可留，但建议 actuator 仅暴露 `health`、资源路径按需加签名/白名单并在问题台账登记。
- **I-08 OTA 版本比较**：`OtaService.java:155-189` 仅判 equals，不比 semver；低版本设备可被「升级」到更旧的 active 版本。
- **I-09 `runTask` 乱序续发无上限**：`OtaService.java`（`out_of_order` 分支 `next=exp`）加最大轮次保护，避免畸形设备导致 worker 空转。
- **I-10 前端细节**：`pages/provision/index.js:171` 死三元；`utils/request.js` 401 只 toast 不跳登录页；`utils/crypto.js:85` 的 key>64 分支语义错误（当前不触发）。

**P3（文档/命名）**

- **I-11 命名与文档**：架构 `hasUpdate` vs 实现 `update`；`D-44` 备注、`D-51` LogController 已在映射表更正；`crypto.js:85`、`runTask` 注释与行为差异建议同步。

---

## 六、风险变更确认清单（G5：关键/高风险任务命中项，留痕）

> 本工程未做 git 提交（无 commit SHA，前端实现文档代码冻结声明锚点填 `N/A`），因此 `approved_commit` 无法回填 SHA；按 2026-12-24 口径 G5 只留痕不停人，请用户在下一轮确认下列关键项（确认后仍可要求按 SHA 补提交）。

| 关键任务 | 风险级别 | 审查结论（真实风险点） | approved_commit |
|---|---|---|---|
| T01 配置/基础设施（Schema 9 表、Result/ErrorCode/全局异常） | 关键 | Schema 9 表/唯一键与实体一致；`init.sql` 无问题；`application.yml` 含本地演示默认口令（生产须外置） | N/A（工程未提交，待用户具名确认） |
| T02 鉴权（登录 mock + 拦截器 + 设备归属） | 关键 | token 前缀 `iot:auth:token:` 与设计一致；401/越权 1002/1003 已验证；`/actuator/**`、`/files/assets/**` 不在拦截范围、CORS `*`（I-07）；mock code2session 为演示实现 | N/A（工程未提交，待用户具名确认） |
| T07 设备签名/配网（D-17/18/19/45） | 关键 | 验签/时间窗/hash 已实现；**nonce 重放未实现（I-05）**；**MQTT 重连后不重订阅（I-03）**；2003 由前端判定 | N/A（工程未提交，待用户具名确认） |
| T11 WS 握手鉴权/推送（D-22） | 关键 | 握手 token 校验、按 openid 会话、有界队列/合并/1013、25s ping 均有代码；慢消费与心跳清理未压测；WS origin `*` | N/A（工程未提交，待用户具名确认） |
| T12 指令幂等/并发（D-23/24/25/49） | 关键 | `uk_cmd_message` + Redis 幂等已验证；`messageId` 仅长度校验（非 UUID）；重试/超时/延迟队列链路因 L7 条件跳过存在未实测风险（I-06） | N/A（工程未提交，待用户具名确认） |
| T18 OTA 状态机/防重锁（D-36/37/40/41） | 关键 | 分片/乱序/回滚/进度 e2e 真断言通过；防重锁 L6.7 断言偏松（I-06）；`runTask` 无轮次上限（I-09）；上传无管理员校验（I-04） | N/A（工程未提交，待用户具名确认） |
| T22 部署启动脚本（D-56/57） | 关键 | `docker-compose.yml`/`mosquitto.conf` 存在，API 镜像未构建（原 ⚠️ 保留，不在 5A/5B 范围） | N/A（工程未提交，待用户具名确认） |

---

## 七、结论与后续动作

**结论：🔴 需返工（定向回 5A/5B，不推翻主体）**

- 已完成且合格：61 行映射表结构（`design_impl_check --stage 4` exit 0）、25 JUnit、前端 build、后端 53 步 e2e 主链路、前端 15 步 e2e；`❌` 仅剩 D-55（07 联调）。
- 返工范围（按优先级）：
  1. 5A：I-01（在线过滤与 total）、I-02（current_asset_id 等 ACK 后更新）、I-03（MQTT `connectComplete` 重订阅）、I-04（固件上传管理员校验或回改设计）、I-05（nonce 去重/2003 服务端分支或文档化）。
  2. 5B：无代码返工（`mine/index.js` 待 I-01 修后统计自然正确；前端 e2e s02 断言改精确值随 5A 一起补）。
  3. 模拟器/e2e：I-06（`e2e_bridge.py:249/294/357-358` 三条断言加固；`e2e_preview.py:137` 精确在线数）。
  4. 文档：映射表已由 reviewer 更新为 `✅44 / ⚠️16 / ❌1`；返工完成后 5A 把 D-19/D-33/D-34/D-45 改回 ✅ 需附新证据（文件:行 + 重跑输出）。
- 返工完成后动作：重跑 `mvn -o -B test`、`simulator/e2e_bridge.py`（53 步）、`frontend/tests/e2e_preview.py`（15 步）、`design_impl_check.py --stage 6`，再回 5.5 复核（或按 SOP 流程进入第 6 步）；禁 git push、禁改既有契约，改完只重跑本地验证。
- 给用户的最小确认（不阻塞本轮退出）：请知悉上述 5 条 P1 返工项；如认为 I-04「演示版所有登录用户可上传固件」可接受，请回复「D-34 按演示口径改设计」，否则默认按补管理员校验走。