# taste 审美检测报告（R23 · taste 子项 · 4.5）

> 检测对象：`http://127.0.0.1:5188`（自研 H5 预览运行时，首页 `pages/index/index` 已登录态）
> 检测命令：`py -3.11 scripts\design_taste_gate.py --url http://127.0.0.1:5188 --project miniapp-iot-device-bridge --project-type b2b-admin --app --json projects/miniapp-iot-device-bridge/06_冒烟/taste审美检测报告.json`
> 检测时间：2026-12-25 11:00 前后（第 6 步 · 阶段一 · 自动推进轮 白天40）
> 视口：1440×900（桌面）/ 768×1024 / 390×844（手机）；脚本退出码恒 0（**软观察期，不阻塞**）；inspect 内部判定 returncode=1
> 原始 JSON：`06_冒烟/taste审美检测报告.json`；已自动记入 `WORKFLOW_taste_gate_观察.md`

## 汇总

inspect 未过白名单条目共 **8 条**（脚本打印口径「FAIL 项 8 条」），按 JSON 的 level 拆分为：**FAIL 4 条 + WARN 4 条**。
逐条人工标注结果：**真问题 3 / 误报 5**。

| # | 规则 id | level | 命中视口 | 摘要 | 判定 | 说明 / 处置 |
|---|---|---|---|---|---|---|
| 1 | contrast | FAIL | 1440 / 768 / 390 | 文字不可读：`账号 mock_o••••1c92 · 共 3 台` 2.3:1（`#9ca3af` on `#f4f5f7`）、`已加载全部 3 台设备` 2.3:1、`最近刷新：…` 2.3:1、`最近上报：—` 2.5:1（`#9ca3af` on `#ffffff`） | **真问题** | 与《前端UI质量报告》low-contrast 同根因（`.faint` 次级文字色偏浅）→ 台账 **Q-024**（P3，deferred，普通模式）；第 9 步加深一档即可 |
| 2 | font-count | WARN | 1440 / 768 / 390 | 3 种字体：`-apple-system`、`PingFang SC`、`ui-monospace` | 误报 | 不是自选 webfont 混排：`-apple-system` / `PingFang SC` 是系统字体回退链（同一 `font-family` 栈），`ui-monospace` 只用于 `device-001` 等设备 SN 等宽显示（小程序原生的合理用法） |
| 3 | hero-void | WARN | 1440 | 首屏 29% 是一块空块（480×780 at 0,120） | 误报 | 1440 桌面视口里 480 宽的手机预览壳居中，两侧是预览外壳的背景，不是页面内容；390 手机视口 filled=1.0、无空块。小程序只面向手机屏 |
| 4 | heavy-shadow | FAIL | 1440 / 768 | 1 个面板投影过重：`rgba(0,0,0,0.55) 0px 18px 50px 0px` | 误报 | 命中的是 `div#mp-shell`（自研 H5 预览外壳的「手机悬浮投影」），不属于小程序页面 WXSS；真机/开发者工具里没有这个元素 |
| 5 | tabular | WARN | 1440 / 768 / 390 | 0% 数字使用等宽数字（tabular numerals） | **真问题** | 数值/版本号/时间建议 `font-variant-numeric: tabular-nums`，刷数字时不跳动 → 台账 **Q-024**（P3，deferred） |
| 6 | tiny-text | WARN | 1440 / 768 / 390 | 72% 文字小于 13px（页面字号 11/12/13/15/17/23） | **真问题** | H5 预览按 390 折算 rpx，副文案多为 12.5px（偏小）；真机 375 宽约 12.5px 等价。→ 台账 **Q-024**（P3，deferred；第 9 步可把副文案提一档） |
| 7 | no-title | FAIL | 1440 / 768 / 390 | 屏幕没有 h1 | 误报 | 小程序页面的标题在原生导航栏（`app.json` `navigationBarTitleText: 设备桥` + 各页 `wx.setNavigationBarTitle`），WXML 不用 `<h1>` 语义标签；预览壳不渲染原生导航栏所以未检出 |
| 8 | edge-text | FAIL | 390 | 1 处文字距屏幕左边 0px：`原生小程序源码 · 自研 H5 预览运行时（仅本地走查用，不等于…）` | 误报 | 这是预览外壳底部免责声明条（`#mp-foot`），不是小程序页面内容；390 视口下小程序页面文字左边距 15px 正常 |

## 误报的可加白名单线索（供 step11）

- `heavy-shadow` / `edge-text` / `hero-void`：命中的是 H5 预览外壳（`#mp-shell` 手机投影、`#mp-foot` 免责条、1440 桌面居中留白），后续同类「自研 H5 预览壳」项目均可直接按「预览外壳元素不判」处理。
- `no-title`：小程序原生导航栏承载页面标题，WXML 无 h1（与 react-taro / uniapp 两个项目同结论）。
- `font-count`：系统字体回退链 + 等宽数字/SN，不算自选字体混排。

## 结论

- **当前不阻塞**（软观察期，脚本恒 exit 0）。真问题 3 条均为 P3 观感/可读性（对比度、等宽数字、副文案字号），已记 **Q-024（P3，deferred）**，留第 9 步精修视觉验收。
- 视觉三项（设计方向对照 / 首屏完整性 / 动效存在）按 P12 不算「已确认」，留给第 9 步精修视觉验收或 step5B 的 taste 报告，不得用「主流程已通」顶替。
- 观察表 `WORKFLOW_taste_gate_观察.md` 的 miniapp-iot-device-bridge 行已回填：**真问题 3 / 误报 5** + 备注。