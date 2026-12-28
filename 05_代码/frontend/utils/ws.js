// utils/ws.js — WebSocket 管理器（D-22 / T11 前端侧）
// 职责：连接 ws://<api>/ws/device?token=，25s 级心跳由服务端 ping 保活（客户端每 20s 发文本 ping）；
// 断线自动重连（指数退避 1s→2s→4s→8s 封顶）；每次（重）连成功后回调 onOpen，由调用方拉快照补 seq 缺口。
const http = require('./request.js');

function wsBase() {
  const b = http.baseUrl();
  return b.replace(/^http/, 'ws');
}

/**
 * @param {object} opt {token, onFrame(msg), onOpen(), onClose(), onStateChange(state)}
 * @returns {{close:Function, send:Function, state:Function}}
 */
function createDeviceSocket(opt) {
  let task = null;
  let closedByUser = false;
  let retry = 0;
  let reconnectTimer = null;
  let pingTimer = null;
  let state = 'idle';
  let seq = 0;

  function setState(s) {
    state = s;
    if (opt.onStateChange) opt.onStateChange(s);
  }

  function cleanupTask() {
    if (pingTimer) { clearInterval(pingTimer); pingTimer = null; }
    if (task) {
      try { task.close({ code: 1000, reason: 'client close' }); } catch (e) { /* ignore */ }
      task = null;
    }
  }

  function scheduleReconnect() {
    if (closedByUser) return;
    const delay = Math.min(1000 * Math.pow(2, retry), 8000);
    retry = Math.min(retry + 1, 4);
    if (reconnectTimer) clearTimeout(reconnectTimer);
    reconnectTimer = setTimeout(() => { reconnectTimer = null; connect(); }, delay);
  }

  function handleMessage(res) {
    const raw = res && res.data;
    if (typeof raw === 'string' && (raw === 'pong' || raw.indexOf('"pong"') >= 0)) return;
    let msg = raw;
    if (typeof raw === 'string') {
      try { msg = JSON.parse(raw); } catch (e) { return; }
    }
    if (!msg || !msg.type) return;
    if (opt.onFrame) opt.onFrame(msg);
  }

  function connect() {
    if (closedByUser) return;
    const token = opt.token || http.getToken();
    if (!token) { setState('offline'); return; }
    setState(retry === 0 ? 'connecting' : 'reconnecting');
    const url = wsBase() + '/ws/device?token=' + encodeURIComponent(token);
    let sock = null;
    try {
      sock = wx.connectSocket({ url });
    } catch (e) {
      scheduleReconnect();
      return;
    }
    task = sock;
    const onOpen = () => {
      retry = 0;
      setState('online');
      if (pingTimer) clearInterval(pingTimer);
      pingTimer = setInterval(() => {
        try { sock.send({ data: 'ping' }); } catch (e) { /* ignore */ }
      }, 20000);
      if (opt.onOpen) opt.onOpen();
    };
    const onMessage = (res) => handleMessage(res);
    const onClose = () => {
      cleanupTask();
      if (closedByUser) return;
      setState('offline');
      if (opt.onClose) opt.onClose();
      scheduleReconnect();
    };
    const onError = () => {
      // 错误后通常紧跟 close；由 onClose 统一重连，避免双触发
    };
    if (sock.onOpen) {
      sock.onOpen(onOpen);
      sock.onMessage(onMessage);
      sock.onClose(onClose);
      sock.onError(onError);
    } else {
      wx.onSocketOpen(onOpen);
      wx.onSocketMessage(onMessage);
      wx.onSocketClose(onClose);
      wx.onSocketError(onError);
    }
  }

  return {
    connect,
    send(text) {
      if (task) { try { task.send({ data: text }); } catch (e) { /* ignore */ } }
    },
    state() { return state; },
    close() {
      closedByUser = true;
      if (reconnectTimer) { clearTimeout(reconnectTimer); reconnectTimer = null; }
      cleanupTask();
      setState('closed');
    }
  };
}

module.exports = { createDeviceSocket };