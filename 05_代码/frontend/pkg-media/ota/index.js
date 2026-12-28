// pkg-media/ota — OTA 升级页（D-08 / D-12；L6 成功链路 + L7 异常回滚）
// 链路：读设备当前固件 → GET /api/ota/versions/latest 判更新 → 点「立即升级」POST /api/ota/tasks →
// WS ota_progress 帧实时更新进度（轮询兜底）→ success 显示升级完成；rollback/failed 显示失败原因 + 重试按钮。
// 防重点：otaRunning 标志 + 按钮 disabled 双保险；后端另有 Redis 防重锁（1005）。
const http = require('../../utils/request.js');
const auth = require('../../utils/auth.js');
const util = require('../../utils/util.js');
const ws = require('../../utils/ws.js');
const app = getApp();

const TERMINAL = { success: true, rollback: true, failed: true };
const POLL_INTERVAL_MS = 1500;
const POLL_MAX = 240; // 200 片 + 故障重试最长约 6 分钟

function taskFromAny(src) {
  const s = src || {};
  const total = s.total != null ? s.total : (s.totalChunk != null ? s.totalChunk : 0);
  const confirmed = s.confirmed != null ? s.confirmed : (s.confirmedChunk != null ? s.confirmedChunk : 0);
  let percent = s.percent;
  if (percent == null) percent = total > 0 ? Math.round((confirmed * 100) / total) : 0;
  return {
    taskId: s.taskId || '',
    ver: s.ver || '',
    fromVer: s.fromVer || '',
    status: s.status || 'pending',
    confirmed: confirmed,
    total: total,
    percent: percent,
    errorMsg: s.errorMsg || ''
  };
}

function statusLabel(status) {
  const m = { pending: '排队中', running: '分片下发中', success: '升级完成', rollback: '已回滚', failed: '升级失败' };
  return m[status] || status;
}

Page({
  data: {
    sn: 'device-001',
    standalone: false,
    ready: false,
    loading: true,
    error: '',
    device: {},
    online: false,
    latest: null,
    latestLoading: true,
    latestError: '',
    task: null,
    taskLabel: '',
    otaRunning: false,
    wsState: 'idle',
    wsLabel: '未连接',
    history: [],
    historyError: '',
    actionMsg: ''
  },

  onLoad(query) {
    const q = query || {};
    const standalone = (typeof getCurrentPages === 'function') && getCurrentPages().length <= 1;
    this.setData({ sn: q.sn || 'device-001', standalone: standalone });
    app.requireLogin('ota').then(() => {
      this.setData({ ready: true });
      this.refreshAll();
      this.connectWs();
    }).catch((e) => this.setData({ loading: false, error: util.errText(e) }));
  },

  goHome() {
    wx.switchTab({ url: '/pages/index/index' });
  },

  onShow() {
    if (this.data.ready && this.data.device && this.data.device.sn && !this.data.otaRunning) {
      this.loadDevice().then((d) => { if (d) this.checkLatest(d.firmwareVer || ''); });
    }
  },

  onUnload() {
    this.stopPoll();
    if (this.ws) { this.ws.close(); this.ws = null; }
  },

  connectWs() {
    const token = auth.getToken();
    if (!token) return;
    this.ws = ws.createDeviceSocket({
      token: token,
      onStateChange: (s) => {
        const labels = { connecting: '连接中…', online: '实时已连接', reconnecting: '重连中…', offline: '实时已断开', closed: '已关闭' };
        this.setData({ wsState: s, wsLabel: labels[s] || s });
      },
      onOpen: () => { this.syncRunningTask(); },
      onFrame: (msg) => this.handleFrame(msg)
    });
    this.ws.connect();
  },

  handleFrame(msg) {
    if (!msg || msg.type !== 'ota_progress' || !msg.data) return;
    const d = msg.data;
    const cur = this.data.task;
    if (cur && cur.taskId && d.taskId !== cur.taskId) return;
    this.applyTask(taskFromAny(d), true);
  },

  applyTask(next, fromWs) {
    const prev = this.data.task || {};
    // 防乱序：POST 响应/慢轮询可能晚于 WS 终态帧到达——已到终态后不接受非终态回退
    if (prev.taskId && next.taskId && prev.taskId === next.taskId) {
      if (TERMINAL[prev.status] && !TERMINAL[next.status]) return;
      if (TERMINAL[prev.status] && TERMINAL[next.status]) {
        // 终态不回退为更早的进度；仅当同一终态时允许补齐 errorMsg
        next.status = prev.status;
        next.confirmed = Math.max(prev.confirmed || 0, next.confirmed || 0);
        next.total = next.total || prev.total || 0;
        next.percent = Math.max(prev.percent || 0, next.percent || 0);
        next.errorMsg = next.errorMsg || prev.errorMsg || '';
      } else {
        // 进行中：进度单调递增，不因晚到的旧快照回退
        next.confirmed = Math.max(prev.confirmed || 0, next.confirmed || 0);
        next.percent = Math.max(prev.percent || 0, next.percent || 0);
      }
    }
    const merged = Object.assign({}, prev, next, { taskId: next.taskId || prev.taskId || '' });
    // WS/轮询帧不含 ver/fromVer：缺省时保留首次创建时的版本信息
    merged.ver = next.ver || prev.ver || '';
    merged.fromVer = next.fromVer || prev.fromVer || '';
    const label = statusLabel(merged.status) + ' · 已发送 ' + merged.confirmed + ' / ' + merged.total + ' 片';
    const terminal = !!TERMINAL[merged.status];
    const patch = { task: merged, taskLabel: label };
    if (terminal) {
      patch.otaRunning = false;
      if (merged.status === 'success') patch.actionMsg = '升级完成：设备已切换到新固件';
      else if (merged.status === 'rollback' || merged.errorMsg === 'CHECKSUM_MISMATCH') patch.actionMsg = '升级失败，已回滚到旧版本（CHECKSUM_MISMATCH）：' + merged.errorMsg;
      else patch.actionMsg = '升级失败：' + (merged.errorMsg || '未知原因');
    }
    this.setData(patch);
    if (terminal && fromWs) {
      this.stopPoll();
      this.loadDevice().then((d) => { if (d) this.checkLatest(d.firmwareVer || ''); });
      this.loadHistory();
    }
  },

  async loadDevice() {
    try {
      const d = await http.get('/api/devices/' + encodeURIComponent(this.data.sn), null, { showLoading: false, retry: 0 });
      const online = d.online === 1 || d.online === true;
      this.setData({ device: d, online: online, loading: false, error: '' });
      return d;
    } catch (e) {
      this.setData({ loading: false, error: util.errText(e) });
      return null;
    }
  },

  onRecheck() { this.checkLatest((this.data.device && this.data.device.firmwareVer) || ''); },

  async checkLatest(currentVer) {
    if (typeof currentVer !== 'string') currentVer = (this.data.device && this.data.device.firmwareVer) || '';
    this.setData({ latestLoading: true, latestError: '' });
    try {
      const d = await http.get('/api/ota/versions/latest', { sn: this.data.sn, currentVer: currentVer || '' }, { showLoading: false });
      this.setData({ latest: d, latestLoading: false });
    } catch (e) {
      this.setData({ latestLoading: false, latestError: util.errText(e) });
    }
  },

  async loadHistory() {
    try {
      const d = await http.get('/api/ota/tasks', { sn: this.data.sn, page: 1, size: 5 }, { showLoading: false });
      const items = (d.items || []).map((t) => {
        const x = taskFromAny(t);
        return Object.assign(x, { statusText: statusLabel(x.status), timeText: util.formatTime(t.updatedAt || t.createdAt), shortId: util.shortId(x.taskId) });
      });
      this.setData({ history: items, historyError: '' });
    } catch (e) {
      this.setData({ historyError: util.errText(e) });
    }
  },

  /** 断线重连/首次进入时恢复进行中的任务（后端防重锁任务仍在跑） */
  async syncRunningTask() {
    try {
      const d = await http.get('/api/ota/tasks', { sn: this.data.sn, page: 1, size: 1 }, { showLoading: false, retry: 0 });
      const t = (d.items || [])[0];
      if (!t) return;
      const x = taskFromAny(t);
      if (!TERMINAL[x.status]) {
        this.setData({ otaRunning: true, actionMsg: '' });
        this.applyTask(x, false);
        this.startPoll(x.taskId);
      }
    } catch (e) { /* ignore */ }
  },

  async refreshAll() {
    const d = await this.loadDevice();
    if (d) await this.checkLatest(d.firmwareVer || '');
    await this.loadHistory();
    await this.syncRunningTask();
  },

  async startUpgrade() {
    if (this.data.otaRunning) return; // 防重点：运行中直接忽略
    if (!this.data.online) {
      wx.showToast({ title: '设备离线（2001），无法升级', icon: 'none' });
      return;
    }
    const latest = this.data.latest;
    if (!latest || !latest.update) {
      wx.showToast({ title: '已是最新版本，无需升级', icon: 'none' });
      return;
    }
    const taskId = util.uuid();
    this.setData({
      otaRunning: true, actionMsg: '',
      task: { taskId: taskId, ver: latest.ver, fromVer: this.data.device.firmwareVer || '', status: 'pending', confirmed: 0, total: latest.chunkTotal || 0, percent: 0, errorMsg: '' },
      taskLabel: '排队中 · 已发送 0 / ' + (latest.chunkTotal || 0) + ' 片'
    });
    try {
      const data = await http.post('/api/ota/tasks', { sn: this.data.sn, taskId: taskId, ver: latest.ver }, { retry: 0 });
      this.applyTask(taskFromAny(data), false);
      this.startPoll(data.taskId || taskId);
      this.loadHistory();
    } catch (e) {
      const cur = this.data.task || {};
      if (e && e.code === 1005) {
        this.setData({ actionMsg: '已有升级任务进行中（1005），请等待当前任务结束', task: Object.assign({}, cur, { status: 'running' }) });
        this.syncRunningTask();
        return;
      }
      this.setData({
        otaRunning: false,
        actionMsg: '创建升级任务失败：' + util.errText(e),
        task: Object.assign({}, cur, { status: 'failed', errorMsg: util.errText(e) })
      });
      wx.showToast({ title: util.errText(e), icon: 'none' });
    }
  },

  retryUpgrade() {
    if (this.data.otaRunning) return;
    this.setData({ actionMsg: '', task: null });
    this.startUpgrade();
  },

  startPoll(taskId) {
    this.stopPoll();
    let n = 0;
    this.pollTimer = setInterval(async () => {
      n += 1;
      if (!taskId) return;
      try {
        const d = await http.get('/api/ota/tasks/' + encodeURIComponent(taskId), null, { showLoading: false, retry: 0 });
        this.applyTask(taskFromAny(d), true);
        if (TERMINAL[d.status]) { this.stopPoll(); }
      } catch (e) { /* 单次失败继续 */ }
      if (n >= POLL_MAX) {
        this.stopPoll();
        if (this.data.otaRunning) this.setData({ otaRunning: false, actionMsg: '等待超时：请稍后在下方历史任务查看最终状态' });
      }
    }, POLL_INTERVAL_MS);
  },

  stopPoll() {
    if (this.pollTimer) { clearInterval(this.pollTimer); this.pollTimer = null; }
  }
});