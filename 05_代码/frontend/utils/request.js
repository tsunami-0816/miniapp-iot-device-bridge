// utils/request.js — 统一请求封装（D-02）
// 约束：所有网络请求必须走本文件（不裸调 wx.request）；自动带 baseUrl + token；
// 网络失败/5xx 自动重试 1 次；业务错误码统一转中文文案；loading 计数防闪烁；401/1002 清 token。
let loadingCount = 0;
const ERROR_TEXT = {
  1001: '参数有误，请检查后重试',
  1002: '登录已失效，请重新登录',
  1003: '无权访问该设备或素材',
  1004: '资源不存在或已被删除',
  1005: '状态冲突：版本/任务已存在或正在执行',
  2001: '设备离线，无法下发指令',
  2002: '设备凭证或签名校验失败',
  2003: '配网超时：30 秒内设备未上线',
  3001: '指令 ACK 超时（设备未确认）',
  4001: '素材不支持：仅 jpg/png、≤2MB、单边≤4000px',
  5001: '固件校验失败，已回滚到旧版本',
  5002: '服务内部错误，请稍后重试',
  NETWORK: '网络异常，请检查服务是否启动',
  TIMEOUT: '请求超时，请重试'
};

function baseUrl() {
  const app = getApp();
  return (app && app.globalData && app.globalData.baseUrl) || 'http://127.0.0.1:8098';
}

function getToken() {
  try {
    return wx.getStorageSync('iot_token') || '';
  } catch (e) {
    return '';
  }
}

function showLoadingToggle(delta) {
  loadingCount = Math.max(0, loadingCount + delta);
  try {
    if (loadingCount > 0) {
      wx.showNavigationBarLoading && wx.showNavigationBarLoading();
    } else {
      wx.hideNavigationBarLoading && wx.hideNavigationBarLoading();
    }
  } catch (e) {
    // 忽略 UI API 不可用
  }
}

function errorFrom(res) {
  const body = res && res.data && typeof res.data === 'object' ? res.data : {};
  const code = typeof body.code === 'number' ? body.code : (res && res.statusCode >= 500 ? 5002 : 1001);
  return {
    code,
    message: body.message || ERROR_TEXT[code] || ('请求失败（' + (res ? res.statusCode : '?') + '）'),
    traceId: body.traceId || '',
    raw: body
  };
}

function normalizeError(err) {
  if (err && typeof err.code === 'number') return err;
  const msg = (err && err.errMsg) || '';
  if (msg.indexOf('timeout') >= 0) return { code: 'TIMEOUT', message: ERROR_TEXT.TIMEOUT, transient: true };
  return { code: 'NETWORK', message: ERROR_TEXT.NETWORK, transient: true, raw: msg };
}

function onUnauthorized(err) {
  if (err && err.code === 1002) {
    try {
      wx.removeStorageSync('iot_token');
    } catch (e) { /* ignore */ }
    if (wx.showToast) wx.showToast({ title: '登录已失效，请重新登录', icon: 'none' });
  }
}

/**
 * @param {object} opt {url, method, data, header, auth=true, retry=1, showLoading=true}
 * @returns Promise<any> 成功时 resolve 业务 data（body.data）
 */
function request(opt) {
  const url = opt.url || '';
  const method = (opt.method || 'GET').toUpperCase();
  const retryLeft = opt.retry === undefined ? 1 : opt.retry;
  const auth = opt.auth !== false;
  const showLoading = opt.showLoading !== false;
  const fullUrl = /^https?:\/\//.test(url) ? url : baseUrl() + url;
  const header = Object.assign({ 'Content-Type': 'application/json' }, opt.header || {});
  if (auth) {
    const token = getToken();
    if (token) header.Authorization = 'Bearer ' + token;
  }
  return new Promise((resolve, reject) => {
    if (showLoading) showLoadingToggle(1);
    let finished = false;
    const done = () => {
      if (finished) return;
      finished = true;
      if (showLoading) showLoadingToggle(-1);
    };
    wx.request({
      url: fullUrl,
      method,
      data: opt.data,
      header,
      timeout: 10000,
      success: (res) => {
        done();
        if (res.statusCode === 401) {
          const e = errorFrom(res);
          e.code = 1002;
          onUnauthorized(e);
          reject(e);
          return;
        }
        if (res.statusCode >= 200 && res.statusCode < 300) {
          const body = res.data;
          if (body && typeof body === 'object' && body.code === 0) {
            resolve(body.data);
            return;
          }
          const e = errorFrom(res);
          if (e.code === 1002) onUnauthorized(e);
          reject(e);
          return;
        }
        if (res.statusCode >= 500 && retryLeft > 0) {
          request(Object.assign({}, opt, { retry: retryLeft - 1, showLoading: false })).then(resolve, reject);
          return;
        }
        const e = errorFrom(res);
        if (e.code === 1002) onUnauthorized(e);
        reject(e);
      },
      fail: (err) => {
        done();
        if (retryLeft > 0) {
          request(Object.assign({}, opt, { retry: retryLeft - 1, showLoading: false })).then(resolve, reject);
          return;
        }
        reject(normalizeError(err));
      }
    });
  });
}

function get(url, data, opt) {
  return request(Object.assign({ url, method: 'GET', data }, opt || {}));
}

function post(url, data, opt) {
  return request(Object.assign({ url, method: 'POST', data }, opt || {}));
}

function del(url, data, opt) {
  return request(Object.assign({ url, method: 'DELETE', data }, opt || {}));
}

/**
 * 文件上传（multipart）。filePath 为 wx 临时文件路径。
 * @returns Promise<any> body.data
 */
function upload(url, filePath, formData, opt) {
  const retryLeft = opt && opt.retry !== undefined ? opt.retry : 0;
  const header = Object.assign({}, (opt && opt.header) || {});
  const token = getToken();
  if (token) header.Authorization = 'Bearer ' + token;
  const fullUrl = /^https?:\/\//.test(url) ? url : baseUrl() + url;
  return new Promise((resolve, reject) => {
    showLoadingToggle(1);
    let done = false;
    const finish = () => {
      if (done) return;
      done = true;
      showLoadingToggle(-1);
    };
    wx.uploadFile({
      url: fullUrl,
      filePath,
      name: 'file',
      formData: formData || {},
      header,
      timeout: 30000,
      success: (res) => {
        finish();
        let body = res.data;
        if (typeof body === 'string') {
          try { body = JSON.parse(body); } catch (e) { body = null; }
        }
        if (res.statusCode >= 200 && res.statusCode < 300 && body && body.code === 0) {
          resolve(body.data);
          return;
        }
        const e = errorFrom({ statusCode: res.statusCode, data: body });
        if (e.code === 1002) onUnauthorized(e);
        reject(e);
      },
      fail: (err) => {
        finish();
        if (retryLeft > 0) {
          upload(url, filePath, formData, Object.assign({}, opt, { retry: retryLeft - 1 })).then(resolve, reject);
          return;
        }
        reject(normalizeError(err));
      }
    });
  });
}

module.exports = { request, get, post, del, upload, ERROR_TEXT, baseUrl, getToken };