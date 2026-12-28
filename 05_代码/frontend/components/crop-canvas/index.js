// components/crop-canvas — canvas 2D 预览与裁切（D-30）
// 坐标约定：画布逻辑坐标 640×640（WXSS 显示 640rpx=320px，2x 底座）；裁切框居中，按 ratio 取 16:9 或 4:3；
// 图片以「铺满裁切框（cover）」为 scale=1，scale∈[1,3] 放大；ox/oy∈[-1,1] 表示在可平移余量内的位置。
// 越界回弹：所有位移在 clamp 到 [-1,1] 后回写，裁切框永远不会跑出图片；双指缩放取两触点距离比。
// 导出：renderExport(canvas, W, H) 以同一几何把裁切框内容干净画满目标画布（供 utils/export.js 降质重试）。
const VIEW = 640;
const FRAMES = {
  '16:9': { fw: 600, fh: 338 },
  '4:3': { fw: 600, fh: 450 }
};

function clamp(v, lo, hi) {
  if (v < lo) return lo;
  if (v > hi) return hi;
  return v;
}

Component({
  properties: {
    src: { type: String, value: '' },
    ratio: { type: String, value: '16:9' },
    scale: { type: Number, value: 1 },
    ox: { type: Number, value: 0 },
    oy: { type: Number, value: 0 }
  },
  data: { ready: false },
  lifetimes: {
    attached() { this._img = null; this._imgSrc = ''; this._geo = null; this._cssW = 320; },
    ready() { this._cssW = 320; this.draw(); }
  },
  methods: {
    frame() {
      const f = FRAMES[this.data.ratio] || FRAMES['16:9'];
      return { fx: (VIEW - f.fw) / 2, fy: (VIEW - f.fh) / 2, fw: f.fw, fh: f.fh };
    },
    /** 计算当前几何：裁切框 + 图片绘制矩形（预览/导出共用） */
    geometry() {
      const img = this._img;
      const f = this.frame();
      if (!img) return Object.assign({}, f, { dx: 0, dy: 0, dw: 0, dh: 0, maxPanX: 0, maxPanY: 0 });
      const scale = clamp(Number(this.data.scale) || 1, 1, 3);
      const base = Math.max(f.fw / img.width, f.fh / img.height);
      const dw = img.width * base * scale;
      const dh = img.height * base * scale;
      const maxPanX = Math.max(0, (dw - f.fw) / 2);
      const maxPanY = Math.max(0, (dh - f.fh) / 2);
      const ox = clamp(Number(this.data.ox) || 0, -1, 1);
      const oy = clamp(Number(this.data.oy) || 0, -1, 1);
      const cx = f.fx + f.fw / 2 + ox * maxPanX;
      const cy = f.fy + f.fh / 2 + oy * maxPanY;
      return { fx: f.fx, fy: f.fy, fw: f.fw, fh: f.fh, dx: cx - dw / 2, dy: cy - dh / 2, dw: dw, dh: dh, maxPanX: maxPanX, maxPanY: maxPanY };
    },
    getNode() {
      return new Promise((resolve, reject) => {
        this.createSelectorQuery()
          .select('#cropCanvas')
          .fields({ node: true, size: true })
          .exec((res) => {
            const r = res && res[0];
            if (!r || !r.node) { reject(new Error('找不到画布节点')); return; }
            if (r.width) this._cssW = r.width;
            const c = r.node;
            c.width = VIEW;
            c.height = VIEW;
            resolve(c);
          });
      });
    },
    loadImage(canvas) {
      const src = this.data.src;
      if (!src) return Promise.resolve(null);
      if (this._img && this._imgSrc === src) return Promise.resolve(this._img);
      return new Promise((resolve, reject) => {
        wx.getImageInfo({
          src,
          success: (info) => {
            const img = canvas.createImage();
            img.onload = () => { this._img = img; this._imgSrc = src; resolve(img); };
            img.onerror = () => reject(new Error('图片加载失败，请重选'));
            img.src = info.path || src;
          },
          fail: (err) => reject(new Error('图片信息读取失败：' + ((err && err.errMsg) || '')))
        });
      });
    },
    paintPreview(canvas) {
      const ctx = canvas.getContext('2d');
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, VIEW, VIEW);
      ctx.fillStyle = '#0b1220';
      ctx.fillRect(0, 0, VIEW, VIEW);
      const g = this.geometry();
      this._geo = g;
      if (!this._img) {
        ctx.fillStyle = '#94a3b8';
        ctx.font = '26px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText('尚未选择图片', VIEW / 2, VIEW / 2);
        return;
      }
      ctx.save();
      ctx.beginPath();
      ctx.rect(g.fx, g.fy, g.fw, g.fh);
      ctx.clip();
      ctx.drawImage(this._img, g.dx, g.dy, g.dw, g.dh);
      ctx.restore();
      // 裁切框外遮罩（上/下/左/右四块）
      ctx.fillStyle = 'rgba(15,23,42,0.58)';
      ctx.fillRect(0, 0, VIEW, g.fy);
      ctx.fillRect(0, g.fy + g.fh, VIEW, VIEW - g.fy - g.fh);
      ctx.fillRect(0, g.fy, g.fx, g.fh);
      ctx.fillRect(g.fx + g.fw, g.fy, VIEW - g.fx - g.fw, g.fh);
      // 九宫格参考线 + 外框
      ctx.strokeStyle = 'rgba(255,255,255,0.35)';
      ctx.lineWidth = 1.5;
      for (let i = 1; i <= 2; i++) {
        ctx.beginPath(); ctx.moveTo(g.fx + (g.fw * i) / 3, g.fy); ctx.lineTo(g.fx + (g.fw * i) / 3, g.fy + g.fh); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(g.fx, g.fy + (g.fh * i) / 3); ctx.lineTo(g.fx + g.fw, g.fy + (g.fh * i) / 3); ctx.stroke();
      }
      ctx.strokeStyle = '#ffffff';
      ctx.lineWidth = 3;
      ctx.strokeRect(g.fx, g.fy, g.fw, g.fh);
    },
    draw() {
      return this.loadImageSafe()
        .then((canvas) => { if (canvas) this.paintPreview(canvas); return canvas; })
        .catch((e) => { if (this.triggerEvent) this.triggerEvent('error', { message: e.message || '绘制失败' }); });
    },
    loadImageSafe() {
      return this.getNode().then((canvas) => {
        if (!this.data.src) { this._img = null; this._imgSrc = ''; this.paintPreview(canvas); return null; }
        return this.loadImage(canvas).then(() => { this.paintPreview(canvas); return canvas; });
      });
    },
    /** 导出用：把裁切框内容干净画满 W×H 画布（不含遮罩/参考线） */
    renderExport(canvas, W, H) {
      canvas.width = W;
      canvas.height = H;
      const ctx = canvas.getContext('2d');
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(0, 0, W, H);
      if (!this._img) return;
      const g = this.geometry();
      const k = W / g.fw;
      ctx.save();
      ctx.scale(k, k);
      ctx.translate(-g.fx, -g.fy);
      ctx.drawImage(this._img, g.dx, g.dy, g.dw, g.dh);
      ctx.restore();
    },
    // ---- 手势：单指拖拽（位移）/ 双指捏合（缩放）----
    onTouchStart(e) {
      const ts = (e && e.touches) || [];
      if (!ts.length) return;
      if (ts.length === 1) {
        this._drag = { x: ts[0].clientX, y: ts[0].clientY, ox: this.data.ox, oy: this.data.oy };
        this._pinch = null;
      } else if (ts.length >= 2) {
        const dx = ts[0].clientX - ts[1].clientX;
        const dy = ts[0].clientY - ts[1].clientY;
        this._pinch = { dist: Math.sqrt(dx * dx + dy * dy) || 1, scale: Number(this.data.scale) || 1 };
        this._drag = null;
      }
    },
    onTouchMove(e) {
      const ts = (e && e.touches) || [];
      const g = this._geo || this.geometry();
      if (ts.length === 1 && this._drag) {
        // 屏幕像素 → 画布坐标（640 宽），再映射到 [-1,1] 可平移区间
        const factor = VIEW / (this._cssW || 320);
        const dxCan = (ts[0].clientX - this._drag.x) * factor;
        const dyCan = (ts[0].clientY - this._drag.y) * factor;
        const next = {
          ox: clamp(this._drag.ox + (g.maxPanX > 0 ? dxCan / g.maxPanX : 0), -1, 1),
          oy: clamp(this._drag.oy + (g.maxPanY > 0 ? dyCan / g.maxPanY : 0), -1, 1)
        };
        this.triggerEvent('change', next);
      } else if (ts.length >= 2 && this._pinch) {
        const dx = ts[0].clientX - ts[1].clientX;
        const dy = ts[0].clientY - ts[1].clientY;
        const dist = Math.sqrt(dx * dx + dy * dy) || 1;
        const next = { scale: clamp((this._pinch.scale * dist) / this._pinch.dist, 1, 3) };
        this.triggerEvent('change', next);
      }
    },
    onTouchEnd(e) {
      const ts = (e && e.touches) || [];
      if (!ts.length) { this._drag = null; this._pinch = null; }
    }
  }
});