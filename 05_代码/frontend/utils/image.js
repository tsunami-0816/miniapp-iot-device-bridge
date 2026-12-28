// utils/image.js — 选图 + 两档压缩（D-29）
// 约束：只选 1 张图片；用户取消不报错；原图超 4000px 先提示降采样；压缩失败降级用原图并 WARN。
const MAX_EDGE = 4000;

function getImageInfo(src) {
  return new Promise((resolve, reject) => {
    wx.getImageInfo({
      src,
      success: (res) => resolve({ width: res.width, height: res.height, path: res.path || src }),
      fail: (err) => reject({ code: 'IMAGE_INFO', message: '读取图片信息失败：' + ((err && err.errMsg) || '') })
    });
  });
}

function getFileSize(path) {
  return new Promise((resolve) => {
    try {
      wx.getFileInfo({
        filePath: path,
        success: (res) => resolve(res.size || 0),
        fail: () => resolve(0)
      });
    } catch (e) {
      resolve(0);
    }
  });
}

function compressOne(src, opt) {
  return new Promise((resolve, reject) => {
    wx.compressImage({
      src,
      quality: opt.quality,
      compressedWidth: opt.compressedWidth,
      success: (res) => resolve(res.tempFilePath),
      fail: (err) => reject({ code: 'COMPRESS', message: (err && err.errMsg) || 'compress fail' })
    });
  });
}

/** 选 1 张图；取消时返回 null（不抛错）。 */
function chooseMedia() {
  return new Promise((resolve, reject) => {
    wx.chooseMedia({
      count: 1,
      mediaType: ['image'],
      sizeType: ['original', 'compressed'],
      sourceType: ['album', 'camera'],
      success: (res) => {
        const f = res && res.tempFiles && res.tempFiles[0];
        if (!f) { resolve(null); return; }
        resolve({ path: f.tempFilePath, sizeBytes: f.size || 0 });
      },
      fail: (err) => {
        const msg = (err && err.errMsg) || '';
        if (msg.toLowerCase().indexOf('cancel') >= 0) resolve(null);
        else reject({ code: 'CHOOSE', message: '选择图片失败：' + msg });
      }
    });
  });
}

/**
 * 选图 → 读尺寸 → 两档压缩（尺寸档 / 质量档）→ 选体积更小者。
 * @returns Promise<null | {path,width,height,sizeBytes,originWidth,originHeight,note,warn}>
 */
async function chooseAndCompress() {
  const picked = await chooseMedia();
  if (!picked) return null;
  const info = await getImageInfo(picked.path);
  const notes = [];
  const warn = [];
  let basePath = picked.path;
  let width = info.width;
  let height = info.height;

  // 超 4000px：先提示降采样（后端上限 4000px，超限会 4001）
  if (width > MAX_EDGE || height > MAX_EDGE) {
    const scale = MAX_EDGE / Math.max(width, height);
    notes.push('原图 ' + width + '×' + height + ' 超过 4000px，已降采样');
    try {
      basePath = await compressOne(picked.path, { compressedWidth: Math.round(width * scale), quality: 90 });
      const info2 = await getImageInfo(basePath);
      width = info2.width;
      height = info2.height;
    } catch (e) {
      warn.push('超限降采样失败，继续用原图');
    }
  }

  const tierAWidth = Math.min(width, 1080);
  let pathA = null;
  let pathB = null;
  try {
    pathA = await compressOne(basePath, { compressedWidth: tierAWidth, quality: 85 });
  } catch (e) {
    warn.push('尺寸档压缩失败，已降级用原图');
  }
  try {
    pathB = await compressOne(basePath, { compressedWidth: Math.min(width, 1440), quality: 65 });
  } catch (e) {
    warn.push('质量档压缩失败，已降级用原图');
  }
  const cands = [];
  if (pathA) cands.push({ path: pathA, tier: '尺寸档 ' + tierAWidth + 'px/q85' });
  if (pathB) cands.push({ path: pathB, tier: '质量档 ' + Math.min(width, 1440) + 'px/q65' });
  if (!cands.length) {
    const size = await getFileSize(basePath);
    return { path: basePath, width, height, sizeBytes: size || picked.sizeBytes || 0, originWidth: info.width, originHeight: info.height, note: notes.concat(['两档压缩均失败，使用原图（WARN）']).join('；'), warn };
  }
  let best = null;
  for (const c of cands) {
    const s = await getFileSize(c.path);
    const img = await getImageInfo(c.path);
    const item = { path: c.path, width: img.width, height: img.height, sizeBytes: s, tier: c.tier };
    if (!best || item.sizeBytes < best.sizeBytes) best = item;
  }
  notes.push('采用' + best.tier + '，体积 ' + best.sizeBytes + 'B');
  return {
    path: best.path,
    width: best.width,
    height: best.height,
    sizeBytes: best.sizeBytes,
    originWidth: info.width,
    originHeight: info.height,
    note: notes.join('；'),
    warn: warn.join('；')
  };
}

module.exports = { chooseAndCompress, getImageInfo, getFileSize, MAX_EDGE };