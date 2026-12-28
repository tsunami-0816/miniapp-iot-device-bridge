// tools/serve.mjs — 原生小程序 H5 预览开发服务器（零依赖，仅用于本地自测/截图，不是微信真机运行时）
// 用法：node tools/serve.mjs [--port 5188] [--api http://127.0.0.1:8098]
// 职责：
//   GET /                    → tools/index.html
//   GET /tools/*             → 预览运行时静态文件
//   GET /__manifest.json     → 全量源码文本（js/json/wxml/wxss），供浏览器端 runtime 同步模块加载
//   ANY /api/* 与 /files/*   → 同源代理到后端 127.0.0.1:8098（后端未配 CORS，预览页用同源代理规避）
//   WS 由 runtime 直连后端 8098（ws://127.0.0.1:8098/ws/device）
// 端口 5188 未登记 WORKFLOW_端口分配表（开发工具本地预览端口，不部署、不对公网暴露）；可用 --port 覆盖。
import http from 'node:http';
import net from 'node:net';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..');

function arg(name, def) {
  const i = process.argv.indexOf('--' + name);
  return i >= 0 && process.argv[i + 1] ? process.argv[i + 1] : def;
}
const PORT = Number(arg('port', process.env.PREVIEW_PORT || 5188));
const API = arg('api', process.env.API_ORIGIN || 'http://127.0.0.1:8098');
const API_URL = new URL(API);

const MIME = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8', '.png': 'image/png', '.jpg': 'image/jpeg',
  '.svg': 'image/svg+xml', '.ico': 'image/x-icon'
};
const TEXT_EXT = new Set(['.js', '.json', '.wxml', '.wxss']);
const SKIP_DIRS = new Set(['node_modules', 'dist', '.git', 'tests', 'evidence', 'docs']);

function collectManifest(dir, rel, files) {
  for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
    const r = rel ? rel + '/' + ent.name : ent.name;
    if (ent.isDirectory()) {
      if (SKIP_DIRS.has(ent.name) || (rel === '' && ent.name === 'tools')) continue;
      collectManifest(path.join(dir, ent.name), r, files);
    } else if (TEXT_EXT.has(path.extname(ent.name))) {
      files[r] = fs.readFileSync(path.join(dir, ent.name), 'utf8');
    }
  }
  return files;
}

function send(res, status, body, headers) {
  res.writeHead(status, Object.assign({ 'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store' }, headers || {}));
  res.end(body);
}

function proxyApi(req, res) {
  const headers = Object.assign({}, req.headers);
  headers.host = API_URL.host;
  delete headers.origin;
  delete headers.referer;
  const pReq = http.request({ hostname: API_URL.hostname, port: API_URL.port || 80, path: req.url, method: req.method, headers }, (pRes) => {
    res.writeHead(pRes.statusCode || 502, Object.assign({}, pRes.headers, { 'Cache-Control': 'no-store' }));
    pRes.pipe(res);
  });
  pReq.on('error', (e) => {
    send(res, 502, JSON.stringify({ code: 5002, message: '预览代理失败：后端 127.0.0.1:8098 未启动（' + e.code + '）', data: null }));
  });
  req.pipe(pReq);
}

const server = http.createServer((req, res) => {
  const u = new URL(req.url, 'http://localhost');
  const p = decodeURIComponent(u.pathname);
  if (p.startsWith('/api/') || p.startsWith('/files/') || p === '/api' || p === '/files') {
    proxyApi(req, res);
    return;
  }
  if (p === '/__manifest.json') {
    const files = collectManifest(ROOT, '', {});
    const body = JSON.stringify({ generatedAt: new Date().toISOString(), apiOrigin: API, wsOrigin: API.replace(/^http/, 'ws'), files });
    send(res, 200, body, { 'Content-Type': MIME['.json'] });
    return;
  }
  if (p === '/' || p === '/index.html') {
    const html = fs.readFileSync(path.join(HERE, 'index.html'));
    send(res, 200, html, { 'Content-Type': MIME['.html'] });
    return;
  }
  if (p.startsWith('/tools/')) {
    const fp = path.join(ROOT, p.replace(/^\/+/, ''));
    if (!fp.startsWith(path.join(ROOT, 'tools')) || !fs.existsSync(fp)) { send(res, 404, 'not found'); return; }
    send(res, 200, fs.readFileSync(fp), { 'Content-Type': MIME[path.extname(fp)] || 'application/octet-stream' });
    return;
  }
  send(res, 404, 'not found');
});

server.on('error', (e) => {
  if (e.code === 'EADDRINUSE') {
    process.stderr.write('端口 ' + PORT + ' 已被占用，请用 --port 换端口\n');
  } else {
    process.stderr.write('预览服务器错误：' + e.message + '\n');
  }
  process.exit(1);
});

function probeTcp(host, port) {
  return new Promise((resolve) => {
    const s = net.connect({ host, port });
    const done = (ok) => { s.destroy(); resolve(ok); };
    s.setTimeout(800, () => done(false));
    s.on('connect', () => done(true));
    s.on('error', () => done(false));
  });
}

server.listen(PORT, '127.0.0.1', async () => {
  const apiUp = await probeTcp(API_URL.hostname, Number(API_URL.port || 80));
  process.stdout.write(JSON.stringify({ listening: 'http://127.0.0.1:' + PORT, api: API, apiReachable: apiUp }) + '\n');
});