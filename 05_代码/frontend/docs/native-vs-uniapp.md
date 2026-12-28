# 原生小程序 vs uni-app / Taro 选型说明（对应任务 T05，映射 D-01 / D-36）

> 落盘位置说明：`04_任务拆解与开发规范.md` §5 G2 表把 `05_代码/docs/**` 列为 5B out_of_scope，但 T05/T09 的产物清单写的是 `05_代码/docs/native-vs-uniapp.md`、`perf-compat.md`、`ble-protocol.md`，两者存在范围冲突。本轮按 G2 的 `files_in_scope = 05_代码/frontend/**` 落盘在 `05_代码/frontend/docs/`，内容与文件名保持一致；已在 `前端开发实现文档.md` 与 `_问题台账.md`（P2）登记该路径差异。

## 1. 结论（一句话）

本项目**采用微信小程序原生框架（WXML / WXSS / JS，基础库 3.4.0）**，不引入 uni-app / Taro：架构文档已明确「微信小程序原生 WXML/WXSS/JS，明确不用 uni-app/Taro，前端端口不分配」；项目只有微信一端、无跨端诉求，原生方案包体最小、无额外构建链、B 端工具型界面（设备列表/详情/配网/素材/OTA）组件需求简单，自己写 4 个组件即够。

## 2. 备选方案对比

| 维度 | 原生小程序（选定） | uni-app（Vue3 + Vite） | Taro（React） |
|---|---|---|---|
| 端覆盖 | 仅微信小程序 | H5 / 微信 / App / 支付宝等多端 | 微信 / H5 / 支付宝 / RN 等多端 |
| 架构约束 | 与架构文档一致（明确要求原生） | 违反「明确不用 uni-app/Taro」 | 违反 |
| 包体/运行时 | 无框架运行时，页面即源码；本项目打包后 53 个文件、约 125KB（未压缩） | 附带 Vue 运行时与编译产物，通常多 100–300KB | 附带 React 运行时与 polyfill，体积更大 |
| 构建链 | 零 npm 依赖；`tools/build.mjs` 纯 Node 校验+拷贝，`npm install` 无网也能成功 | 依赖 vite / uni 插件链，需联网装依赖、受 Node 版本与插件版本约束 | 依赖 @tarojs/cli 全家桶，链更重 |
| 组件复用 | 微信原生组件 + 自写 4 个组件（status-badge / device-card / progress-bar / crop-canvas） | 生态组件多，但样式与事件模型要二次适配 | 生态多，但 Taro 的 canvas 2d / 自定义组件透传有额外坑 |
| canvas 2d / 蓝牙 BLE / WebSocket | 直接用 `type="2d"`、`wx.openBluetoothAdapter`、`wx.connectSocket`，无中间层 | 需经 uni 条件编译与 API 映射，canvas 2d 节点获取路径不同 | 需 Taro 适配层，canvas 2d 需额外 polyfill |
| 多端发布 | 不支持（也不需要） | 支持 | 支持 |
| 团队/排期 | 单端 B 端工具，6 页 + 4 组件，工作量可控 | 多端需求不存在时是纯成本 | 同左 |

## 3. 为什么不为了「H5 预览」改选 uni-app

本机没有微信开发者工具（`cli.bat` 不存在，常见安装路径均为空），无法直接编译预览 `.wxml`。备选思路是引入 uni-app 出 H5 版本来走查，但这会把产品代码从原生改写成 Vue，与架构约束冲突、且交付物不再是「可导入开发者工具的原生小程序包」。

最终做法：**交付物仍是原生小程序源码与原生包（`dist/mp-weixin`）**；另外在 `05_代码/frontend/tools/` 写了一套**零依赖的 H5 预览运行时**（`wxml.mjs` 解析 WXML、`runtime.js` 实现 App/Page/Component/setData/事件/组件/`wx.*` shim、`serve.mjs` 起本地预览并同源代理 `/api`、`/files` 到 8098），只用于本机自动化走查与截图取证，不进入原生包、不是发布产物。其能力边界（无真机蓝牙、WXSS 作用域不隔离、rpx 按 390px 宽折算等）已在实现文档「诚实边界」写明。

## 4. 原生方案下的关键取舍

1. **不引第三方 UI 库**（如 Vant Weapp / TDesign）：页面样式集中在 `app.wxss`（CSS 变量设计令牌），按钮/输入/卡片/徽标/进度条等均为项目自有 class，避免 npm 构建与样式覆盖成本。
2. **不引状态管理库**：页面状态就地 `setData`；跨页共享仅 `app.globalData`（baseUrl / version / token / openid / guardNotice）。
3. **分包**：主包 4 页（index / mine / device / provision），媒体重的 editor / ota 放入 `pkg-media` 分包，控制主包体积。
4. **网络统一走 `utils/request.js`**（build 校验禁止页面裸调 `wx.request`）；WebSocket 统一走 `utils/ws.js`（指数退避重连 + 20s ping）。
5. **基础库最低 3.4.0**（`project.config.json` 的 `libVersion`）：依赖 `canvas type="2d"`（2.9.0+）、`wx.chooseMedia`（2.10.0+）、分包异步化未使用；实际最低可按 2.10.0 评估，本工程统一取 3.4.0。