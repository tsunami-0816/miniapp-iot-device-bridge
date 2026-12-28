// utils/ble.js — 蓝牙 BLE 工具骨架（D-26，T09）
// 诚实边界：微信开发者工具与桌面预览不支持真机蓝牙；本文件只提供协议骨架与降级提示，
// 真机 BLE 实测归第 9 步人工清单（协议见 docs/ble-protocol.md）。当前产品主链路走 MQTT 模拟设备。
// 降级策略：任何 wx.openBluetoothAdapter 不存在 / 返回 not support / errCode 10000 时，
// 统一返回 { supported:false, degrade:true, message:'开发者工具不支持真机蓝牙，走 MQTT 模拟' }，绝不抛异常导致崩页。

const DEGRADE_MSG = '开发者工具不支持真机蓝牙，走 MQTT 模拟';

function bleSupportReason() {
  if (typeof wx === 'undefined' || typeof wx.openBluetoothAdapter !== 'function') {
    return '当前运行环境不提供 wx.openBluetoothAdapter';
  }
  const sys = wx.getSystemInfoSync ? wx.getSystemInfoSync() : {};
  const platform = String(sys.platform || '').toLowerCase();
  if (platform === 'devtools' || platform === 'windows' || platform === 'mac' || platform === 'web') {
    return '开发者工具/桌面端不支持真机蓝牙';
  }
  return '';
}

function degrade(reason) {
  return {
    supported: false,
    degrade: true,
    message: DEGRADE_MSG,
    reason: reason || ''
  };
}

/** 打开蓝牙适配器。@returns Promise<{supported, degrade?, message?}> */
function openAdapter() {
  const reason = bleSupportReason();
  if (reason) return Promise.resolve(degrade(reason));
  return new Promise((resolve) => {
    wx.openBluetoothAdapter({
      success: () => resolve({ supported: true, degrade: false }),
      fail: (err) => resolve(degrade((err && err.errMsg) || 'openBluetoothAdapter fail'))
    });
  });
}

/**
 * 连接设备（BLE 配网通道骨架）。
 * @param {string} deviceId 设备蓝牙 ID
 * @returns Promise<{supported, degrade?, message?, deviceId?}>
 */
function connect(deviceId) {
  return openAdapter().then((r) => {
    if (!r.supported) return r;
    return new Promise((resolve) => {
      wx.createBLEConnection({
        deviceId,
        success: () => resolve({ supported: true, degrade: false, deviceId }),
        fail: (err) => resolve(degrade((err && err.errMsg) || 'createBLEConnection fail'))
      });
    });
  });
}

/**
 * 写特征值（配网凭证帧骨架，帧格式见 docs/ble-protocol.md）。
 * @param {object} opt {deviceId, serviceId, characteristicId, data(ArrayBuffer)}
 */
function writeCharacteristic(opt) {
  const reason = bleSupportReason();
  if (reason) return Promise.resolve(degrade(reason));
  return new Promise((resolve) => {
    wx.writeBLECharacteristicValue({
      deviceId: opt.deviceId,
      serviceId: opt.serviceId || '0000FFE0-0000-1000-8000-00805F9B34FB',
      characteristicId: opt.characteristicId || '0000FFE1-0000-1000-8000-00805F9B34FB',
      value: opt.data,
      success: () => resolve({ supported: true, degrade: false }),
      fail: (err) => resolve(degrade((err && err.errMsg) || 'writeBLECharacteristicValue fail'))
    });
  });
}

module.exports = { DEGRADE_MSG, openAdapter, connect, writeCharacteristic, bleSupportReason };