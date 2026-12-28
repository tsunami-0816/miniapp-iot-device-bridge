// pages/index — 首页·设备列表（D-04；L1 链路落点）
// 公开页：先渲染骨架再静默登录（ensureLogin）；登录/接口失败 → 错误态 + 手动重试，不白屏。
// 列表：分页加载（page/size）、下拉刷新、触底加载更多（按 sn 去重）、空态/加载态/错误态三态可切。
const http = require('../../utils/request.js');
const auth = require('../../utils/auth.js');
const util = require('../../utils/util.js');
const app = getApp();
const PAGE_SIZE = 10;

Page({
  data: {
    loading: true,
    loadingMore: false,
    error: '',
    devices: [],
    total: 0,
    page: 1,
    hasMore: false,
    openidMasked: '',
    guardNotice: '',
    lastUpdated: ''
  },

  onLoad(query) {
    const q = query || {};
    if (q.guard === '1') {
      const reason = app.globalData.guardNotice || '登录失败，请重试';
      this.setData({ guardNotice: '受保护页面需要登录，已拦截回首页：' + reason });
      app.globalData.guardNotice = '';
    }
    this.bootstrap();
  },

  onShow() {
    // 首启时 onLoad → onShow 紧随其后且登录可能仍在进行：无 token 时不抢跑，避免 401 误提示
    if (this.__booted && auth.getToken()) this.loadDevices(1, false, true);
  },

  async bootstrap() {
    this.__booted = true;
    this.setData({ loading: true, error: '' });
    try {
      const u = await auth.ensureLogin();
      this.setData({ openidMasked: auth.maskOpenid(u.openid) });
      await this.loadDevices(1);
      app.globalData.loginError = '';
    } catch (e) {
      this.setData({ loading: false, error: util.errText(e), devices: [], total: 0, hasMore: false });
    }
  },

  async manualLogin() {
    this.setData({ loading: true, error: '', guardNotice: '' });
    try {
      const u = await auth.login(true);
      this.setData({ openidMasked: auth.maskOpenid(u.openid) });
      await this.loadDevices(1);
    } catch (e) {
      this.setData({ loading: false, error: util.errText(e) });
    }
  },

  async loadDevices(page, append, silent) {
    if (!silent) {
      if (append) this.setData({ loadingMore: true });
      else this.setData({ loading: true, error: '' });
    }
    try {
      const data = await http.get('/api/devices', { page: page, size: PAGE_SIZE }, { retry: 1, showLoading: false });
      const items = (data.items || []).map((d) => Object.assign({}, d, {
        lastSeenText: util.formatTime(d.lastSeen),
        model: d.model || 'ESP32 模拟设备'
      }));
      let list = items;
      if (append) {
        const seen = {};
        this.data.devices.forEach((d) => { seen[d.sn] = true; });
        list = this.data.devices.concat(items.filter((d) => !seen[d.sn]));
      }
      const total = data.total || 0;
      this.setData({
        devices: list,
        total: total,
        page: page,
        hasMore: page * PAGE_SIZE < total,
        loading: false,
        loadingMore: false,
        error: '',
        lastUpdated: util.formatTime(Date.now())
      });
    } catch (e) {
      if (silent) { this.setData({ loading: false, loadingMore: false }); return; }
      const patch = { loading: false, loadingMore: false, error: util.errText(e) };
      if (!append) { patch.devices = []; patch.total = 0; patch.hasMore = false; }
      this.setData(patch);
    }
  },

  onPullDownRefresh() {
    this.loadDevices(1).then(() => {
      try { wx.stopPullDownRefresh(); } catch (e) { /* ignore */ }
    });
  },

  onReachBottom() {
    if (this.data.loading || this.data.loadingMore || !this.data.hasMore) return;
    this.loadDevices(this.data.page + 1, true);
  },

  refresh() { this.bootstrap(); },

  onDeviceTap(e) {
    // 卡片 tap 事件走 e.detail.sn；插槽内「查看详情」按钮走 dataset.sn
    const sn = (e && e.detail && e.detail.sn) || (e && e.currentTarget && e.currentTarget.dataset && e.currentTarget.dataset.sn);
    if (!sn) return;
    wx.navigateTo({ url: '/pages/device/index?sn=' + encodeURIComponent(sn) });
  },

  goProvision() {
    wx.navigateTo({ url: '/pages/provision/index' });
  },

  goMine() {
    wx.switchTab({ url: '/pages/mine/index' });
  }
});