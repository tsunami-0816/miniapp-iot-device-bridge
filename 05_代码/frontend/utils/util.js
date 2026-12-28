// utils/util.js — 通用小工具（无业务状态）
function uuid() {
  // 小程序无 crypto.randomUUID；用时间戳 + 多次随机拼 36 位以内唯一串（messageId 限长 36）
  let s = '';
  const hex = '0123456789abcdef';
  for (let i = 0; i < 32; i++) {
    if (i === 8 || i === 12 || i === 16 || i === 20) s += '-';
    s += hex[Math.floor(Math.random() * 16)];
  }
  return s;
}

function nonce(n) {
  let s = '';
  const chars = 'abcdef0123456789';
  for (let i = 0; i < (n || 16); i++) s += chars[Math.floor(Math.random() * chars.length)];
  return s;
}

function pad2(n) {
  return n < 10 ? '0' + n : '' + n;
}

function formatTime(v) {
  if (!v) return '—';
  const d = new Date(typeof v === 'number' ? v : String(v).replace(/-/g, '/').replace('T', ' '));
  if (isNaN(d.getTime())) return String(v);
  return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()) + ' ' + pad2(d.getHours()) + ':' + pad2(d.getMinutes()) + ':' + pad2(d.getSeconds());
}

function shortId(id) {
  const s = String(id || '');
  return s.length > 12 ? s.slice(0, 8) + '…' : s;
}

function clamp(v, lo, hi) {
  if (v < lo) return lo;
  if (v > hi) return hi;
  return v;
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function errText(e) {
  if (!e) return '未知错误';
  if (typeof e === 'string') return e;
  return e.message || ('错误（' + (e.code || '?') + '）');
}

module.exports = { uuid, nonce, formatTime, shortId, clamp, sleep, errText };