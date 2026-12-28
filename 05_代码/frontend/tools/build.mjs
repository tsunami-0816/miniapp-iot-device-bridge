// tools/build.mjs — 原生小程序工程校验 + 产物打包（零依赖）
// 用法：node tools/build.mjs [--check-only]
// 校验：app.json 页面/分包页面四件套齐全、usingComponents 可解析、WXML 可解析且标签闭合、
//       JSON 合法、JS 语法可编译、页面/组件不得裸调 wx.request（必须走 utils/request.js）。
// 通过后把原生小程序包拷贝到 dist/mp-weixin（可直接导入微信开发者工具）。
// 退出码：0 通过；1 有错误。
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseWXML } from './wxml.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
export const ROOT = path.resolve(HERE, '..');
const DIST = path.join(ROOT, 'dist', 'mp-weixin');
const CHECK_ONLY = process.argv.includes('--check-only');

const EXCLUDE_DIRS = new Set(['node_modules', 'dist', 'tools', 'tests', 'evidence', 'docs', '.git']);
const EXCLUDE_ROOT_FILES = new Set(['package.json', 'package-lock.json', 'README.md', 'input_card.yaml', '_本目录说明.md']);

function walk(dir, rel, out) {
  for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
    const r = rel ? rel + '/' + ent.name : ent.name;
    if (ent.isDirectory()) {
      if (EXCLUDE_DIRS.has(ent.name)) continue;
      walk(path.join(dir, ent.name), r, out);
    } else {
      out.push(r);
    }
  }
  return out;
}

const errors = [];
const warnings = [];
const allFiles = walk(ROOT, '', []);
const fileSet = new Set(allFiles);
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), 'utf8');

function mustExist(rel, why) {
  if (!fileSet.has(rel)) { errors.push('缺少文件: ' + rel + ' (' + why + ')'); return false; }
  return true;
}

// ---- 1. app.json 页面与分包
let appJson = null;
try {
  appJson = JSON.parse(read('app.json'));
} catch (e) {
  errors.push('app.json 解析失败: ' + e.message);
}
const pagePaths = [];
if (appJson) {
  for (const p of appJson.pages || []) pagePaths.push(p);
  for (const sp of appJson.subpackages || appJson.subPackages || []) {
    for (const p of sp.pages || []) pagePaths.push(sp.root.replace(/\/$/, '') + '/' + p);
  }
  for (const p of pagePaths) {
    for (const ext of ['.js', '.json', '.wxml']) mustExist(p + ext, '页面四件套');
    if (!fileSet.has(p + '.wxss')) warnings.push('页面无 wxss: ' + p);
  }
  for (const t of (appJson.tabBar && appJson.tabBar.list) || []) {
    if (!pagePaths.includes(t.pagePath)) errors.push('tabBar 页面不在 pages 中: ' + t.pagePath);
  }
}
mustExist('app.js', '应用入口');
mustExist('app.wxss', '全局样式');
mustExist('project.config.json', '开发者工具工程配置');
mustExist('sitemap.json', '站点地图');
mustExist('utils/request.js', '统一请求封装');

// ---- 2. JSON / JS / WXML 逐文件校验
const jsonFiles = allFiles.filter((f) => f.endsWith('.json'));
const jsFiles = allFiles.filter((f) => f.endsWith('.js'));
const wxmlFiles = allFiles.filter((f) => f.endsWith('.wxml'));
const checkedJson = {};
for (const f of jsonFiles) {
  try { checkedJson[f] = JSON.parse(read(f)); } catch (e) { errors.push('JSON 解析失败: ' + f + ' — ' + e.message); }
}
const jsCache = {};
for (const f of jsFiles) {
  const code = read(f);
  jsCache[f] = code;
  try {
    // 仅做语法编译校验（不执行）：CommonJS 包在函数体内，与小程序模块一致
    new Function('require', 'module', 'exports', 'wx', 'App', 'Page', 'Component', 'getApp', code);
  } catch (e) {
    errors.push('JS 语法错误: ' + f + ' — ' + e.message);
  }
  if (!f.startsWith('utils/') && /\bwx\.request\s*\(/.test(code)) {
    errors.push('规范违反: ' + f + ' 直接调用 wx.request（必须走 utils/request.js）');
  }
}
for (const f of wxmlFiles) {
  try {
    parseWXML(read(f));
  } catch (e) {
    errors.push('WXML 校验失败: ' + f + ' — ' + e.message);
  }
}

// ---- 3. usingComponents 可解析
for (const f of jsonFiles) {
  const j = checkedJson[f];
  if (!j || !j.usingComponents) continue;
  for (const [name, ref] of Object.entries(j.usingComponents)) {
    const base = path.posix.normalize(path.posix.join(path.posix.dirname(f), ref));
    for (const ext of ['.js', '.json', '.wxml']) {
      if (!fileSet.has(base + ext)) errors.push('组件不可解析: ' + f + ' 引用 "' + name + '" → ' + base + ext + ' 不存在');
    }
  }
}

// ---- 4. 打包
const report = {
  ok: errors.length === 0,
  checkOnly: CHECK_ONLY,
  generatedAt: new Date().toISOString(),
  pages: pagePaths.length,
  components: jsonFiles.filter((f) => /^(components|pkg-media\/[\w-]+\/components)\//.test(f) && f.endsWith('index.json')).length,
  counts: { js: jsFiles.length, wxml: wxmlFiles.length, wxss: allFiles.filter((f) => f.endsWith('.wxss')).length, json: jsonFiles.length },
  files: 0,
  totalBytes: 0,
  errors,
  warnings
};

if (errors.length === 0 && !CHECK_ONLY) {
  fs.rmSync(DIST, { recursive: true, force: true });
  fs.mkdirSync(DIST, { recursive: true });
  const RUNTIME_EXT = new Set(['.js', '.json', '.wxml', '.wxss']);
  for (const f of allFiles) {
    if (f.indexOf('/') < 0 && EXCLUDE_ROOT_FILES.has(f)) continue;
    if (!RUNTIME_EXT.has(path.extname(f))) continue;
    const dest = path.join(DIST, f);
    fs.mkdirSync(path.dirname(dest), { recursive: true });
    fs.copyFileSync(path.join(ROOT, f), dest);
    report.files += 1;
    report.totalBytes += fs.statSync(dest).size;
  }
  fs.mkdirSync(path.join(ROOT, 'dist'), { recursive: true });
  fs.writeFileSync(path.join(ROOT, 'dist', 'build-report.json'), JSON.stringify(report, null, 2), 'utf8');
}

const out = JSON.stringify(report);
process.stdout.write(out + '\n');
process.exit(errors.length === 0 ? 0 : 1);