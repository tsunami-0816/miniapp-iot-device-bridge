// pages/device — 设备详情（D-05；L3 实时推送 + L4 参数下发）
// 实时：WS /ws/device?token= 订阅；收到 state 帧刷新在线/信号/电量/固件/当前素材；seq 跳号 → 调 snapshot 补齐；
// 断线：utils/ws.js 指数退避重连，onOpen 时拉 snapshot 补齐断线期间事件（按 seq 连续，0 丢失）。
// 下发：前端校验亮度 0-100 / 刷新间隔 10-3600（越界拦截），messageId 幂等；离线禁用；结果由 WS cmd_result 或轮询补齐。
const http = require('../../utils/request.js');
const auth = require('../../utils/auth.js');
const util = require('../../utils/util.js');
const ws = require('../../utils/ws.js');
const app = getApp();

const STATUS_TEXT = {
  acked: '设备已确认（acked）',
  timeout: 'ACK 超时，已进入重试队列（timeout）',
  failed: '下发失败（failed）',
  pending: '已下发，等待设备 ACK…',
  retrying: '设备未确认，正在重试…'
};

Page({
  data: {
    sn: '',
    standalone: false,
    ready: false,
    loading: true,
    error: '',
    device: {},
    online: false,
    wsState: 'idle',
    wsLabel: '未连接',
    form: { brightness: '60', refreshInterval: '60', carousel: true },
    formErrors: { brightness: '', refreshInterval: '' },
    submitting: false,
    lastCmd: null,
    cmdLogs: [],
    logsLoading: false,
    logsError: '',
    gapNotice: '',
    lastSeqText: '0'
  },

  onLoad(query) {
    const sn = (query && query.sn) || '';
    const standalone = (typeof getCurrentPages === 'function') && getCurrentPages().length <= 1;
    this.sn = sn;
    this.lastSeq = 0;
    this.setData({ sn: sn, standalone: standalone });
    if (!sn) {
      this.setData({ loading: false, error: '缺少设备 SN 参数' });
      return;
    }
    app.requireLogin('device').then(() => {
      this.setData({ ready: true });
      this.refresh();
      this.connectWs();
    }).catch((e) => {
      this.setData({ loading: false, error: util.errText(e) });
    });
  },

  onShow() {
    if (this.data.ready && this.data.device && this.data.device.sn) this.loadDetail(true);
  },

  onUnload() {
    this.stopPoll();
    if (this.ws) { this.ws.close(); this.ws = null; }
  },

  goHome() {
    wx.switchTab({ url: '/pages/index/index' });
  },

  connectWs() {
    const token = auth.getToken();
    if (!token) return;
    if (this.ws) { this.ws.close(); this.ws = null; }
    this.ws = ws.createDeviceSocket({
      token: token,
      onStateChange: (s) => {
        const labels = { connecting: '连接中…', online: '实时已连接', reconnecting: '重连中…', offline: '实时已断开', closed: '已关闭' };
        this.setData({ wsState: s, wsLabel: labels[s] || s });
      },
      onOpen: () => { this.loadSnapshot(); },
      onFrame: (msg) => this.handleFrame(msg)
    });
    this.ws.connect();
  },

  handleFrame(msg) {
    if (!msg || !msg.data) return;
    const d = msg.data;
    if (msg.type === 'state') {
      if (d.snapshot && Array.isArray(d.devices)) {
        const hit = d.devices.find((x) => x.sn === this.sn);
        if (hit) {
          this.lastSeq = hit.seq || this.lastSeq;
          this.applyState(hit.online, hit.state);
          this.setData({ lastSeqText: String(this.lastSeq) });
        }
        return;
      }
      if (d.sn !== this.sn) return;
      // 断线/慢消费导致 seq 跳号 → 用快照补齐（P1-2 吸收：快照带 serverSeq）
      if (typeof d.seq === 'number' && d.seq > this.lastSeq + 1) {
        const from = this.lastSeq;
        this.loadSnapshot().then((seq) => {
          this.setData({ gapNotice: '检测到状态缺口，已用快照补齐（seq ' + from + '→' + seq + '）' });
        });
        return;
      }
      if (typeof d.seq === 'number') this.lastSeq = Math.max(this.lastSeq, d.seq);
      this.applyState(d.online, d.state);
      this.setData({ lastSeqText: String(this.lastSeq) });
      return;
    }
    if (msg.type === 'cmd_result') {
      const cur = this.data.lastCmd;
      if (cur && d.messageId === cur.messageId) {
        this.applyCmdStatus(d.messageId, d.status, d.code);
        if (d.status === 'acked' || d.status === 'timeout' || d.status === 'failed') {
          this.stopPoll();
          this.loadCmdLogs();
        }
      }
    }
  },

  applyState(online, state) {
    const patch = {};
    if (typeof online === 'boolean') patch.online = online;
    const dev = Object.assign({}, this.data.device);
    if (typeof online === 'boolean') dev.online = online ? 1 : 0;
    const st = state && typeof state === 'object' ? state : null;
    dev.state = st;
    if (st) {
      if (st.signal != null) dev.signal = st.signal;
      if (st.battery != null) dev.battery = st.battery;
      if (st.firmwareVer != null) dev.firmwareVer = st.firmwareVer;
      if (st.currentAssetId !== undefined) dev.currentAssetId = st.currentAssetId;
      dev.stateText = JSON.stringify(st);
    }
    patch.device = dev;
    this.setData(patch);
  },

  async loadDetail(silent) {
    if (!silent) this.setData({ loading: true, error: '' });
    try {
      const d = await http.get('/api/devices/' + encodeURIComponent(this.sn), null, { showLoading: false });
      const online = d.online === 1 || d.online === true;
      const dev = Object.assign({}, d, { online: online ? 1 : 0, lastSeenText: util.formatTime(d.lastSeen) });
      const patch = { device: dev, online: online, loading: false, error: '' };
      // 首次加载（或用户未改过表单）时用设备最近参数回填表单
      if (!this.__formDirty) {
        const st = d.state || {};
        patch.form = {
          brightness: st.brightness != null ? String(st.brightness) : '60',
          refreshInterval: st.refreshInterval != null ? String(st.refreshInterval) : '60',
          carousel: st.carousel != null ? !!st.carousel : true
        };
      }
      this.setData(patch);
    } catch (e) {
      if (!silent) this.setData({ loading: false, error: util.errText(e) });
    }
  },

  async loadSnapshot() {
    try {
      const d = await http.get('/api/devices/' + encodeURIComponent(this.sn) + '/snapshot', null, { showLoading: false, retry: 0 });
      const online = d.online === 1 || d.online === true;
      const dev = Object.assign({}, this.data.device, d, { online: online ? 1 : 0, lastSeenText: util.formatTime(d.lastSeen) });
      this.lastSeq = typeof d.seq === 'number' ? d.seq : this.lastSeq;
      this.setData({ device: dev, online: online, lastSeqText: String(this.lastSeq) });
      return this.lastSeq;
    } catch (e) {
      return this.lastSeq;
    }
  },

  async loadCmdLogs() {
    this.setData({ logsLoading: true, logsError: '' });
    try {
      const data = await http.get('/api/devices/' + encodeURIComponent(this.sn) + '/commands', { page: 1, size: 10 }, { showLoading: false });
      const items = (data.items || []).map((c) => ({
        messageId: c.messageId,
        shortId: util.shortId(c.messageId),
        type: c.type,
        status: c.status,
        statusText: STATUS_TEXT[c.status] || c.status,
        statusCls: c.status === 'acked' ? 'ok' : (c.status === 'timeout' ? 'warn' : (c.status === 'failed' ? 'error' : 'info')),
        retry: c.retry || 0,
        timeText: util.formatTime(c.ackAt || c.updatedAt || c.createdAt),
        payloadText: JSON.stringify(c.payload || {})
      }));
      this.setData({ cmdLogs: items, logsLoading: false });
    } catch (e) {
      this.setData({ logsLoading: false, logsError: util.errText(e) });
    }
  },

  async refresh() {
    await this.loadDetail(false);
    this.loadCmdLogs();
  },

  onFieldInput(e) {
    const field = e.currentTarget.dataset.field;
    const value = e.detail.value;
    this.__formDirty = true;
    const patch = {};
    patch['form.' + field] = value;
    patch['formErrors.' + field] = '';
    this.setData(patch);
  },

  onCarouselChange(e) {
    this.__formDirty = true;
    this.setData({ 'form.carousel': !!e.detail.value });
  },

  validate() {
    const f = this.data.form;
    const errors = { brightness: '', refreshInterval: '' };
    let ok = true;
    const b = String(f.brightness).trim();
    if (!/^-?\d+$/.test(b) || Number(b) < 0 || Number(b) > 100) {
      errors.brightness = '亮度需为 0–100 的整数（越界会被后端拒绝 1001）';
      ok = false;
    }
    const r = String(f.refreshInterval).trim();
    if (!/^-?\d+$/.test(r) || Number(r) < 10 || Number(r) > 3600) {
      errors.refreshInterval = '刷新间隔需为 10–3600 的整数（秒）';
      ok = false;
    }
    this.setData({ formErrors: errors });
    return ok;
  },

  async submitParam() {
    if (this.data.submitting) return;
    if (!this.data.online) {
      wx.showToast({ title: '设备离线（2001），无法下发', icon: 'none' });
      return;
    }
    if (!this.validate()) {
      wx.showToast({ title: '参数越界，请先修正', icon: 'none' });
      return;
    }
    const f = this.data.form;
    const messageId = util.uuid();
    const payload = { brightness: Number(f.brightness), refreshInterval: Number(f.refreshInterval), carousel: !!f.carousel };
    this.setData({ submitting: true, lastCmd: { messageId: messageId, status: 'pending', statusText: STATUS_TEXT.pending, cls: 'info', payloadText: JSON.stringify(payload) } });
    try {
      const data = await http.post('/api/devices/' + encodeURIComponent(this.sn) + '/commands', { type: 'param', payload: payload, messageId: messageId }, { retry: 0 });
      const status = (data && data.status) || 'pending';
      this.applyCmdStatus(data.messageId || messageId, status);
      this.startPoll(data.messageId || messageId);
      this.loadCmdLogs();
    } catch (e) {
      const status = e && e.code === 2001 ? 'failed' : 'failed';
      this.applyCmdStatus(messageId, status, e && e.code);
      wx.showToast({ title: util.errText(e), icon: 'none' });
    } finally {
      this.setData({ submitting: false });
    }
  },

  applyCmdStatus(messageId, status, code) {
    const cur = this.data.lastCmd;
    if (!cur || cur.messageId !== messageId) return;
    const s = status || 'pending';
    let text = STATUS_TEXT[s] || ('状态：' + s);
    if (s === 'failed' && code === 2001) text = '设备离线，无法下发（2001）';
    if (s === 'failed' && code === 3001) text = '指令 ACK 超时（3001）';
    const cls = s === 'acked' ? 'ok' : (s === 'failed' ? 'error' : (s === 'timeout' ? 'warn' : 'info'));
    this.setData({ lastCmd: Object.assign({}, cur, { status: s, statusText: text, cls: cls }) });
  },

  startPoll(messageId) {
    this.stopPoll();
    let attempts = 0;
    this.pollTimer = setInterval(async () => {
      attempts += 1;
      try {
        const c = await http.get('/api/commands/' + encodeURIComponent(messageId), null, { showLoading: false, retry: 0 });
        this.applyCmdStatus(messageId, c.status);
        if (c.status === 'acked' || c.status === 'timeout' || c.status === 'failed') {
          this.stopPoll();
          this.loadCmdLogs();
        }
      } catch (e) { /* 轮询失败不打断，等待 WS 或下次轮询 */ }
      if (attempts >= 16) {
        this.stopPoll();
        const cur = this.data.lastCmd;
        if (cur && cur.messageId === messageId && cur.status === 'pending') {
          this.setData({ lastCmd: Object.assign({}, cur, { statusText: '仍在等待设备确认…（查看下方指令日志）' }) });
        }
      }
    }, 1000);
  },

  stopPoll() {
    if (this.pollTimer) { clearInterval(this.pollTimer); this.pollTimer = null; }
  },

  onRetry() {
    this.refresh();
    if (!this.ws || this.data.wsState === 'offline' || this.data.wsState === 'closed') this.connectWs();
  },

  goEditor() { wx.navigateTo({ url: '/pkg-media/editor/index?sn=' + encodeURIComponent(this.sn) }); },
  goOta() { wx.navigateTo({ url: '/pkg-media/ota/index?sn=' + encodeURIComponent(this.sn) }); },
  goProvision() { wx.navigateTo({ url: '/pages/provision/index?sn=' + encodeURIComponent(this.sn) }); }
});