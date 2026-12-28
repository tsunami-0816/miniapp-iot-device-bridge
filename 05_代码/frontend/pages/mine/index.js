// pages/mine — 我的页（D-09）
// 受保护页：走 app.requireLogin()（未登录 → 自动登录；失败 → 回首页提示，不白屏不死循环）。
// 展示：脱敏 openid、设备数、素材数、退出登录、关于（版本号 + 模拟设备声明）。
const http = require('../../utils/request.js');
const auth = require('../../utils/auth.js');
const util = require('../../utils/util.js');
const app = getApp();

Page({
  data: {
    loading: true,
    error: '',
    openidMasked: '',
    deviceCount: 0,
    onlineCount: 0,
    assetCount: 0,
    version: app.globalData.version || '1.0.0'
  },

  onShow() {
    this.bootstrap();
  },

  async bootstrap() {
    this.setData({ loading: true, error: '' });
    try {
      const u = await app.requireLogin('mine');
      this.setData({ openidMasked: auth.maskOpenid(u.openid) });
      const [dev, asset] = await Promise.all([
        http.get('/api/devices', { page: 1, size: 1 }, { showLoading: false }),
        http.get('/api/assets', { page: 1, size: 1 }, { showLoading: false })
      ]);
      const online = await http.get('/api/devices', { online: true, page: 1, size: 1 }, { showLoading: false }).catch(() => ({ total: 0 }));
      this.setData({
        loading: false,
        deviceCount: dev.total || 0,
        onlineCount: online.total || 0,
        assetCount: asset.total || 0
      });
    } catch (e) {
      // requireLogin 失败时已 reLaunch 回首页；这里仅兜底展示
      this.setData({ loading: false, error: util.errText(e) });
    }
  },

  logout() {
    wx.showModal({
      title: '退出登录',
      content: '将清除本机登录态（token/openid），下次进入需重新登录。',
      confirmText: '退出',
      cancelText: '取消',
      success: (res) => {
        if (res.confirm) {
          auth.logout();
          app.globalData.loginError = '';
          wx.reLaunch({ url: '/pages/index/index' });
        }
      }
    });
  },

  goIndex() {
    wx.switchTab({ url: '/pages/index/index' });
  }
});