// components/progress-bar — 进度条（D-12）
// props: percent(0..100，越界钳制) / status('active'|'success'|'failed'|'rollback') / label(说明文字)
// failed / rollback → 红色 + 失败文案；成功 → 绿色。CSS 过渡让进度平滑递增。
Component({
  properties: {
    percent: { type: Number, value: 0 },
    status: { type: String, value: 'active' },
    label: { type: String, value: '' }
  }
});