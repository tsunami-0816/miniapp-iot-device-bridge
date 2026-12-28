# 性能与兼容性说明（对应任务 T09，映射 D-34 / D-35）

> 落盘位置同 `native-vs-uniapp.md` 的说明：按 G2 scope 落在 `05_代码/frontend/docs/`。

## 1. 包体与首屏

| 项 | 现状（`node tools/build.mjs` 实测） | 说明 |
|---|---|---|
| 原生包文件数 | 53 个文件 | `dist/mp-weixin`（仅 .js/.json/.wxml/.wxss + project.config.json + sitemap.json） |
| 原生包体积 | 约 125KB（未压缩，源码态） | 无 node_modules、无图片资源、无 npm 运行时 |
| 主包页面 | 4 页：index / mine / device / provision | 首页只请求 `GET /api/devices?page=1&size=10` |
| 分包 | `pkg-media`：editor / ota | 含 canvas 裁切与 OTA 进度，非首屏必需 |
| 首屏关键路径 | 启动 → `ensureLogin`（有 token 直接复用；无 token 一次 `wx.login`+`POST /api/auth/login`）→ 拉设备列表 | 登录与列表串行；登录失败落错误态可手动「重新登录」 |

## 2. 运行时性能控制

1. **列表差量**：首页 `wx:for` 以 `sn` 为 key，触底加载更按 `sn` 去重（`page * size < total` 才继续）；`loadingMore` 与空态/错误态互斥。
2. **setData 粒度**：全部用点路径只改变化字段（如 `'form.brightness'`、`'formErrors.' + field`），不整对象回写；H5 预览运行时对 DOM 做同位置复用 patch，输入框不重建。
3. **WS 优先 + 轮询兜底**：
   - 设备详情：`state` 帧实时更新在线/信号/电量/固件；`seq` 跳号时调 `GET /api/devices/{sn}/snapshot` 补齐，不丢事件；
   - 指令结果：WS `cmd_result` 立即更新，轮询 `GET /api/commands/{messageId}` 1s × 最多 16 次兜底，终态即停；
   - 素材下发：轮询 1s × 最多 10 次；
   - OTA：WS `ota_progress` 实时更新，轮询 1.5s 兜底，终态（success/rollback/failed）立即 `stopPoll`；并在页面 `onUnload` 统一清理定时器与 WS。
4. **WS 连接管理**（`utils/ws.js`）：断线指数退避 1s→2s→4s→8s 封顶；每 20s 发送文本 `ping` 保活；页面卸载 `close()` 后不再重连。
5. **内存/流量**：素材选图先在客户端两档压缩（尺寸档 ≤1080px/q85、质量档 ≤1440px/q65 取体积小者；超 4000px 先降采样），上传为导出后的 jpeg（严格 ≤200KB：q0.92 超限则自动 q0.60 重试 1 次，仍超限提示缩小裁切区域且不丢编辑态）；canvas 预览逻辑坐标固定 640×640，导出才放大到 1080×810/608。
6. **渲染细节**：`progress-bar` 宽度只用百分比（触发合成层重排小）；`status-badge` 纯三元无逻辑；`device-card` 连点 600ms 去重防重复 `navigateTo`。
7. **登录请求合并**：`utils/auth.js` 用 `inflight` 共享同一时刻的登录 Promise，避免 onLaunch 与首页并发各登录一次。

## 3. 兼容性

| 项 | 要求/现状 | 备注 |
|---|---|---|
| 基础库 | `project.config.json.libVersion = 3.4.0`；最低建议 2.10.0（`wx.chooseMedia`） | `canvas type="2d"` 需 2.9.0+；`wx.compressImage` 需 2.4.0+ |
| 运行环境 | 微信小程序（iOS / Android 微信客户端） | 开发者工具与真机均可导入 `dist/mp-weixin` |
| 单位 | 全量 `rpx`（750 基准），`env(safe-area-inset-bottom)` 做底部安全区 | H5 预览把 `rpx` 折算为 `calc(n * var(--rpx))`，`--rpx = 390px / 750` |
| 配色/主题 | `app.wxss` 中 `page` 级 CSS 变量（主色 #0f766e 等） | 无暗黑模式适配（B 端工具定位，未列需求） |
| 屏幕适配 | 卡片/表单流式布局，按钮用 flex 自适应；无固定宽表格 | 小屏（375）到大屏（430+）均可用 |
| 蓝牙 BLE | 仅协议文档 + 降级骨架（`utils/ble.js`），开发者工具不支持真机蓝牙 → 走 MQTT 模拟通道 | 详见 `ble-protocol.md` |
| iOS 兼容点 | 日期解析 `formatTime` 将 `-` 替换为 `/`（iOS 不认 `YYYY-MM-DD HH:mm:ss`）；`overflow-y` 滚动容器用 `-webkit-overflow-scrolling`（真机页面滚动由微信原生页面容器承担） | H5 预览同样做 `-`→`/` 兼容 |
| 不支持项 | 真机蓝牙配网、H5 端正式发布、多端（支付宝/App）、深色模式、国际化 | 均不在 5B 范围 |
| 本机验证限制 | 本机**没有微信开发者工具**，未做真机/开发者工具编译走查；已用自研 H5 预览运行时 + Playwright 对 15 条链路做自动化走查（`evidence/e2e_result.json`） | 真机/开发者工具验证列为上线前待办（见问题台账 P2） |