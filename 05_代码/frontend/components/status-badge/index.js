// components/status-badge — 在线/状态徽标（D-11）
// props: online(Number|Boolean|null) / status(String: '' | 'upgrading' | 'ota')
// 映射：online=1/true → 在线（绿）；online=0/false → 离线（灰）；status=upgrading/ota → 升级中（蓝）；
// 未知 status/未传 → 灰 + 「未知」。心跳过期由后端 online（Redis 30s 在线键）体现，前端不重算。
Component({
  properties: {
    online: { type: null, value: null },
    status: { type: String, value: '' }
  }
});