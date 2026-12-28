// app.js — 应用入口
// 路由守卫策略（4 种组合）：公开页（首页）先渲染骨架再做静默登录，失败落「错误态 + 手动重试」；
// 受保护页（device / provision / mine / editor / ota）统一走 requireLogin()，登录失败不原地循环，
// 只提示并 reLaunch 回首页（由首页承接登录与错误提示）。
// MOCK: 登录 code 由 wx.login 提供；后端为本地 mock code2session，seed 设备绑定 code=dev001 派生 openid。
const auth = require('./utils/auth.js');

App({
  globalData: {
    baseUrl: 'http://127.0.0.1:8098',
    version: '1.0.0',
    token: '',
    openid: '',
    loginError: '',
    guardNotice: ''
  },

  onLaunch() {
    this.globalData.token = auth.getToken();
    this.globalData.openid = auth.getOpenid();
    // 静默预热登录；失败只记原因，由页面决定展示错误态还是回首页
    auth.ensureLogin().catch((e) => {
      this.globalData.loginError = (e && e.message) || '登录失败，请重试';
    });
  },

  /** 受保护页统一入口：确保有登录态。失败时标记 guardNotice 并回首页（避免受保护页白屏/死循环）。 */
  requireLogin(fromPage) {
    return auth.ensureLogin().catch((err) => {
      this.globalData.guardNotice = (err && err.message) || '登录失败，请重试';
      this.globalData.loginError = this.globalData.guardNotice;
      try {
        wx.reLaunch({ url: '/pages/index/index?guard=1&from=' + encodeURIComponent(fromPage || '') });
      } catch (e) { /* ignore */ }
      throw err;
    });
  },

  /** 清登录态回首页（退出登录/401 后兜底）。 */
  backToIndexWithLogin() {
    auth.logout();
    this.globalData.loginError = '';
    wx.reLaunch({ url: '/pages/index/index' });
  }
});