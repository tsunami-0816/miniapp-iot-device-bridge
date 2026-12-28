// tools/runtime.js — 自研 H5 预览运行时（零依赖；仅用于在浏览器里走查原生小程序源码，不是微信运行时）
// 覆盖本工程实际用到的能力：CommonJS require、App/Page/Component、setData（含点路径）、WXML 模板渲染与差量更新、
// 事件委托（bind/catch、自定义组件事件、默认 slot、wx:if/elif/else、wx:for）、组件 property/生命周期/triggerEvent/
// selectComponent/createSelectorQuery、canvas 2d 节点，以及 wx.* 本地 shim（request/uploadFile/login/存储/选图/压缩/
// canvasToTempFilePath/WebSocket/路由/Toast/Modal 等）。网络：HTTP 走 serve.mjs 同源代理；WS 直连后端。
// 与微信真实行为的差异（诚实边界）：无真机蓝牙、无胶囊按钮、无原生 tabBar 动画、WXSS 作用域不隔离、rpx 按 390px 宽折算。
import { parseWXML } from './wxml.mjs';

const shell = document.getElementById('mp-shell');
const bodyEl = document.getElementById('mp-body');
const layerEl = document.getElementById('mp-layer');
const navTitleEl = document.getElementById('mp-title');
const navEl = document.getElementById('mp-nav');
const backBtn = document.getElementById('mp-back');
const tabbarEl = document.getElementById('mp-tabbar');

let manifest = null;
let config = { apiOrigin: 'http://127.0.0.1:8098', wsOrigin: 'ws://127.0.0.1:8098' };
let appJson = null;
let appOptions = null;
let appInstance = null;
let pendingReg = null;
const moduleCache = new Map();
const defCache = new Map();
const injectedStyles = new Set();
const blobSizes = {};
const state = { toasts: [], errors: [], logs: [] };
const stack = [];

function logErr(where, e) {
  const msg = where + ': ' + ((e && e.stack) || e);
  state.errors.push(msg);
  if (state.errors.length > 50) state.errors.shift();
  // eslint-disable-next-line no-console
  console.error('[mp-runtime] ' + msg);
}

// ============================ 基础工具 ============================
function deepClone(v) {
  if (v === undefined) return undefined;
  try { return JSON.parse(JSON.stringify(v)); } catch (e) { return v; }
}
function extend(dst, src) { for (const k of Object.keys(src)) dst[k] = src[k]; return dst; }
function sameVal(a, b) {
  if (a === b) return true;
  if (a && b && typeof a === 'object' && typeof b === 'object') {
    try { return JSON.stringify(a) === JSON.stringify(b); } catch (e) { return false; }
  }
  return false;
}
function setByPath(obj, path, value) {
  const parts = String(path).split('.');
  let cur = obj;
  for (let i = 0; i < parts.length - 1; i++) {
    const k = parts[i];
    if (cur[k] == null || typeof cur[k] !== 'object') cur[k] = {};
    cur = cur[k];
  }
  cur[parts[parts.length - 1]] = value;
}
function pathNorm(p) {
  const out = [];
  for (const seg of String(p).split('/')) {
    if (!seg || seg === '.') continue;
    if (seg === '..') out.pop(); else out.push(seg);
  }
  return out.join('/');
}
function pathDir(p) { const i = String(p).lastIndexOf('/'); return i < 0 ? '' : p.slice(0, i); }
function pathJoin(a, b) {
  if (!a) return pathNorm(b);
  return pathNorm(a + '/' + b);
}

// ============================ 模块系统 ============================
function fileText(p) { return manifest && manifest.files && manifest.files[p] != null ? manifest.files[p] : null; }

function resolveRequire(from, req) {
  if (req.charAt(0) !== '.') throw new Error('H5 预览运行时仅支持相对路径 require：' + req + '（来自 ' + from + '）');
  let full = pathJoin(pathDir(from), req);
  if (!/\.js$/.test(full)) full += '.js';
  return full;
}

function requireModule(p) {
  if (moduleCache.has(p)) return moduleCache.get(p).exports;
  const code = fileText(p);
  if (code == null) throw new Error('模块不存在：' + p);
  const mod = { exports: {} };
  moduleCache.set(p, mod);
  const localRequire = (r) => requireModule(resolveRequire(p, r));
  const fn = new Function('require', 'module', 'exports', 'wx', 'App', 'Page', 'Component', 'getApp', 'getCurrentPages',
    code + '\n//# sourceURL=mp:///' + p);
  fn(localRequire, mod, mod.exports, wx, App, Page, Component, getApp, getCurrentPages);
  return mod.exports;
}

// ============================ App / Page / Component 注册 ============================
function getApp() { return appInstance; }
function getCurrentPages() { return stack.slice(); }
function App(opts) {
  appOptions = opts || {};
  appInstance = { globalData: deepClone(appOptions.globalData || {}) };
  for (const k of Object.keys(appOptions)) {
    if (k === 'globalData') continue;
    if (typeof appOptions[k] === 'function') appInstance[k] = appOptions[k].bind(appInstance);
  }
  if (appOptions.onLaunch) appInstance.onLaunch = appOptions.onLaunch.bind(appInstance);
  if (appOptions.onShow) appInstance.onShow = appOptions.onShow.bind(appInstance);
}
function Page(opts) {
  if (!pendingReg || pendingReg.type !== 'page') throw new Error('Page() 必须由页面 js 顶层调用');
  pendingReg.captured = opts || {};
}
function Component(opts) {
  if (opts && opts.behaviors && opts.behaviors.length) logErr('Component', 'behaviors 未实现（本工程未使用）');
  pendingReg = pendingReg || {};
  pendingReg.captured = opts || {};
}

// ============================ 表达式求值 ============================
const exprCache = new Map();
const proxyCache = new WeakMap();
function scopeProxy(obj) {
  let p = proxyCache.get(obj);
  if (p) return p;
  p = new Proxy(obj, {
    has() { return true; },
    get(t, k) {
      if (k === Symbol.unscopables) return undefined;
      if (k in t) return t[k];
      return globalThis[k];
    }
  });
  proxyCache.set(obj, p);
  return p;
}
function evalExpr(expr, scope) {
  let fn = exprCache.get(expr);
  if (!fn) {
    try { fn = new Function('__s', 'with(__s){ return (' + expr + '); }'); } catch (e) { fn = null; }
    exprCache.set(expr, fn);
  }
  if (!fn) return undefined;
  try { return fn(scopeProxy(scope)); } catch (e) { return undefined; }
}
function interp(str, scope) {
  if (typeof str !== 'string') return str;
  const t = str.trim();
  if (t.length >= 4 && t.startsWith('{{') && t.endsWith('}}') && t.indexOf('}}') === t.length - 2) {
    return evalExpr(t.slice(2, -2), scope);
  }
  if (str.indexOf('{{') < 0) return str;
  return str.replace(/\{\{([\s\S]*?)\}\}/g, (_, e) => {
    const v = evalExpr(e, scope);
    return v == null ? '' : String(v);
  });
}
function toText(v) {
  if (v == null) return '';
  if (typeof v === 'object') { try { return JSON.stringify(v); } catch (e) { return ''; } }
  return String(v);
}
function camel(s) { return s.replace(/-([a-z])/g, (_, c) => c.toUpperCase()); }

// ============================ 模板构建（AST → VNode） ============================
const EVENT_RE = /^(?:capture-)?(bind|catch):?([A-Za-z]+)$/;
const TAG_MAP = {
  view: 'div', text: 'span', button: 'button', input: 'input', image: 'img', switch: 'input', slider: 'input',
  canvas: 'canvas', 'scroll-view': 'div', block: 'div', slot: 'div', navigator: 'a', form: 'form', label: 'label', picker: 'select', swiper: 'div', 'swiper-item': 'div'
};

function attrMap(node) {
  const m = {};
  for (const a of node.attrs) m[a.name] = a.value;
  return m;
}

function buildVNodes(astNodes, inst, scope) {
  const out = [];
  let chain = null;
  for (const node of astNodes) {
    if (node.type === 'text') {
      const raw = node.text;
      if (raw.trim() === '' && raw.indexOf('{{') < 0) continue;
      const txt = raw.indexOf('{{') < 0 ? raw : raw.replace(/\{\{([\s\S]*?)\}\}/g, (_, e) => toText(evalExpr(e, scope)));
      if (txt !== '') out.push({ kind: 'text', text: txt, owner: inst });
      chain = null;
      continue;
    }
    const am = attrMap(node);
    if ('wx:if' in am) {
      const cond = !!interp(am['wx:if'], scope);
      chain = cond ? 'matched' : 'pending';
      if (cond) emitNode(node, am, inst, scope, out);
      continue;
    }
    if ('wx:elif' in am) {
      if (chain === 'matched') continue;
      const cond = !!interp(am['wx:elif'], scope);
      if (cond) { chain = 'matched'; emitNode(node, am, inst, scope, out); } else { chain = 'pending'; }
      continue;
    }
    if ('wx:else' in am) {
      if (chain !== 'matched') { chain = 'matched'; emitNode(node, am, inst, scope, out); }
      continue;
    }
    chain = null;
    emitNode(node, am, inst, scope, out);
  }
  return out;
}

function emitNode(node, am, inst, scope, out) {
  if ('wx:for' in am) {
    const list = interp(am['wx:for'], scope);
    let arr = [];
    if (Array.isArray(list)) arr = list;
    else if (typeof list === 'number') { for (let i = 0; i < list; i++) arr.push(i); }
    else if (list && typeof list === 'object') arr = Object.keys(list).map((k) => list[k]);
    const itemName = am['wx:for-item'] || 'item';
    const indexName = am['wx:for-index'] || 'index';
    for (let i = 0; i < arr.length; i++) {
      const child = Object.create(scope);
      child[itemName] = arr[i];
      child[indexName] = i;
      emitSingle(node, am, inst, child, out);
    }
    return;
  }
  emitSingle(node, am, inst, scope, out);
}

function buildCommon(am, inst, scope) {
  const v = { id: '', className: '', style: '', dataset: {}, props: {}, handlers: {}, customEvents: {} };
  for (const name of Object.keys(am)) {
    if (name.startsWith('wx:')) continue;
    const raw = am[name];
    const ev = EVENT_RE.exec(name);
    if (ev) {
      v.handlers[ev[2]] = { handler: raw, catch: ev[1] === 'catch', owner: inst };
      continue;
    }
    if (name === 'id') { v.id = toText(interp(raw, scope)); continue; }
    if (name === 'class') { v.className = toText(interp(raw, scope)); continue; }
    if (name === 'style') { v.style = toText(interp(raw, scope)); continue; }
    if (name.startsWith('data-')) { v.dataset[camel(name.slice(5))] = interp(raw, scope); continue; }
    v.props[name] = raw.indexOf('{{') >= 0 ? interp(raw, scope) : raw;
  }
  return v;
}

function emitSingle(node, am, inst, scope, out) {
  const tag = node.tag;
  if (tag === 'block') {
    out.push({ kind: 'el', rawTag: 'block', htmlTag: 'div', className: 'mp-block', style: 'display:contents', id: '', dataset: {}, props: {}, handlers: {}, children: buildVNodes(node.children, inst, scope), owner: inst });
    return;
  }
  if (tag === 'slot') {
    out.push({ kind: 'el', rawTag: 'slot', htmlTag: 'div', className: 'mp-slot', style: 'display:contents', id: '', dataset: {}, props: {}, handlers: {}, children: inst.__slotVNodes || [], owner: inst });
    return;
  }
  const using = inst.__using || {};
  if (using[tag]) {
    const c = buildCommon(am, inst, scope);
    const children = buildVNodes(node.children, inst, scope);
    out.push({ kind: 'comp', name: tag, def: using[tag], id: c.id, dataset: c.dataset, props: c.props, customEvents: c.customEvents, children: children, owner: inst });
    return;
  }
  if (!TAG_MAP[tag]) {
    // 未知标签：按 view 渲染并保留原类名，避免整页崩
    logOnce('unknownTag:' + tag, 'WXML 未知标签 <' + tag + '>，按 view 渲染');
  }
  const c = buildCommon(am, inst, scope);
  out.push({ kind: 'el', rawTag: tag, htmlTag: TAG_MAP[tag] || 'div', id: c.id, className: c.className, style: c.style, dataset: c.dataset, props: c.props, handlers: c.handlers, children: buildVNodes(node.children, inst, scope), owner: inst });
}

const warned = {};
function logOnce(key, msg) { if (warned[key]) return; warned[key] = true; state.logs.push(msg); }

// ============================ DOM 创建 / 更新 / 差量 ============================
function createEl(v) {
  const el = document.createElement(v.htmlTag);
  if (v.rawTag === 'switch') el.type = 'checkbox';
  if (v.rawTag === 'slider') el.type = 'range';
  if (v.rawTag === 'button') el.type = 'button';
  if (v.rawTag === 'canvas') el.createImage = () => new Image();
  el.__handlers = v.handlers;
  el.__dataset = v.dataset;
  updateElProps(el, v);
  return el;
}

function updateElProps(el, v) {
  const cls = (v.className ? v.className + ' ' : '') + 'mp-' + v.rawTag + (v.rawTag === 'block' || v.rawTag === 'slot' ? '' : '');
  if (el.className !== cls) el.className = cls;
  if (v.style) el.setAttribute('style', v.style); else el.removeAttribute('style');
  if ((el.id || '') !== (v.id || '')) el.id = v.id || '';
  const p = v.props || {};
  const rt = v.rawTag;
  if (rt === 'image') {
    const src = p.src || '';
    if (el.getAttribute('src') !== src) el.setAttribute('src', src);
    const mode = p.mode || 'scaleToFill';
    el.style.objectFit = mode === 'aspectFill' ? 'cover' : (mode === 'aspectFit' || mode === 'widthFix' ? 'contain' : 'fill');
    if (mode === 'widthFix') el.style.height = 'auto';
    el.style.display = 'block';
  } else if (rt === 'input') {
    const type = p.password ? 'password' : 'text';
    if (el.type !== type) el.type = type;
    if (p.type === 'number') el.setAttribute('inputmode', 'decimal');
    const val = p.value == null ? '' : String(p.value);
    if (el.value !== val) el.value = val;
    const ph = p.placeholder || '';
    if (el.placeholder !== ph) el.placeholder = ph;
    el.disabled = !!p.disabled && p.disabled !== 'false';
  } else if (rt === 'switch') {
    el.checked = !!p.checked;
    el.disabled = !!p.disabled;
  } else if (rt === 'slider') {
    const mn = p.min != null ? Number(p.min) : 0;
    const mx = p.max != null ? Number(p.max) : 100;
    const st = p.step != null ? Number(p.step) : 1;
    if (el.min !== String(mn)) el.min = String(mn);
    if (el.max !== String(mx)) el.max = String(mx);
    if (el.step !== String(st)) el.step = String(st);
    const val = p.value != null ? Number(p.value) : mn;
    if (el.value !== String(val)) el.value = String(val);
    el.disabled = !!p.disabled;
  } else if (rt === 'button') {
    el.disabled = !!p.disabled && p.disabled !== 'false';
  }
}

function mountVNode(v) {
  if (v.kind === 'text') {
    const t = document.createTextNode(v.text);
    v.dom = t; t.__vnode = v; return t;
  }
  if (v.kind === 'el') {
    const el = createEl(v);
    v.dom = el; el.__vnode = v;
    for (const c of v.children) el.appendChild(mountVNode(c));
    return el;
  }
  // comp
  const wrap = document.createElement('div');
  wrap.className = 'mp-comp';
  wrap.style.display = 'contents';
  wrap.__dataset = v.dataset || {};
  wrap.__vnode = v;
  if (v.id) wrap.id = v.id;
  v.dom = wrap;
  const inst = createCompInstance(v.name, v.def, v);
  v.inst = inst;
  inst.__wrap = wrap;
  inst.__parentEvents = v.customEvents || {};
  inst.__slotVNodes = v.children || [];
  if (v.id && v.owner) v.owner.__comps[v.id] = inst;
  suppressFlush += 1;
  try { renderComp(inst); } finally { suppressFlush -= 1; }
  return wrap;
}

function patchChildren(parentEl, newVs, oldVs) {
  const max = Math.max(newVs.length, oldVs.length);
  for (let i = 0; i < max; i++) {
    const nv = newVs[i], ov = oldVs[i];
    if (!nv) {
      if (ov && ov.dom && ov.dom.parentNode === parentEl) parentEl.removeChild(ov.dom);
      continue;
    }
    if (!ov) { parentEl.appendChild(mountVNode(nv)); continue; }
    patchVNode(nv, ov, parentEl);
  }
}

function patchVNode(nv, ov, parentEl) {
  if (nv.kind === 'text' && ov.kind === 'text') {
    if (nv.text !== ov.text) ov.dom.nodeValue = nv.text;
    nv.dom = ov.dom; ov.dom.__vnode = nv; return;
  }
  if (nv.kind === 'comp' && ov.kind === 'comp' && nv.def === ov.def && nv.name === ov.name) {
    const inst = ov.inst;
    nv.inst = inst; nv.dom = ov.dom; ov.dom.__vnode = nv;
    const changed = applyProps(inst, nv.props);
    if ((inst.__wrap.id || '') !== (nv.id || '')) inst.__wrap.id = nv.id || '';
    inst.__parentEvents = nv.customEvents;
    inst.__wrap.__dataset = nv.dataset || {};
    if (nv.id && nv.owner) nv.owner.__comps[nv.id] = inst;
    const hadSlot = inst.__slotVNodes && inst.__slotVNodes.length > 0;
    inst.__slotVNodes = nv.children;
    const hasSlot = nv.children.length > 0;
    if (changed || hadSlot || hasSlot) renderComp(inst);
    return;
  }
  if (nv.kind === 'el' && ov.kind === 'el' && nv.htmlTag === ov.htmlTag && nv.rawTag === ov.rawTag) {
    const el = ov.dom;
    nv.dom = el; el.__vnode = nv;
    el.__handlers = nv.handlers;
    el.__dataset = nv.dataset;
    updateElProps(el, nv);
    patchChildren(el, nv.children, ov.children);
    return;
  }
  const dom = mountVNode(nv);
  if (ov.dom && ov.dom.parentNode === parentEl) parentEl.replaceChild(dom, ov.dom);
  else parentEl.appendChild(dom);
}

// ============================ 实例（Page / Component） ============================
function makeSetData(inst, rerender) {
  return function (patch, cb) {
    if (patch && typeof patch === 'object') {
      for (const k of Object.keys(patch)) setByPath(inst.data, k, patch[k]);
    }
    try { rerender(); } catch (e) { logErr('render', e); }
    if (typeof cb === 'function') {
      try { cb(); } catch (e) { logErr('setData callback', e); }
    }
  };
}

function selectComp(inst, sel) {
  if (!sel) return null;
  const key = String(sel).replace(/^#/, '').split('.')[0];
  return (inst.__comps && inst.__comps[key]) || null;
}

function makeSelectorQuery(inst, scopeEl) {
  const queries = [];
  const q = {
    select(sel) {
      return {
        fields(opts) { queries.push({ sel, type: 'fields', opts: opts || {} }); return q; },
        boundingClientRect() { queries.push({ sel, type: 'rect' }); return q; },
        node() { queries.push({ sel, type: 'node' }); return q; },
        exec(cb) { run(cb); }
      };
    },
    selectAll(sel) { return { fields() { return q; }, exec(cb) { if (cb) cb([]); } }; },
    exec(cb) { run(cb); }
  };
  function run(cb) {
    const root = scopeEl || (inst.__page ? inst.__container : inst.__wrap);
    const res = queries.map((qq) => {
      let el = null;
      try { el = root ? root.querySelector(qq.sel) : null; } catch (e) { el = null; }
      if (!el) return null;
      if (qq.type === 'fields') {
        const rect = el.getBoundingClientRect();
        const out = {};
        const o = qq.opts;
        if (o.id) out.id = el.id;
        if (o.dataset) out.dataset = Object.assign({}, el.__dataset || {});
        if (o.rect || o.size) {
          out.width = rect.width; out.height = rect.height; out.left = rect.left; out.top = rect.top; out.right = rect.right; out.bottom = rect.bottom;
        }
        if (o.node) {
          if (el.tagName === 'CANVAS' && !el.createImage) el.createImage = () => new Image();
          out.node = el;
        }
        out.width = out.width != null ? out.width : rect.width;
        out.height = out.height != null ? out.height : rect.height;
        return out;
      }
      return el;
    });
    if (typeof cb === 'function') { try { cb(res); } catch (e) { logErr('SelectorQuery callback', e); } }
  }
  return q;
}

function defaultValue(type) {
  if (type === String) return '';
  if (type === Number) return 0;
  if (type === Boolean) return false;
  if (type === Array) return [];
  if (type === Object) return null;
  return null;
}

function createPageInstance(def) {
  const inst = { __page: true, __def: def, route: def.route, __comps: {}, __using: def.using || {}, data: deepClone(def.options.data || {}) };
  for (const k of Object.keys(def.options)) {
    if (k === 'data') continue;
    if (typeof def.options[k] === 'function') inst[k] = def.options[k].bind(inst);
  }
  inst.setData = makeSetData(inst, () => renderPage(inst));
  inst.selectComponent = (sel) => selectComp(inst, sel);
  inst.createSelectorQuery = () => makeSelectorQuery(inst, null);
  return inst;
}

function applyProps(inst, props) {
  let changed = false;
  for (const k of Object.keys(props || {})) {
    if (!sameVal(inst.data[k], props[k])) { inst.data[k] = props[k]; changed = true; }
  }
  return changed;
}

function createCompInstance(name, def, vnode) {
  const opts = def.options || {};
  const inst = { __comp: true, __def: def, __name: name, __using: def.using || {}, __comps: {}, __wrap: null, __parentEvents: {}, __slotVNodes: [], __readyCalled: false };
  const data = deepClone(opts.data || {});
  const props = opts.properties || {};
  for (const k of Object.keys(props)) {
    if (k in data) continue;
    const pd = props[k] || {};
    data[k] = pd.value !== undefined ? deepClone(pd.value) : defaultValue(pd.type);
  }
  inst.data = data;
  applyProps(inst, vnode.props);
  for (const k of Object.keys(opts.methods || {})) inst[k] = opts.methods[k].bind(inst);
  for (const k of Object.keys(opts)) {
    if (k === 'data' || k === 'properties' || k === 'methods' || k === 'lifetimes' || k === 'observers' || k === 'behaviors' || k === 'options') continue;
    if (typeof opts[k] === 'function') inst[k] = opts[k].bind(inst);
  }
  inst.setData = makeSetData(inst, () => renderComp(inst));
  inst.triggerEvent = (evName, detail) => {
    const reg = inst.__parentEvents && inst.__parentEvents[evName];
    if (!reg) return;
    const ev = {
      type: evName, detail: detail === undefined ? {} : detail, timeStamp: Date.now(),
      target: { id: (inst.__wrap && inst.__wrap.id) || '', dataset: (inst.__wrap && inst.__wrap.__dataset) || {} },
      currentTarget: { id: (inst.__wrap && inst.__wrap.id) || '', dataset: (inst.__wrap && inst.__wrap.__dataset) || {} }
    };
    callHandler(reg.owner, reg.handler, ev);
  };
  inst.selectComponent = (sel) => selectComp(inst, sel);
  inst.createSelectorQuery = () => makeSelectorQuery(inst, inst.__wrap);
  const life = opts.lifetimes || {};
  if (life.created) { try { life.created.call(inst); } catch (e) { logErr('lifetimes.created', e); } }
  if (life.attached) { try { life.attached.call(inst); } catch (e) { logErr('lifetimes.attached', e); } }
  else if (opts.attached) { try { opts.attached.call(inst); } catch (e) { logErr('attached', e); } }
  pendingReady.push(inst);
  return inst;
}

let suppressFlush = 0;
let flushing = false;
const pendingReady = [];
function flushReady() {
  if (suppressFlush > 0 || flushing) return;
  flushing = true;
  try {
    while (pendingReady.length) {
      const inst = pendingReady.shift();
      if (inst.__readyCalled || !inst.__wrap || !inst.__wrap.isConnected) continue;
      inst.__readyCalled = true;
      const life = inst.__def.options.lifetimes || {};
      try {
        if (life.ready) life.ready.call(inst);
        else if (inst.__def.options.ready) inst.__def.options.ready.call(inst);
      } catch (e) { logErr('lifetimes.ready', e); }
    }
  } finally { flushing = false; }
}

function renderPage(inst) {
  const newVs = buildVNodes(inst.__def.ast, inst, inst.data);
  const old = inst.__vchildren || [];
  inst.__vchildren = newVs;
  patchChildren(inst.__container, newVs, old);
  flushReady();
}

function renderComp(inst) {
  if (!inst.__wrap) return;
  const newVs = buildVNodes(inst.__def.ast, inst, inst.data);
  const old = inst.__vchildren || [];
  inst.__vchildren = newVs;
  patchChildren(inst.__wrap, newVs, old);
  flushReady();
}

// ============================ 事件 ============================
function callHandler(inst, name, ev) {
  if (!inst || !name) return;
  let fn = inst[name];
  if (typeof fn !== 'function') fn = null;
  if (!fn) { logOnce('noHandler:' + name, '事件处理函数不存在：' + name); return; }
  try {
    const r = fn.call(inst, ev);
    if (r && typeof r.catch === 'function') r.catch((e) => logErr('handler ' + name, e));
  } catch (e) {
    logErr('handler ' + name, e);
  }
}

function mapTouches(list) {
  const out = [];
  if (!list) return out;
  for (let i = 0; i < list.length; i++) {
    const t = list[i];
    out.push({ identifier: t.identifier, clientX: t.clientX, clientY: t.clientY, pageX: t.pageX, pageY: t.pageY });
  }
  return out;
}

function makeEvent(type, curEl, targetEl, domEvt) {
  const detail = {};
  if (type === 'input') detail.value = curEl.value;
  else if (type === 'change') {
    if (curEl.tagName === 'INPUT' && curEl.type === 'checkbox') detail.value = curEl.checked;
    else if (curEl.tagName === 'INPUT' && curEl.type === 'range') detail.value = Number(curEl.value);
    else if (curEl.tagName === 'SELECT') detail.value = curEl.value;
    else detail.value = curEl.value;
  }
  return {
    type: type, timeStamp: Date.now(), detail: detail,
    target: { id: (targetEl && targetEl.id) || '', dataset: (targetEl && targetEl.__dataset) || {} },
    currentTarget: { id: (curEl && curEl.id) || '', dataset: (curEl && curEl.__dataset) || {} },
    touches: mapTouches(domEvt && domEvt.touches), changedTouches: mapTouches(domEvt && domEvt.changedTouches)
  };
}

const DOM_EVENT_MAP = { click: 'tap', input: 'input', change: 'change', touchstart: 'touchstart', touchmove: 'touchmove', touchend: 'touchend', touchcancel: 'touchcancel', submit: 'submit' };
for (const domType of Object.keys(DOM_EVENT_MAP)) {
  shell.addEventListener(domType, (domEvt) => {
    const type = DOM_EVENT_MAP[domType];
    const origTarget = domEvt.target;
    let node = origTarget;
    while (node && node !== shell) {
      const hs = node.__handlers;
      if (hs && hs[type]) {
        const h = hs[type];
        const ev = makeEvent(type, node, origTarget, domEvt);
        callHandler(h.owner, h.handler, ev);
        if (h.catch) break;
      }
      node = node.parentNode;
    }
  }, true);
}
// 说明：capture=true 保证即使子节点 stopPropagation 也能走统一委托（原生小程序事件冒泡顺序由本循环还原）

// ============================ 页面栈 / 路由 ============================
function parseUrl(url) {
  const s = String(url || '');
  const qi = s.indexOf('?');
  const p = (qi < 0 ? s : s.slice(0, qi)).replace(/^\//, '');
  const query = {};
  if (qi >= 0) {
    for (const kv of s.slice(qi + 1).split('&')) {
      if (!kv) continue;
      const i = kv.indexOf('=');
      if (i > 0) query[decodeURIComponent(kv.slice(0, i))] = decodeURIComponent(kv.slice(i + 1));
    }
  }
  return { path: p, query };
}

function currentPage() { return stack[stack.length - 1] || null; }

function destroyTop() {
  const inst = stack.pop();
  if (!inst) return;
  try { if (inst.onUnload) inst.onUnload(); } catch (e) { logErr('onUnload', e); }
  if (inst.__container && inst.__container.parentNode) inst.__container.parentNode.removeChild(inst.__container);
}

function tabList() { return (appJson && appJson.tabBar && appJson.tabBar.list) || []; }

function updateChrome(inst) {
  const def = inst.__def;
  const win = appJson.window || {};
  const title = def.json.navigationBarTitleText || win.navigationBarTitleText || '';
  navTitleEl.textContent = title;
  navEl.style.background = def.json.navigationBarBackgroundColor || win.navigationBarBackgroundColor || '#0f766e';
  navEl.style.color = (def.json.navigationBarTextStyle || win.navigationBarTextStyle) === 'black' ? '#111827' : '#ffffff';
  backBtn.style.display = stack.length > 1 ? 'block' : 'none';
  const tabs = tabList();
  const idx = tabs.findIndex((t) => t.pagePath === inst.route);
  if (tabs.length && idx >= 0) {
    tabbarEl.style.display = 'flex';
    const color = appJson.tabBar.color || '#6b7280';
    const selColor = appJson.tabBar.selectedColor || '#0f766e';
    tabbarEl.querySelectorAll('button').forEach((b, i) => {
      b.style.color = i === idx ? selColor : color;
      b.classList.toggle('active', i === idx);
    });
  } else {
    tabbarEl.style.display = 'none';
  }
}

function openUrl(url, mode) {
  const { path, query } = parseUrl(url);
  if (mode === 'switchTab') {
    const top = currentPage();
    if (top && top.route === path) { try { if (top.onShow) top.onShow(); } catch (e) { logErr('onShow', e); } return; }
  }
  if (mode === 'navigateTo') {
    const top = currentPage();
    if (top) {
      try { if (top.onHide) top.onHide(); } catch (e) { logErr('onHide', e); }
      if (top.__container) top.__container.style.display = 'none';
    }
  } else {
    // reLaunch / switchTab / redirectTo / boot：清空页面栈
    while (stack.length) destroyTop();
  }
  let def;
  try { def = loadPageDef(path); } catch (e) {
    logErr('loadPageDef ' + path, e);
    const errDiv = document.createElement('div');
    errDiv.className = 'mp-err';
    errDiv.textContent = '页面加载失败：' + path + '\n' + ((e && e.message) || e);
    bodyEl.appendChild(errDiv);
    return;
  }
  const inst = createPageInstance(def);
  const container = document.createElement('div');
  container.className = 'mp-page';
  container.__page = inst;
  inst.__container = container;
  bodyEl.appendChild(container);
  stack.push(inst);
  updateChrome(inst);
  renderPage(inst);
  try { if (inst.onLoad) inst.onLoad(query); } catch (e) { logErr('onLoad ' + path, e); }
  try { if (inst.onShow) inst.onShow(); } catch (e) { logErr('onShow ' + path, e); }
}

function navigateBack() {
  if (stack.length <= 1) return;
  destroyTop();
  const top = currentPage();
  if (top) {
    if (top.__container) top.__container.style.display = '';
    updateChrome(top);
    try { if (top.onShow) top.onShow(); } catch (e) { logErr('onShow', e); }
  }
}
backBtn.addEventListener('click', navigateBack);

function loadPageDef(route) {
  const key = 'page:' + route;
  if (defCache.has(key)) return defCache.get(key);
  const jsonText = fileText(route + '.json');
  const json = jsonText ? JSON.parse(jsonText) : {};
  const using = {};
  for (const name of Object.keys(json.usingComponents || {})) {
    const p = pathJoin(pathDir(route), json.usingComponents[name]);
    using[name] = loadCompDef(p);
  }
  const wxml = fileText(route + '.wxml');
  if (wxml == null) throw new Error('缺少 ' + route + '.wxml');
  const ast = parseWXML(wxml);
  pendingReg = { type: 'page', captured: null };
  requireModule(route + '.js');
  const captured = pendingReg.captured;
  pendingReg = null;
  if (!captured) throw new Error(route + '.js 未调用 Page()');
  injectWxss(route + '.wxss');
  const def = { route, options: captured, ast, using, json };
  defCache.set(key, def);
  return def;
}

function loadCompDef(base) {
  const key = 'comp:' + base;
  if (defCache.has(key)) return defCache.get(key);
  const jsonText = fileText(base + '.json');
  const json = jsonText ? JSON.parse(jsonText) : {};
  const using = {};
  for (const name of Object.keys(json.usingComponents || {})) {
    using[name] = loadCompDef(pathJoin(pathDir(base), json.usingComponents[name]));
  }
  const wxml = fileText(base + '.wxml');
  if (wxml == null) throw new Error('缺少组件模板 ' + base + '.wxml');
  const ast = parseWXML(wxml);
  pendingReg = { type: 'comp', captured: null };
  requireModule(base + '.js');
  const captured = pendingReg.captured;
  pendingReg = null;
  if (!captured) throw new Error(base + '.js 未调用 Component()');
  injectWxss(base + '.wxss');
  const def = { base, options: captured, ast, using, json };
  defCache.set(key, def);
  return def;
}

// ============================ WXSS 注入 ============================
const BASE_CSS = `
#mp-shell * { box-sizing: border-box; }
#mp-body { font-size: calc(28 * var(--rpx)); }
.mp-view, .mp-swiper, .mp-swiper-item, .mp-scroll-view { display: block; }
.mp-text { display: inline; }
.mp-button { display: inline-block; margin: 0; padding: 0; border: none; background: transparent; font: inherit; color: inherit; cursor: pointer; }
.mp-button:disabled { cursor: not-allowed; }
.mp-input { display: block; outline: none; font: inherit; font-size: inherit; color: inherit; background: #fff; border: 1px solid #e5e7eb; }
.mp-input:focus { border-color: #0f766e; }
.mp-image { display: block; max-width: 100%; }
.mp-canvas { display: block; }
.mp-switch { width: 42px; height: 22px; accent-color: #0f766e; margin: 0; }
.mp-slider { width: 100%; accent-color: #0f766e; margin: 0; height: 28px; }
.mp-comp { display: contents; }
`;
function injectBaseStyles() {
  const style = document.createElement('style');
  style.setAttribute('data-src', '__base__');
  style.textContent = BASE_CSS;
  document.head.appendChild(style);
}
function transformWxss(css) {
  let out = css.replace(/(-?\d*\.?\d+)rpx/g, (_, n) => 'calc(' + n + ' * var(--rpx))');
  out = out.replace(/(^|[\s,{}>+~])page(?=[\s,{.:>+~])/g, '$1#mp-shell');
  return out;
}
function injectWxss(rel) {
  if (injectedStyles.has(rel)) return;
  injectedStyles.add(rel);
  const text = fileText(rel);
  if (!text) return;
  const style = document.createElement('style');
  style.setAttribute('data-src', rel);
  style.textContent = transformWxss(text);
  document.head.appendChild(style);
}

// ============================ wx.* shim ============================
function storageGet(key) {
  try {
    const raw = localStorage.getItem(key);
    if (raw == null) return '';
    try { return JSON.parse(raw); } catch (e) { return raw; }
  } catch (e) { return ''; }
}
function proxiedHttpUrl(url) {
  const s = String(url || '');
  if (config.apiOrigin && s.indexOf(config.apiOrigin) === 0) return s.slice(config.apiOrigin.length) || '/';
  return s;
}
function proxiedWsUrl(url) {
  const s = String(url || '');
  const httpOrigin = config.apiOrigin;
  const wsOrigin = config.wsOrigin;
  if (httpOrigin && s.indexOf('ws://' + httpOrigin.replace(/^https?:\/\//, '')) === 0) return wsOrigin + s.slice(('ws://' + httpOrigin.replace(/^https?:\/\//, '')).length);
  if (s.indexOf('wss://' + httpOrigin.replace(/^https?:\/\//, '')) === 0) return wsOrigin + s.slice(('wss://' + httpOrigin.replace(/^https?:\/\//, '')).length);
  return s;
}
function buildQuery(data) {
  if (!data || typeof data !== 'object') return '';
  const parts = [];
  for (const k of Object.keys(data)) {
    const v = data[k];
    if (v === undefined || v === null) continue;
    parts.push(encodeURIComponent(k) + '=' + encodeURIComponent(typeof v === 'object' ? JSON.stringify(v) : String(v)));
  }
  return parts.length ? '?' + parts.join('&') : '';
}
function loadImgEl(src) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error('图片加载失败'));
    img.src = src;
  });
}
function toast(title) {
  state.toasts.push({ title: String(title), at: Date.now() });
  const el = document.createElement('div');
  el.className = 'mp-toast';
  el.textContent = String(title);
  layerEl.appendChild(el);
  setTimeout(() => { if (el.parentNode) el.parentNode.removeChild(el); }, 1600);
}
function modal(opt) {
  const o = opt || {};
  const wrap = document.createElement('div');
  wrap.className = 'mp-modal';
  const box = document.createElement('div');
  box.className = 'mp-modal__box';
  const ti = document.createElement('div'); ti.className = 'mp-modal__title'; ti.textContent = o.title || '提示';
  const co = document.createElement('div'); co.className = 'mp-modal__content'; co.textContent = o.content || '';
  const btns = document.createElement('div'); btns.className = 'mp-modal__btns';
  const bc = document.createElement('button'); bc.className = 'cancel'; bc.textContent = o.cancelText || '取消';
  const bo = document.createElement('button'); bo.className = 'ok'; bo.textContent = o.confirmText || '确定';
  btns.appendChild(bc); btns.appendChild(bo);
  box.appendChild(ti); box.appendChild(co); box.appendChild(btns);
  wrap.appendChild(box);
  const close = (confirm) => {
    if (wrap.parentNode) wrap.parentNode.removeChild(wrap);
    if (confirm && typeof o.confirm === 'function') { try { o.confirm(); } catch (e) { logErr('modal confirm', e); } }
    if (typeof o.success === 'function') o.success({ confirm: confirm, cancel: !confirm });
  };
  bc.addEventListener('click', () => close(false));
  bo.addEventListener('click', () => close(true));
  layerEl.appendChild(wrap);
}

const wx = {
  // ---- 存储 ----
  getStorageSync(k) { return storageGet(k); },
  setStorageSync(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* ignore */ } },
  removeStorageSync(k) { try { localStorage.removeItem(k); } catch (e) { /* ignore */ } },
  getStorageInfoSync() { const keys = []; for (let i = 0; i < localStorage.length; i++) keys.push(localStorage.key(i)); return { keys, currentSize: 0, limitSize: 10240 }; },

  // ---- 网络 ----
  request(opt) {
    const o = opt || {};
    const method = (o.method || 'GET').toUpperCase();
    let url = proxiedHttpUrl(o.url);
    const headers = Object.assign({}, o.header || {});
    let body;
    if (method === 'GET' || method === 'HEAD') {
      url += buildQuery(o.data);
    } else if (o.data != null && typeof o.data === 'object' && !(o.data instanceof ArrayBuffer) && typeof FormData !== 'undefined' && !(o.data instanceof FormData)) {
      if (headers['Content-Type'] === 'application/json' || headers['content-type'] === 'application/json') body = JSON.stringify(o.data);
      else { body = JSON.stringify(o.data); headers['Content-Type'] = headers['Content-Type'] || 'application/json'; }
    } else {
      body = o.data;
    }
    const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const timer = ctrl ? setTimeout(() => { try { ctrl.abort(); } catch (e) { /* ignore */ } }, o.timeout || 15000) : null;
    fetch(url, { method, headers, body, signal: ctrl ? ctrl.signal : undefined })
      .then((res) => res.text().then((txt) => {
        let data = txt;
        try { data = txt ? JSON.parse(txt) : {}; } catch (e) { /* 保留文本 */ }
        if (timer) clearTimeout(timer);
        if (typeof o.success === 'function') o.success({ statusCode: res.status, data, header: {}, errMsg: 'request:ok' });
      }))
      .catch((err) => {
        if (timer) clearTimeout(timer);
        const aborted = err && err.name === 'AbortError';
        if (typeof o.fail === 'function') o.fail({ errMsg: aborted ? 'request:fail timeout' : ('request:fail ' + ((err && err.message) || err)) });
      });
  },
  uploadFile(opt) {
    const o = opt || {};
    const url = proxiedHttpUrl(o.url);
    const headers = Object.assign({}, o.header || {});
    delete headers['Content-Type'];
    delete headers['content-type'];
    const fd = new FormData();
    if (o.formData) for (const k of Object.keys(o.formData)) fd.append(k, o.formData[k] == null ? '' : String(o.formData[k]));
    fetch(o.filePath).then((r) => r.blob()).then((blob) => {
      const fname = 'asset.' + ((blob.type && blob.type.indexOf('png') >= 0) ? 'png' : 'jpg');
      fd.append(o.name || 'file', blob, fname);
      return fetch(url, { method: 'POST', headers, body: fd });
    }).then((res) => res.text().then((txt) => {
      if (typeof o.success === 'function') o.success({ statusCode: res.status, data: txt, errMsg: 'uploadFile:ok' });
    })).catch((err) => {
      if (typeof o.fail === 'function') o.fail({ errMsg: 'uploadFile:fail ' + ((err && err.message) || err) });
    });
  },

  // ---- 登录 / 路由 ----
  login(opt) {
    const o = opt || {};
    setTimeout(() => {
      try { if (typeof o.success === 'function') o.success({ code: 'dev001', errMsg: 'login:ok' }); } catch (e) { logErr('wx.login', e); }
    }, 5);
  },
  navigateTo(o) { openUrl(o && o.url, 'navigateTo'); },
  redirectTo(o) { openUrl(o && o.url, 'redirectTo'); },
  reLaunch(o) { openUrl(o && o.url, 'reLaunch'); },
  switchTab(o) { openUrl(o && o.url, 'switchTab'); },
  navigateBack(o) { navigateBack(); if (o && typeof o.success === 'function') o.success({}); },

  // ---- 界面 ----
  showToast(o) { toast((o && o.title) || ''); },
  hideToast() {},
  showLoading(o) { toast((o && o.title) || '加载中…'); },
  hideLoading() {},
  showModal(o) { modal(o); },
  showNavigationBarLoading() {},
  hideNavigationBarLoading() {},
  stopPullDownRefresh() {},
  setNavigationBarTitle(o) { if (o && o.title) navTitleEl.textContent = o.title; },
  nextTick(fn) { setTimeout(fn, 0); },
  setClipboardData(o) { try { navigator.clipboard && navigator.clipboard.writeText(o && o.data); } catch (e) { /* ignore */ } if (o && o.success) o.success({}); },

  // ---- 媒体 / 文件 ----
  getImageInfo(o) {
    const src = o && o.src;
    if (!src) { if (o && o.fail) o.fail({ errMsg: 'getImageInfo:fail no src' }); return; }
    loadImgEl(src).then((img) => {
      if (typeof o.success === 'function') o.success({ width: img.naturalWidth, height: img.naturalHeight, path: src, orientation: 'up', type: 'unknown' });
    }).catch(() => { if (typeof o.fail === 'function') o.fail({ errMsg: 'getImageInfo:fail' }); });
  },
  getFileInfo(o) {
    const fp = o && o.filePath;
    if (blobSizes[fp] != null) { setTimeout(() => o.success && o.success({ size: blobSizes[fp] }), 0); return; }
    fetch(fp).then((r) => r.blob()).then((b) => { blobSizes[fp] = b.size; if (typeof o.success === 'function') o.success({ size: b.size }); })
      .catch(() => { if (typeof o.fail === 'function') o.fail({ errMsg: 'getFileInfo:fail' }); });
  },
  chooseMedia(o) {
    const opt = o || {};
    const input = document.createElement('input');
    input.type = 'file'; input.accept = 'image/*'; input.style.display = 'none';
    document.body.appendChild(input);
    let done = false;
    const finish = (ok, payload) => {
      if (done) return; done = true;
      try { input.remove(); } catch (e) { /* ignore */ }
      if (ok) { if (typeof opt.success === 'function') opt.success(payload); }
      else if (typeof opt.fail === 'function') opt.fail(payload);
    };
    input.addEventListener('change', () => {
      const f = input.files && input.files[0];
      if (!f) { finish(false, { errMsg: 'chooseMedia:fail cancel' }); return; }
      const url = URL.createObjectURL(f);
      blobSizes[url] = f.size;
      finish(true, { tempFiles: [{ tempFilePath: url, size: f.size, fileType: 'image' }], type: 'image' });
    });
    input.addEventListener('cancel', () => finish(false, { errMsg: 'chooseMedia:fail cancel' }));
    input.click();
  },
  compressImage(o) {
    const opt = o || {};
    loadImgEl(opt.src).then((img) => {
      const nw = img.naturalWidth, nh = img.naturalHeight;
      const cw = opt.compressedWidth && opt.compressedWidth > 0 && opt.compressedWidth < nw ? Math.round(opt.compressedWidth) : nw;
      const ch = Math.max(1, Math.round(nh * cw / nw));
      const cv = document.createElement('canvas'); cv.width = cw; cv.height = ch;
      const ctx = cv.getContext('2d');
      ctx.fillStyle = '#ffffff'; ctx.fillRect(0, 0, cw, ch);
      ctx.drawImage(img, 0, 0, cw, ch);
      const q = Math.max(0.1, Math.min(1, (opt.quality == null ? 80 : opt.quality) / 100));
      cv.toBlob((blob) => {
        if (!blob) { if (typeof opt.fail === 'function') opt.fail({ errMsg: 'compressImage:fail' }); return; }
        const url = URL.createObjectURL(blob); blobSizes[url] = blob.size;
        if (typeof opt.success === 'function') opt.success({ tempFilePath: url });
      }, 'image/jpeg', q);
    }).catch(() => { if (typeof opt.fail === 'function') opt.fail({ errMsg: 'compressImage:fail' }); });
  },
  canvasToTempFilePath(o) {
    const opt = o || {};
    const src = opt.canvas;
    if (!src) { if (typeof opt.fail === 'function') opt.fail({ errMsg: 'canvasToTempFilePath:fail no canvas' }); return; }
    const sx = opt.x || 0, sy = opt.y || 0;
    const sw = opt.width || src.width, sh = opt.height || src.height;
    const dw = Math.round(opt.destWidth || sw), dh = Math.round(opt.destHeight || sh);
    const cv = document.createElement('canvas'); cv.width = dw; cv.height = dh;
    const ctx = cv.getContext('2d');
    ctx.fillStyle = '#ffffff'; ctx.fillRect(0, 0, dw, dh);
    try { ctx.drawImage(src, sx, sy, sw, sh, 0, 0, dw, dh); } catch (e) {
      if (typeof opt.fail === 'function') opt.fail({ errMsg: 'canvasToTempFilePath:fail draw' });
      return;
    }
    const mime = opt.fileType === 'png' ? 'image/png' : 'image/jpeg';
    const q = opt.quality == null ? 1 : Math.max(0.05, Math.min(1, opt.quality));
    cv.toBlob((blob) => {
      if (!blob) { if (typeof opt.fail === 'function') opt.fail({ errMsg: 'canvasToTempFilePath:fail blob' }); return; }
      const url = URL.createObjectURL(blob); blobSizes[url] = blob.size;
      if (typeof opt.success === 'function') opt.success({ tempFilePath: url });
    }, mime, q);
  },
  openBluetoothAdapter(o) { setTimeout(() => { if (o && o.fail) o.fail({ errMsg: 'openBluetoothAdapter:fail 预览运行时不支持蓝牙', errCode: 10001 }); }, 0); },
  createBLEConnection(o) { setTimeout(() => { if (o && o.fail) o.fail({ errMsg: 'createBLEConnection:fail 预览运行时不支持蓝牙' }); }, 0); },
  writeBLECharacteristicValue(o) { setTimeout(() => { if (o && o.fail) o.fail({ errMsg: 'writeBLECharacteristicValue:fail 预览运行时不支持蓝牙' }); }, 0); },
  closeBLEConnection() {},
  closeBluetoothAdapter() {},

  // ---- WebSocket ----
  connectSocket(o) {
    const opt = o || {};
    const url = proxiedWsUrl(opt.url);
    const sock = new WebSocket(url);
    const h = { open: [], message: [], close: [], error: [] };
    sock.onopen = () => { h.open.forEach((f) => { try { f({}); } catch (e) { logErr('socket open', e); } }); };
    sock.onmessage = (e) => { h.message.forEach((f) => { try { f({ data: e.data }); } catch (er) { logErr('socket message', er); } }); };
    sock.onclose = (e) => { h.close.forEach((f) => { try { f({ code: e.code, reason: e.reason }); } catch (er) { logErr('socket close', er); } }); };
    sock.onerror = () => { h.error.forEach((f) => { try { f({ errMsg: 'socket error' }); } catch (er) { /* ignore */ } }); };
    return {
      onOpen(f) { h.open.push(f); }, onMessage(f) { h.message.push(f); }, onClose(f) { h.close.push(f); }, onError(f) { h.error.push(f); },
      send(o2) { try { if (sock.readyState === 1) sock.send((o2 && o2.data) != null ? o2.data : ''); } catch (e) { /* ignore */ } },
      close(o2) { try { sock.close((o2 && o2.code) || 1000, (o2 && o2.reason) || ''); } catch (e) { /* ignore */ } }
    };
  }
};

// ============================ 启动 ============================
function buildTabBar() {
  tabbarEl.innerHTML = '';
  for (const t of tabList()) {
    const b = document.createElement('button');
    b.type = 'button';
    const dot = document.createElement('span'); dot.className = 'dot';
    const label = document.createElement('span'); label.textContent = t.text || '';
    b.appendChild(dot); b.appendChild(label);
    b.addEventListener('click', () => openUrl('/' + t.pagePath, 'switchTab'));
    tabbarEl.appendChild(b);
  }
  if (!tabList().length) tabbarEl.style.display = 'none';
}

function routeFromHash() {
  const h = decodeURIComponent((location.hash || '').replace(/^#/, ''));
  if (h) return h;
  const q = new URLSearchParams(location.search);
  const p = q.get('page');
  if (p) return '/' + p + (q.get('sn') ? '?sn=' + encodeURIComponent(q.get('sn')) : '');
  return '/' + ((appJson && appJson.pages && appJson.pages[0]) || 'pages/index/index');
}

async function boot() {
  injectBaseStyles();
  try {
    const res = await fetch('/__manifest.json', { cache: 'no-store' });
    manifest = await res.json();
  } catch (e) {
    bodyEl.innerHTML = '<div class="mp-err">无法读取 /__manifest.json（请通过 node tools/serve.mjs 打开本页）</div>';
    return;
  }
  config = { apiOrigin: manifest.apiOrigin || config.apiOrigin, wsOrigin: manifest.wsOrigin || config.wsOrigin };
  appJson = JSON.parse(fileText('app.json') || '{}');
  injectWxss('app.wxss');
  requireModule('app.js');
  if (!appInstance) { bodyEl.innerHTML = '<div class="mp-err">app.js 未调用 App()</div>'; return; }
  try { if (appInstance.onLaunch) appInstance.onLaunch({ path: parseUrl(routeFromHash()).path, query: {} }); } catch (e) { logErr('app.onLaunch', e); }
  buildTabBar();
  const rawRoute = routeFromHash();
  openUrl(rawRoute, 'boot');
  window.addEventListener('error', (ev) => { state.errors.push('window.error: ' + (ev.message || '')); });
  window.addEventListener('unhandledrejection', (ev) => { state.errors.push('unhandledrejection: ' + ((ev.reason && (ev.reason.message || ev.reason)) || '')); });
}

window.__mp = {
  state,
  config: () => config,
  currentPage: () => currentPage(),
  stack: () => stack.map((p) => p.route),
  launch: (url, mode) => openUrl(url, mode || 'reLaunch'),
  toast: toast
};

boot();