// utils/export.js — 导出校验与降质重试（D-31）
// 规则：导出边长 ≤1080px、体积 ≤200KB；超 200KB 自动降质重试 1 次（quality 0.92 → 0.60），
// 仍超限提示「请缩小裁切区域」且不丢失编辑态；导出失败给错误提示不丢状态。
const MAX_EDGE = 1080;
const MAX_BYTES = 200 * 1024;
const ATTEMPTS = [
  { quality: 0.92, label: '原质量 0.92' },
  { quality: 0.60, label: '降质重试 0.60' }
];

function exportSize(ratio) {
  if (ratio === '4:3') return { width: 1080, height: 810 };
  return { width: 1080, height: 608 }; // 16:9
}

function canvasToTempFile(canvas, width, height, quality) {
  return new Promise((resolve, reject) => {
    wx.canvasToTempFilePath({
      canvas,
      x: 0,
      y: 0,
      width,
      height,
      destWidth: width,
      destHeight: height,
      fileType: 'jpg',
      quality,
      success: (res) => resolve(res.tempFilePath),
      fail: (err) => reject({ code: 'EXPORT_FAIL', message: '导出失败：' + ((err && err.errMsg) || '') })
    });
  });
}

function fileSize(path) {
  return new Promise((resolve) => {
    try {
      wx.getFileInfo({ filePath: path, success: (res) => resolve(res.size || 0), fail: () => resolve(0) });
    } catch (e) {
      resolve(0);
    }
  });
}

/**
 * @param {object} opt {canvas, width, height, render(canvas,width,height)} render 负责把裁切区域干净地画满 canvas
 * @returns Promise<{path,width,height,sizeBytes,quality,attempts}>
 */
async function exportAsset(opt) {
  const width = opt.width;
  const height = opt.height;
  if (width > MAX_EDGE || height > MAX_EDGE) {
    const e = new Error('导出尺寸超过 1080px 上限');
    e.code = 'EXPORT_TOO_LARGE';
    throw e;
  }
  let last = null;
  for (let i = 0; i < ATTEMPTS.length; i++) {
    const a = ATTEMPTS[i];
    opt.render(opt.canvas, width, height, a.quality); // 关键：先重绘干净画面再导出
    const path = await canvasToTempFile(opt.canvas, width, height, a.quality);
    const size = await fileSize(path);
    last = { path, width, height, sizeBytes: size, quality: a.quality, attempts: i + 1 };
    if (size > 0 && size <= MAX_BYTES) return last;
  }
  const e = new Error('导出体积约 ' + Math.round((last ? last.sizeBytes : 0) / 1024) + 'KB 仍超过 200KB，请缩小裁切区域');
  e.code = 'EXPORT_TOO_LARGE';
  e.last = last;
  throw e;
}

module.exports = { exportSize, exportAsset, MAX_EDGE, MAX_BYTES };