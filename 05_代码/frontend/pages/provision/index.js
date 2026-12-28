// pages/provision — 配网页（D-06；L2 配网 → 设备上线）
// 4 步进度：连接热点 → 写入凭证 → 等待上线 → 上线成功。
// 流程：签发设备凭证（secret 仅本次显示）→ 本地计算 HMAC 签名（不把 WiFi 密码发给后端）→
// POST /api/devices/provision（白名单 + 设备签名头）→ 轮询 GET /api/devices/{sn} 直到 online=1 或 30s 超时。
// 失败：2002 凭证/签名错、2003 30s 未上线、设备不存在 1004、空密码前端拦截；重试最多 2 次且每次重发 nonce。
const http = require('../../utils/request.js');
const auth = require('../../utils/auth.js');
const crypto = require('../../utils/crypto.js');
const util = require('../../utils/util.js');
const app = getApp();

const STEPS = ['连接热点', '写入凭证', '等待上线', '上线成功'];
const POLL_INTERVAL_MS = 1500;
const POLL_MAX = 20; // 20 × 1.5s = 30s，对齐后端 Redis 配网会话 TTL 30s

function codeText(code) {
  const map = {
    '1001': '参数有误（1001）：请检查 SSID 与 WiFi 密码是否为空',
    '1004': '设备不存在（1004）：请检查 SN 是否正确',
    '2002': '设备凭证或签名错误（2002）：请重新签发凭证后再试',
    '2003': '配网超时（2003）：30 秒内设备未上线，请确认模拟设备已启动'
  };
  return map[String(code)] || ('配网失败（' + code + '）');
}

Page({
  data: {
    sn: 'device-001',
    standalone: false,
    ready: false,
    steps: STEPS,
    stepIndex: 0,
    percent: 0,
    status: 'active',
    busy: false,
    statusHint: '填写 WiFi 与设备凭证后开始配网',
    form: { ssid: '', password: '', nonce: '' },
    fieldError: '',
    credentialSecret: '',
    credentialBusy: false,
    credentialIssuedAt: '',
    errorCode: '',
    errorText: '',
    retryCount: 0,
    maxRetry: 2,
    online: false
  },

  onLoad(query) {
    const q = query || {};
    const standalone = (typeof getCurrentPages === 'function') && getCurrentPages().length <= 1;
    this.setData({ sn: q.sn || 'device-001', standalone: standalone, 'form.nonce': util.nonce(16) });
    app.requireLogin('provision').then(() => {
      this.setData({ ready: true });
      this.checkOnline();
    }).catch((e) => {
      this.setData({ ready: true, errorCode: 'LOGIN', errorText: util.errText(e) });
    });
  },

  onUnload() { this.stopPoll(); },

  goHome() {
    wx.switchTab({ url: '/pages/index/index' });
  },

  onFieldInput(e) {
    const field = e.currentTarget.dataset.field;
    const patch = {};
    patch['form.' + field] = e.detail.value;
    if (field === 'ssid' || field === 'password') patch.fieldError = '';
    this.setData(patch);
  },

  onSnInput(e) {
    this.setData({ sn: e.detail.value, online: false });
  },

  refreshNonce() {
    this.setData({ 'form.nonce': util.nonce(16) });
  },

  async issueCredential() {
    const sn = String(this.data.sn || '').trim();
    if (!sn) { this.setData({ fieldError: '请先填写设备 SN' }); return; }
    this.setData({ credentialBusy: true, fieldError: '' });
    try {
      const d = await http.post('/api/devices/' + encodeURIComponent(sn) + '/credential/issue', {}, { retry: 0 });
      this.setData({ credentialSecret: d.secret || '', credentialIssuedAt: util.formatTime(d.issuedAt), credentialBusy: false });
      wx.showToast({ title: '凭证已签发（仅本次显示）', icon: 'none' });
    } catch (e) {
      this.setData({ credentialBusy: false, fieldError: util.errText(e) });
    }
  },

  validate() {
    const f = this.data.form;
    if (!String(this.data.sn || '').trim()) return { ok: false, msg: '请填写设备 SN' };
    if (!String(f.ssid || '').trim()) return { ok: false, msg: '请输入 WiFi 名称（SSID）' };
    if (!String(f.password || '').trim()) return { ok: false, msg: 'WiFi 密码不能为空（空密码会被后端拒绝 1001）' };
    if (!String(this.data.credentialSecret || '').trim()) return { ok: false, msg: '请先点「签发设备凭证」获取 secret' };
    return { ok: true, msg: '' };
  },

  async start() {
    if (this.data.busy) return;
    const v = this.validate();
    if (!v.ok) {
      this.setData({ errorCode: '1001', errorText: v.msg, fieldError: v.msg, status: 'active' });
      wx.showToast({ title: '请先补全必填项', icon: 'none' });
      return;
    }
    this.stopPoll();
    const sn = String(this.data.sn).trim();
    let nonce = this.data.form.nonce || util.nonce(16);
    this.setData({
      busy: true, status: 'active', stepIndex: 0, percent: 8, errorCode: '', errorText: '', fieldError: '',
      statusHint: '第 1 步：连接设备热点…', 'form.nonce': nonce
    });
    try {
      // 第 1 步：连接热点（BLE/AP 为演示步骤；开发者工具不支持真机蓝牙 → 走 MQTT 模拟，见 utils/ble.js）
      await util.sleep(300);
      this.setData({ stepIndex: 1, percent: 34, statusHint: '第 2 步：本地签名并写入凭证（WiFi 密码不离开本机）…' });
      await util.sleep(300);
      const ts = Date.now();
      const key = crypto.sha256Hex(this.data.credentialSecret);
      const sign = crypto.hmacSha256Hex(key, sn + String(ts) + nonce);
      await http.request({
        url: '/api/devices/provision',
        method: 'POST',
        data: { sn: sn },
        header: { 'X-Device-Id': sn, 'X-Timestamp': String(ts), 'X-Nonce': nonce, 'X-Sign': sign },
        auth: false,
        retry: 0,
        showLoading: false
      });
      this.setData({ stepIndex: 2, percent: 66, statusHint: '第 3 步：已下发配网指令，等待设备上线（30 秒内）…' });
      const ok = await this.pollOnline(sn);
      if (ok) {
        this.setData({ stepIndex: 3, percent: 100, status: 'success', busy: false, online: true, statusHint: '第 4 步：上线成功，设备已可接受指令' });
        wx.showToast({ title: '上线成功', icon: 'success' });
      } else {
        this.fail('2003');
      }
    } catch (e) {
      const code = e && e.code != null ? String(e.code) : '5002';
      this.fail(code, e);
    }
  },

  pollOnline(sn) {
    return new Promise((resolve) => {
      let n = 0;
      this.pollTimer = setInterval(async () => {
        n += 1;
        try {
          const d = await http.get('/api/devices/' + encodeURIComponent(sn), null, { showLoading: false, retry: 0 });
          if (d && (d.online === 1 || d.online === true)) {
            this.stopPoll();
            resolve(true);
            return;
          }
        } catch (err) { /* 轮询失败继续，直到 30s 超时 */ }
        if (n >= POLL_MAX) {
          this.stopPoll();
          resolve(false);
        }
      }, POLL_INTERVAL_MS);
    });
  },

  stopPoll() {
    if (this.pollTimer) { clearInterval(this.pollTimer); this.pollTimer = null; }
  },

  fail(code, err) {
    const base = codeText(code);
    const extra = err && err.message && !base.includes(err.message) ? '：' + err.message : '';
    const text = base + extra;
    this.setData({ busy: false, status: 'failed', errorCode: code, errorText: text, statusHint: '配网未成功，可修正后重试（每次重试会换新 nonce）' });
  },

  async retry() {
    if (this.data.busy) return;
    if (this.data.retryCount >= this.data.maxRetry) {
      wx.showToast({ title: '最多重试 2 次，已用完', icon: 'none' });
      return;
    }
    this.setData({ retryCount: this.data.retryCount + 1, 'form.nonce': util.nonce(16), errorCode: '', errorText: '', fieldError: '' });
    await this.start();
  },

  async checkOnline() {
    try {
      const d = await http.get('/api/devices/' + encodeURIComponent(String(this.data.sn || '').trim()), null, { showLoading: false, retry: 0 });
      const online = d && (d.online === 1 || d.online === true);
      const patch = { online: online };
      if (online) { patch.stepIndex = 3; patch.percent = 100; patch.status = 'success'; patch.statusHint = '该设备当前在线'; }
      this.setData(patch);
    } catch (e) { /* 设备不存在/未登录不阻塞表单展示 */ }
  }
});