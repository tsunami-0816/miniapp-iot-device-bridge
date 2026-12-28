# 前端 UI 质量报告（R23 · 4.4）

> 检测对象：`http://127.0.0.1:5188`（自研 H5 预览运行时，首页 `pages/index/index` 已登录态）
> 检测命令：`py -3.11 scripts\design_quality_check.py --url http://127.0.0.1:5188 --json projects/miniapp-iot-device-bridge/06_冒烟/前端UI质量报告.json`
> 检测时间：2026-12-25 11:00 前后（第 6 步 · 阶段一 · 自动推进轮 白天40）
> 原始 JSON：`06_冒烟/前端UI质量报告.json`（总计 6 条，组件库默认配色降级 0 条）

## 汇总

| 级别 | 数量 | 是否阻塞冒烟 | 处置 |
|---|---|---|---|
| 🔴 error（阻塞） | 0 | — | — |
| 🟡 warning（需修） | 6 | 不阻塞 | 普通模式 → P2 记台账 **Q-023**，deferred |
| 🔵 advisory（建议） | 0 | 不阻塞 | — |

分类：quality（质量）warning 2 条 · slop（套路感）warning 4 条。

## 问题列表

| # | 规则 | 类别 | 位置（selector） | 摘要 | 处置 |
|---|---|---|---|---|---|
| 1 | low-contrast | quality | `div.mp-view:nth-of-type(1) > div.faint.mp-view` | 2.3:1（需 4.5:1）— 文字 `#9ca3af` 在 `#f4f5f7` 上（另有 2 处） | 真问题（P2，Q-023；改 `.faint` 前景色即可） |
| 2 | side-tab | slop | `div.device-card`（首页第 1 张卡） | `border-left: 4px` + `border-radius: 10.4px`：圆角盒子单边竖条强调 | 真问题（P2，Q-023；设计系统样式） |
| 3 | nested-cards | slop | `div.device-card`（含内部 `device-card__metrics` 卡中卡） | 卡片里再套卡片（另有 2 处） | 真问题（P2，Q-023） |
| 4 | low-contrast | quality | `div.device-card__foot > span.faint` | 2.5:1（需 4.5:1）— 文字 `#9ca3af` 在 `#ffffff` 上（另有 11 处） | 真问题（P2，Q-023；同 #1 根因） |
| 5 | side-tab | slop | `div.device-card`（首页第 2 张卡） | 同 #2 | 同 #2（同根因，一处样式） |
| 6 | side-tab | slop | `div.device-card.device-card--online` | 同 #2（在线态卡片） | 同 #2（同根因） |

> 注：#2/#5/#6 为同一 CSS 规则（`.device-card` 左侧 4px 强调条）在 3 张卡片上的重复命中；#1/#4 为同一 `.faint` 次级文字色对比度不足的两组落点。去重后实为 **3 个**问题点：`.faint` 对比度、`.device-card` 左边条、卡片嵌套。

## 结论

- **不阻塞冒烟**（error 0 条，功能主流程不受影响）。
- 3 个去重问题点全部为样式层面的观感/可读性问题，按普通模式（非精修）记入 `_问题台账.md` **Q-023（P2，deferred）**，留第 9 步精修或后续迭代处理；第 9 步若要提视觉，优先把 `.faint` 文字色从 `#9ca3af` 加深一档（对 `#f4f5f7` / `#ffffff` 均达到 ≥4.5:1）即可一次消掉 2 条 warning。