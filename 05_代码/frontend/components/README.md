# components/ — 公共组件（4 个，原生小程序，无第三方 UI 库）

所有组件均为四件套（`index.js` / `index.json` / `index.wxml` / `index.wxss`），样式以组件名为前缀避免冲突。
页面通过各自 `index.json` 的 `usingComponents` 相对路径引用。

| 组件 | 职责（映射 D 号） | properties | 事件 | 备注 |
|---|---|---|---|---|
| `status-badge` | 在线/升级中/离线/未知 徽标（D-11） | `online`（Number\|Boolean\|null）、`status`（`''`\|`upgrading`\|`ota`） | — | 纯 WXML 三元映射：`online=1/true`→在线（绿）；`status=upgrading/ota`→升级中（蓝）；`online=0/false`→离线（灰）；其余→未知（灰） |
| `device-card` | 设备卡片（D-10） | `device`（Object：`sn/model/firmwareVer/online/signal/battery/lastSeenText`） | `tap`，`detail={sn}` | 内嵌 `status-badge`；快速连点 600ms 去重；默认 `<slot>` 为操作区（页面传入按钮，`catchtap="noop"` 阻止冒泡到整卡） |
| `progress-bar` | 进度条（D-12） | `percent`（0–100，越界钳制）、`status`（`active`\|`success`\|`failed`\|`rollback`）、`label` | — | 宽度由 `percent` 驱动，`failed/rollback` 红色 + 升级失败文案，CSS 过渡平滑递增 |
| `crop-canvas` | canvas 2d 裁切画布（D-30） | `src`、`ratio`（`16:9`\|`4:3`）、`scale`（1–3）、`ox` / `oy`（-1..1） | `change`（`detail={scale}` 或 `{ox,oy}`）、`error`（`detail={message}`） | 逻辑坐标 640×640；16:9 裁切框 600×338，4:3 为 600×450；cover 铺满为 scale=1；单指拖拽/双指捏合 + 越界 clamp 回弹；`getNode()` 取 canvas 节点、`renderExport(canvas,W,H)` 以同一几何干净画满导出画布；`draw()` 重绘预览 |

## 使用示例

```xml
<!-- pages/index/index.wxml -->
<device-card wx:for="{{devices}}" wx:key="sn" device="{{item}}" bind:tap="onDeviceTap">
  <button class="btn btn--ghost btn--sm" data-sn="{{item.sn}}" catchtap="onDeviceTap">查看详情</button>
</device-card>

<!-- pkg-media/editor/index.wxml -->
<crop-canvas id="crop" src="{{source.path}}" ratio="{{ratio}}" scale="{{scale}}" ox="{{ox}}" oy="{{oy}}" bind:change="onCropChange" />
```

## 组件约定与边界

- `device-card` 的 `tap` 是**自定义事件**（`triggerEvent('tap', {sn})`），页面用 `bind:tap` 监听；卡片内插槽按钮用 `catchtap` 自带 `data-sn`，两条路径都在 `onDeviceTap` 里兼容（`e.detail.sn || e.currentTarget.dataset.sn`）。
- `crop-canvas` 的 `change` 只上报增量字段（`{scale}` 或 `{ox,oy}`），由页面 `setData` 后回写 property 并调用 `draw()` 重绘；`renderExport` 会改 canvas 宽高为导出尺寸，导出结束页面必须再调 `draw()` 恢复 640×640 预览。
- 组件内不使用 `observers`；属性变更由页面显式调用 `draw()` 触发（原生 Component 的 properties 本身会同步到 `this.data`）。
- 在 H5 预览运行时（`tools/runtime.js`）里，组件以小写连字符标签渲染、`slot` 默认插槽可用；与微信真机的差异见 `../前端开发实现文档.md`「诚实边界」。