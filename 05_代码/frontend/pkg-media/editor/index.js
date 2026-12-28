// pkg-media/editor — 素材编辑页（D-07 / D-29~D-32；L5 素材上传 → canvas 编辑 → 导出 → 保存并下发）
// 链路：选图（wx.chooseMedia）→ 两档压缩（utils/image.js）→ canvas 2D 裁切（components/crop-canvas）→
// 导出（utils/export.js：≤1080px、≤200KB，超 200KB 降质重试 1 次）→ fade/translate 动画预览（200–2000ms）→
// 保存（POST /api/assets multipart）→ 保存并下发（POST /api/assets/{id}/deploy）。
const http = require('../../utils/request.js');
const auth = require('../../utils/auth.js');
const util = require('../../utils/util.js');
const imageUtil = require('../../utils/image.js');
const exporter = require('../../utils/export.js');
const app = getApp();

function animLabel(type) {
  return type === 'translate' ? '位移动画' : '淡入动画';
}

Page({
  data: {
    sn: 'device-001',
    standalone: false,
    ready: false,
    error: '',
    source: null,
    ratio: '16:9',
    scale: 1,
    ox: 0,
    oy: 0,
    animType: 'fade',
    durationMs: 500,
    previewPath: '',
    previewMode: 'before',
    animPlaying: false,
    exporting: false,
    exported: null,
    exportError: '',
    saving: false,
    saved: null,
    deployBusy: false,
    deployResult: null,
    assets: [],
    assetsError: ''
  },

  onLoad(query) {
    const q = query || {};
    const standalone = (typeof getCurrentPages === 'function') && getCurrentPages().length <= 1;
    this.setData({ sn: q.sn || 'device-001', standalone: standalone });
    app.requireLogin('editor').then(() => {
      this.setData({ ready: true });
      this.loadAssets();
    }).catch((e) => this.setData({ error: util.errText(e) }));
  },

  goHome() {
    wx.switchTab({ url: '/pages/index/index' });
  },

  crop() {
    try { return this.selectComponent('#crop'); } catch (e) { return null; }
  },

  redraw() {
    const c = this.crop();
    if (c) c.draw();
  },

  async chooseImage() {
    if (this.data.exporting) return;
    try {
      const r = await imageUtil.chooseAndCompress();
      if (!r) return; // 用户取消：不报错、保持编辑态
      this.setData({
        source: r, previewPath: r.path, previewMode: 'before', exported: null, exportError: '',
        saved: null, deployResult: null, ratio: '16:9', scale: 1, ox: 0, oy: 0, animType: 'fade', durationMs: 500
      }, () => this.redraw());
      if (r.warn) wx.showToast({ title: r.warn, icon: 'none' });
    } catch (e) {
      wx.showToast({ title: util.errText(e), icon: 'none' });
    }
  },

  onRatioTap(e) {
    const ratio = e.currentTarget.dataset.ratio;
    if (ratio === this.data.ratio) return;
    // 切换比例：重置缩放与位移，裁切框按新比例居中；越界由组件 clamp 回弹
    this.setData({ ratio: ratio, scale: 1, ox: 0, oy: 0, exported: null, previewMode: 'before', previewPath: this.data.source ? this.data.source.path : '' }, () => this.redraw());
  },

  onCropChange(e) {
    const d = e.detail || {};
    const patch = {};
    if (d.scale != null) patch.scale = Math.round(Number(d.scale) * 100) / 100;
    if (d.ox != null) patch.ox = Math.round(Number(d.ox) * 100) / 100;
    if (d.oy != null) patch.oy = Math.round(Number(d.oy) * 100) / 100;
    this.setData(patch, () => this.redraw());
  },

  onScaleSlider(e) { this.setData({ scale: Number(e.detail.value) }, () => this.redraw()); },
  onOxSlider(e) { this.setData({ ox: Number(e.detail.value) / 100 }, () => this.redraw()); },
  onOySlider(e) { this.setData({ oy: Number(e.detail.value) / 100 }, () => this.redraw()); },

  onAnimType(e) {
    const t = e.currentTarget.dataset.type;
    if (t !== 'fade' && t !== 'translate') return;
    this.setData({ animType: t });
  },

  onDurationChange(e) {
    // 时长钳制到 200–2000ms；非法值回到默认 500
    let v = Number(e.detail.value);
    if (isNaN(v)) v = 500;
    v = Math.round(util.clamp(v, 200, 2000));
    this.setData({ durationMs: v });
  },

  playAnim(e) {
    const mode = e && e.currentTarget && e.currentTarget.dataset ? e.currentTarget.dataset.mode : e;
    if (!this.data.previewPath) { wx.showToast({ title: '请先选择图片', icon: 'none' }); return; }
    if (mode === 'after' && !this.data.exported) { wx.showToast({ title: '请先导出后再预览导出结果', icon: 'none' }); return; }
    const path = mode === 'after' ? this.data.exported.path : this.data.source.path;
    this.setData({ previewPath: path, previewMode: mode, animPlaying: false });
    setTimeout(() => { this.setData({ animPlaying: true }); }, 60);
    if (this.animTimer) clearTimeout(this.animTimer);
    this.animTimer = setTimeout(() => { this.setData({ animPlaying: false }); }, this.data.durationMs + 100);
  },

  async doExport() {
    if (this.data.exporting || !this.data.source) return;
    const c = this.crop();
    if (!c) { wx.showToast({ title: '画布尚未就绪', icon: 'none' }); return; }
    this.setData({ exporting: true, exportError: '' });
    try {
      await c.draw(); // 确保图片已加载
      const size = exporter.exportSize(this.data.ratio);
      const canvas = await c.getNode();
      const rec = await exporter.exportAsset({
        canvas: canvas,
        width: size.width,
        height: size.height,
        render: (cv, w, h) => c.renderExport(cv, w, h)
      });
      await c.draw(); // 画布恢复预览
      rec.sizeKB = Math.round(rec.sizeBytes / 1024);
      this.setData({ exporting: false, exported: rec, previewPath: rec.path, previewMode: 'after' },
        () => wx.showToast({ title: '导出 ' + rec.width + '×' + rec.height + ' / ' + Math.round(rec.sizeBytes / 1024) + 'KB', icon: 'none' }));
    } catch (e) {
      await c.draw();
      this.setData({ exporting: false, exportError: util.errText(e), previewPath: this.data.source.path, previewMode: 'before' });
      wx.showToast({ title: util.errText(e), icon: 'none' });
    }
  },

  async loadAssets() {
    try {
      const data = await http.get('/api/assets', { page: 1, size: 5 }, { showLoading: false });
      const base = http.baseUrl();
      const items = (data.items || []).map((a) => ({
        id: a.id, ratio: a.ratio, width: a.width, height: a.height, sizeBytes: a.sizeBytes,
        thumbFull: base + a.thumbUrl, animType: a.anim ? a.anim.type : '', durationMs: a.anim ? a.anim.durationMs : 0,
        createdText: util.formatTime(a.createdAt)
      }));
      this.setData({ assets: items, assetsError: '' });
    } catch (e) {
      this.setData({ assetsError: util.errText(e) });
    }
  },

  async save(deployAfter) {
    if (this.data.saving) return null;
    if (!this.data.exported) { wx.showToast({ title: '请先点「导出」生成合规图片', icon: 'none' }); return null; }
    this.setData({ saving: true, saved: null, deployResult: null });
    try {
      const data = await http.upload('/api/assets', this.data.exported.path, {
        ratio: this.data.ratio,
        animType: this.data.animType,
        durationMs: String(this.data.durationMs)
      }, { retry: 0 });
      this.setData({ saving: false, saved: data });
      wx.showToast({ title: '已保存到素材库', icon: 'success' });
      this.loadAssets();
      if (deployAfter) await this.deploy(data.id);
      return data;
    } catch (e) {
      this.setData({ saving: false });
      wx.showToast({ title: util.errText(e), icon: 'none' });
      return null;
    }
  },

  onSave() { this.save(false); },
  onSaveAndDeploy() { this.save(true); },

  async deploy(assetId) {
    if (this.data.deployBusy) return;
    if (!assetId) return;
    const messageId = util.uuid();
    this.setData({ deployBusy: true, deployResult: { messageId: messageId, status: 'pending', text: '正在下发素材到 ' + this.data.sn + ' …', cls: 'info' } });
    try {
      const data = await http.post('/api/assets/' + assetId + '/deploy', { sn: this.data.sn, messageId: messageId }, { retry: 0 });
      const status = (data && data.status) || 'pending';
      this.applyDeploy(messageId, status);
      let n = 0;
      const timer = setInterval(async () => {
        n += 1;
        try {
          const c = await http.get('/api/commands/' + encodeURIComponent(messageId), null, { showLoading: false, retry: 0 });
          this.applyDeploy(messageId, c.status);
          if (c.status === 'acked' || c.status === 'timeout' || c.status === 'failed') { clearInterval(timer); this.setData({ deployBusy: false }); }
        } catch (e) { /* 忽略单次轮询失败 */ }
        if (n >= 10) { clearInterval(timer); this.setData({ deployBusy: false }); }
      }, 1000);
    } catch (e) {
      this.setData({ deployBusy: false, deployResult: { messageId: messageId, status: 'failed', text: util.errText(e), cls: 'error' } });
      wx.showToast({ title: util.errText(e), icon: 'none' });
    }
  },

  applyDeploy(messageId, status) {
    const cur = this.data.deployResult;
    if (!cur || cur.messageId !== messageId) return;
    const map = { acked: '设备已确认，当前素材已更新', timeout: 'ACK 超时：设备未确认（可查看设备指令日志）', failed: '下发失败（设备离线或参数错误）', pending: '已下发，等待设备确认…' };
    const cls = status === 'acked' ? 'ok' : (status === 'failed' ? 'error' : (status === 'timeout' ? 'warn' : 'info'));
    this.setData({ deployResult: Object.assign({}, cur, { status: status, text: map[status] || status, cls: cls }) });
  },

  goDevice() { wx.navigateTo({ url: '/pages/device/index?sn=' + encodeURIComponent(this.data.sn) }); }
});