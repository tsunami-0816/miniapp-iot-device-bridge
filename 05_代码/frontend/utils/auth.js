// utils/auth.js — 登录态（D-03）
// 登录流程：wx.login() 取 code → POST /api/auth/login → 存 token/openid（wx.setStorageSync，只存这两个）。
// 说明（MOCK）：后端当前为本地 mock code2session（code → 确定性 mock_openid_<hash8>）；预览/开发者工具
// 固定用 code=dev001 以命中 seed 设备（owner=mock_openid_38811c92），上线前换真实 AppID + 真实 wx.login code。
const http = require('./request.js');

const TOKEN_KEY = 'iot_token';
const OPENID_KEY = 'iot_openid';
let inflight = null;

function getToken() {
  try { return wx.getStorageSync(TOKEN_KEY) || ''; } catch (e) { return ''; }
}

function getOpenid() {
  try { return wx.getStorageSync(OPENID_KEY) || ''; } catch (e) { return ''; }
}

function maskOpenid(openid) {
  const s = String(openid || '');
  if (!s) return '未登录';
  if (s.length <= 8) return s.slice(0, 2) + '****';
  return s.slice(0, 6) + '••••' + s.slice(-4);
}

function wxLoginCode() {
  return new Promise((resolve, reject) => {
    wx.login({
      success: (res) => {
        if (res && res.code) resolve(res.code);
        else reject({ code: 'LOGIN', message: '微信未返回登录 code，请重试' });
      },
      fail: (err) => reject({ code: 'LOGIN', message: '微信登录失败：' + ((err && err.errMsg) || '未知') })
    });
  });
}

/**
 * 登录（force=true 强制重新拿 code）。
 * @returns Promise<{token, openid}>
 */
function login(force) {
  if (!force) {
    const t = getToken();
    const o = getOpenid();
    if (t && o) return Promise.resolve({ token: t, openid: o });
  }
  if (inflight) return inflight;
  inflight = wxLoginCode()
    .then((code) => http.request({ url: '/api/auth/login', method: 'POST', data: { code }, auth: false, retry: 0 }))
    .then((data) => {
      if (!data || !data.token) {
        const e = { code: 'LOGIN', message: '登录接口未返回 token' };
        throw e;
      }
      try {
        wx.setStorageSync(TOKEN_KEY, data.token);
        wx.setStorageSync(OPENID_KEY, data.openid);
      } catch (e) { /* 存储失败不阻塞当前会话 */ }
      const app = getApp();
      if (app && app.globalData) {
        app.globalData.token = data.token;
        app.globalData.openid = data.openid;
        app.globalData.loginError = '';
      }
      return { token: data.token, openid: data.openid };
    })
    .catch((err) => {
      const e = err && err.code ? err : { code: 'LOGIN', message: '登录失败，请重试' };
      const app = getApp();
      if (app && app.globalData) app.globalData.loginError = e.message || '登录失败';
      throw e;
    });
  return inflight.finally(() => { inflight = null; });
}

function logout() {
  try {
    wx.removeStorageSync(TOKEN_KEY);
    wx.removeStorageSync(OPENID_KEY);
  } catch (e) { /* ignore */ }
  const app = getApp();
  if (app && app.globalData) {
    app.globalData.token = '';
    app.globalData.openid = '';
  }
}

function ensureLogin() {
  const t = getToken();
  if (t) return Promise.resolve({ token: t, openid: getOpenid() });
  return login(false);
}

module.exports = { login, logout, ensureLogin, getToken, getOpenid, maskOpenid };