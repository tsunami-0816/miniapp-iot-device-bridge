// tools/wxml.mjs — 零依赖 WXML 解析器（供 tools/build.mjs 校验 与 tools/runtime.js 预览渲染共用）
// 产出 AST：element { type:'element', tag, attrs:[{name,value}], children:[] } / text { type:'text', text }
// 规则：跳过 <!-- 注释 -->；属性值支持双/单引号，引号内 {{ ... }} 中的引号不截断；{{ }} 内允许 < > ? : 等运算符。

// 本工程模板统一使用显式自闭合（<input ... />）或成对闭合；不隐式吞掉任何标签，避免漏闭合被放过
const VOID_TAGS = new Set([]);

function parseWXML(src) {
  const root = { type: 'root', children: [] };
  const stack = [root];
  let i = 0;
  const n = src.length;
  const top = () => stack[stack.length - 1];

  function pushText(text) {
    if (!text) return;
    top().children.push({ type: 'text', text: text });
  }

  while (i < n) {
    const ch = src[i];
    if (ch === '{' && src[i + 1] === '{') {
      // 文本里的 {{ ... }} 整体保留，内部 < 不视为标签
      const end = src.indexOf('}}', i + 2);
      const stop = end < 0 ? n : end + 2;
      pushText(src.slice(i, stop));
      i = stop;
      continue;
    }
    if (ch !== '<') {
      let j = i;
      while (j < n && src[j] !== '<') {
        if (src[j] === '{' && src[j + 1] === '{') {
          const e = src.indexOf('}}', j + 2);
          j = e < 0 ? n : e + 2;
        } else {
          j++;
        }
      }
      pushText(src.slice(i, j));
      i = j;
      continue;
    }
    // 注释
    if (src.startsWith('<!--', i)) {
      const e = src.indexOf('-->', i + 4);
      i = e < 0 ? n : e + 3;
      continue;
    }
    // 闭合标签
    if (src[i + 1] === '/') {
      const e = src.indexOf('>', i + 2);
      if (e < 0) throw new Error('WXML 解析失败：闭合标签未结束 @' + i);
      const name = src.slice(i + 2, e).trim();
      let k = stack.length - 1;
      while (k > 0 && stack[k].tag !== name) k--;
      if (k === 0) throw new Error('WXML 解析失败：多余的闭合标签 </' + name + '> @' + i);
      if (k !== stack.length - 1) throw new Error('WXML 解析失败：标签未正确闭合，期望 </' + top().tag + '> 但遇到 </' + name + '> @' + i);
      stack.pop();
      i = e + 1;
      continue;
    }
    // 开始标签
    let j = i + 1;
    while (j < n && /[A-Za-z0-9_\-:]/.test(src[j])) j++;
    const tag = src.slice(i + 1, j);
    if (!tag) { pushText('<'); i++; continue; }
    const node = { type: 'element', tag: tag, attrs: [], children: [] };
    let selfClose = false;
    while (j < n) {
      while (j < n && /\s/.test(src[j])) j++;
      if (j >= n) break;
      if (src[j] === '/' && src[j + 1] === '>') { selfClose = true; j += 2; break; }
      if (src[j] === '>') { j++; break; }
      // 属性名
      const ns = j;
      while (j < n && !/[\s=>\/]/.test(src[j])) j++;
      const name = src.slice(ns, j);
      if (!name) { j++; continue; }
      while (j < n && /\s/.test(src[j])) j++;
      let value = '';
      if (src[j] === '=') {
        j++;
        while (j < n && /\s/.test(src[j])) j++;
        const q = src[j];
        if (q === '"' || q === "'") {
          j++;
          const vs = j;
          while (j < n && src[j] !== q) {
            if (src[j] === '{' && src[j + 1] === '{') {
              const e = src.indexOf('}}', j + 2);
              j = e < 0 ? n : e + 2;
            } else {
              j++;
            }
          }
          value = src.slice(vs, j);
          j++; // 跳过闭合引号
        } else {
          const vs = j;
          while (j < n && !/[\s>\/]/.test(src[j])) j++;
          value = src.slice(vs, j);
        }
      }
      node.attrs.push({ name: name, value: value });
    }
    top().children.push(node);
    if (!selfClose && !VOID_TAGS.has(tag)) stack.push(node);
    i = j;
  }
  if (stack.length !== 1) {
    throw new Error('WXML 解析失败：标签未闭合 <' + top().tag + '>');
  }
  return root.children;
}

function walk(nodes, fn) {
  for (const n of nodes) {
    fn(n);
    if (n.type === 'element' && n.children) walk(n.children, fn);
  }
}

export { parseWXML, walk };