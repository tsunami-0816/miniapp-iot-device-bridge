# 智能屏设备桥接小程序 · 前端（05_代码/frontend）

微信小程序原生工程（WXML / WXSS / JS，基础库 3.4.0），零 npm 运行时依赖；附带一套零依赖 Node 工具链，用于校验、打包与**本机 H5 预览走查**。

## 目录

```
frontend/
├─ app.js / app.json / app.wxss / sitemap.json / project.config.json
├─ pages/            主包 4 页：index（设备列表·公开） mine（我的·受保护） device（设备详情·受保护） provision（配网·受保护）
├─ pkg-media/        分包：editor（素材编辑） ota（固件 OTA）
├─ components/       status-badge / device-card / progress-bar / crop-canvas（各四件套）+ README.md
├─ utils/            request.js auth.js ws.js crypto.js image.js export.js ble.js util.js
├─ tools/            wxml.mjs build.mjs serve.mjs runtime.js index.html（H5 预览运行时，不进原生包）
├─ tests/            e2e_preview.py（Playwright 15 步）+ fixtures/sample-1600x1200.png
├─ evidence/         e2e 截图 01–15 + e2e_result.json
├─ docs/             native-vs-uniapp.md / perf-compat.md / ble-protocol.md
├─ dist/             build 产物：mp-weixin/（53 文件 ≈126KB）+ build-report.json
├─ input_card.yaml   本步（5B）输入卡
└─ 前端开发实现文档.md
```

## 运行说明

环境：Node ≥ 18；本机连通后端（`05_代码/backend` 起在 8098）与模拟设备（`05_代码/simulator`）。

| 命令 | 作用 | 说明 |
|---|---|---|
| `npm install` | 安装依赖 | 零依赖，直接成功（退出码 0）；`node_modules` 不进包 |
| `npm run dev` | 起 H5 预览 `http://127.0.0.1:5188` | 等价 `node tools/serve.mjs --port 5188`；静态 + `/__manifest.json` + `/api`、`/files` 同源反代到 127.0.0.1:8098；`--port` 默认 5188（**未登记** `WORKFLOW_端口分配表.md`，已记问题台账） |
| `npm run check` | 静态校验 | 页面/分包四件套齐全、usingComponents 可解析、WXML 可解析、JSON 合法、JS 语法、页面/组件禁裸调 `wx.request(` |
| `npm run build` | 校验并打包到 `dist/mp-weixin` | 只拷 .js/.json/.wxml/.wxss + project.config.json + sitemap.json；写 `dist/build-report.json` |

**导入微信开发者工具（真机/模拟器）**：打开 `dist/mp-weixin`（或工程根，根目录 `project.config.json` 已配 `miniprogramRoot` 与 `packOptions.ignore`）。本机没有微信开发者工具，真机/开发者工具编译未走查，见「诚实边界」。

### 预览地址（H5 预览）

- 首页　`http://127.0.0.1:5188/#/pages/index/index`
- 我的　`#/pages/mine/index`（受保护）
- 设备详情 `#/pages/device/index?sn=device-001`
- 配网　`#/pages/provision/index?sn=device-001`
- 素材编辑 `#/pkg-media/editor/index?sn=device-001`
- OTA　`#/pkg-media/ota/index?sn=device-001`

## 自动化走查（自测）

```powershell
# 1) 起后端 8098 + 预览 5188 + 模拟设备 device-001（sim3）
# 2) e2e 要求 device-001 固件 < latest：先 UPDATE device SET firmware_ver='1.58.748' WHERE sn='device-001' 并重启模拟设备
cd 05_代码\frontend
py -3.11 tests\e2e_preview.py --base http://127.0.0.1:5188
# 结果：evidence/e2e_result.json（ok=true，15/15），截图 evidence/01..15_*.png；失败退 1 并留 fail_*.png
```

15 步覆盖：01 首页列表 / 02 我的页脱敏+统计 / 03 公开页·未登录失败态 / 04 受保护页·未登录 reLaunch / 05 设备详情 WS 实时 / 06 参数越界拦截 / 07 参数下发 ACK / 08 选图+压缩+canvas 预览 / 09 导出 4:3 1080×810 ≤200KB / 10 translate 动画预览 / 11 保存并下发 / 12 OTA 发现新版本 / 13 OTA 成功链路 / 14 OTA 回滚分支 / 15 运行时与 console 零错。最近一次结果见 `evidence/e2e_result.json`。

## 环境变量 / 配置

- 接口基址 `utils/request.js` 的 `baseUrl()`：默认 `http://127.0.0.1:8098`（预览运行时同源走 5188 代理；真机需改为 HTTPS 域名并加入小程序后台 request 合法域名）。
- WebSocket `utils/ws.js`：`ws://127.0.0.1:8098/ws/device?token=<token>`。

## 诚实边界（上线前待办）

1. 本机无微信开发者工具，未做原生编译/真机走查；现有验证为「原生源码 + 自研 H5 预览运行时 + Playwright」。
2. H5 预览运行时是自研简化实现：WXSS 作用域不隔离、无导航胶囊、组件 behaviors/observers 未支持、`rpx` 按 390px 宽折算。
3. 登录走 `# MOCK:` `wx.login` 固定 code（dev001）；BLE 配网仅协议骨架（`docs/ble-protocol.md`），实走「凭证签名 + MQTT 模拟设备」。
4. 导航栏右上/下拉刷新等系统手势、真机 canvas 2d 性能未验证。