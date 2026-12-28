# -*- coding: utf-8 -*-
# MOCK: 本文件替代真实 ESP32 智能屏硬件（外部依赖）：用 paho-mqtt 模拟上线/心跳/状态上报/指令 ACK/OTA 分片接收与校验，
#       并支持故障注入；上线前替换为真机接入同一 MQTT 主题（iot/dev/{sn}/up|down/+）与 /api/devices/provision 签名协议。
"""
模拟智能屏设备（T06/T19）：纯本地联调用，不依赖真机。
能力：
  - 签名配网（X-Device-Id/X-Timestamp/X-Nonce/X-Sign=HMAC-SHA256(SHA-256_HEX(secret), deviceId+timestamp+nonce)）
  - MQTT 上行：online / heartbeat(10s) / state / cmd_ack / ota_ack
  - 下行处理：provision / cmd(param,asset) / ota_chunk / ota_verify / ota_rollback
  - OTA：1024B 分片按 offset 乱序可重组、sha256 校验、上报 success/rollback；支持故障注入
    fault: None | 'drop_once'（首片丢一次，验证 3s 重发）| 'out_of_order'（请求回退 2 片，验证 expected 续发）
           | 'bad_checksum'（校验失败，验证 CHECKSUM_MISMATCH 回滚且旧固件保留）
用法：python sim_device.py --sn device-001 --secret <签发返回的 secret> --fault none
"""
import argparse
import hashlib
import hmac
import json
import os
import threading
import time
import urllib.error
import urllib.request

import paho.mqtt.client as mqtt


def sha256_hex(b):
    if isinstance(b, str):
        b = b.encode('utf-8')
    return hashlib.sha256(b).hexdigest()


def make_client(client_id):
    try:
        return mqtt.Client(client_id=client_id, callback_api_version=mqtt.CallbackAPIVersion.VERSION2, clean_session=True)
    except Exception:
        return mqtt.Client(client_id=client_id, clean_session=True)


class SimDevice:
    def __init__(self, sn, secret, api_base='http://127.0.0.1:8098', mqtt_host='127.0.0.1', mqtt_port=1883,
                 fault=None, token=None, heartbeat_sec=10.0):
        self.sn = sn
        self.secret = secret
        self.key = sha256_hex(secret)   # 设备端与后端同法：key = SHA-256_HEX(secret)
        self.api_base = api_base.rstrip('/')
        self.mqtt_host = mqtt_host
        self.mqtt_port = mqtt_port
        self.fault = fault or 'none'
        self.token = token
        self.heartbeat_sec = heartbeat_sec
        self.connected = threading.Event()
        self.device_firmware = '1.0.0'
        self.state = {'brightness': 80, 'refreshInterval': 60, 'carousel': True, 'assetId': None, 'imageUrl': None}
        self.events = []            # 收到的事件流水（供 e2e 断言）
        self.ota_buffers = {}       # taskId -> {total, chunkSize:int, parts:{index:bytes}, done:bool}
        self._fault_fired = set()
        self.hold_asset_ack = False  # e2e 用：True 时暂存素材指令不回 ACK，直到 release_held_asset()（验证 current_asset_id 等 ACK 后才更新）
        self._held_assets = []
        self._running = False
        self._hb_thread = None
        self.client = make_client('sim-' + sn)

    # ------------------------------------------------------------------ MQTT 基础

    def start(self, timeout=8):
        self._running = True
        self.client.username_pw_set(None, None)
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message
        self.client.on_disconnect = lambda *a, **k: self.connected.clear()
        self.client.connect(self.mqtt_host, self.mqtt_port, keepalive=30)
        self.client.loop_start()
        if not self.connected.wait(timeout):
            raise RuntimeError('MQTT connect timeout')
        self._hb_thread = threading.Thread(target=self._heartbeat_loop, daemon=True)
        self._hb_thread.start()
        return self

    def stop(self):
        self._running = False
        try:
            self.client.loop_stop()
            self.client.disconnect()
        except Exception:
            pass

    def _on_connect(self, client, userdata, flags, rc, *args):
        client.subscribe('iot/dev/%s/down/+' % self.sn, qos=1)
        self.connected.set()
        self.publish_up('online', {'sn': self.sn, 'signal': 88, 'battery': 96})

    def publish_up(self, event, payload):
        self.client.publish('iot/dev/%s/up/%s' % (self.sn, event), json.dumps(payload, ensure_ascii=False), qos=1)

    def _heartbeat_loop(self):
        while self._running:
            time.sleep(self.heartbeat_sec)
            if self.connected.is_set():
                self.publish_up('heartbeat', {'signal': 88, 'battery': 96})

    def publish_state(self, extra=None):
        st = dict(self.state)
        st.update({'sn': self.sn, 'firmwareVer': self.device_firmware})
        if extra:
            st.update(extra)
        self.publish_up('state', st)

    # ------------------------------------------------------------------ 下行消息

    def _on_message(self, client, userdata, msg):
        try:
            topic = msg.topic
            parts = topic.split('/')
            if len(parts) != 5 or parts[3] != 'down':
                return
            name = parts[4]
            body = json.loads(msg.payload.decode('utf-8'))
            self.events.append({'t': time.time(), 'topic': name, 'body': body})
            if name == 'provision':
                self.on_provision(body)
            elif name == 'cmd':
                self.on_cmd(body)
            elif name == 'ota_chunk':
                self.on_ota_chunk(body)
            elif name == 'ota_verify':
                self.on_ota_verify(body)
            elif name == 'ota_rollback':
                self.on_ota_rollback(body)
        except Exception as e:  # 不让回调异常打断 loop
            self.events.append({'t': time.time(), 'error': repr(e)})

    def on_provision(self, body):
        self.publish_up('online', {'sn': self.sn, 'nonce': body.get('nonce'), 'signal': 88, 'battery': 96})

    def on_cmd(self, body):
        mid = body.get('messageId')
        ctype = body.get('type')
        payload = body.get('payload') or {}
        if ctype == 'param':
            for k in ('brightness', 'refreshInterval', 'carousel'):
                if k in payload:
                    self.state[k] = payload[k]
            self.publish_state({'applied': 'param'})
            self.publish_up('cmd_ack', {'messageId': mid, 'ok': True, 'result': {'applied': payload}})
        elif ctype == 'asset':
            if self.fault == 'asset_nack':
                # 故障注入：设备下载素材失败 → 回 ok=false，后端不应更新 current_asset_id
                self.publish_up('cmd_ack', {'messageId': mid, 'ok': False, 'result': {'error': 'ASSET_DOWNLOAD_FAILED'}})
                return
            if self.hold_asset_ack:
                self._held_assets.append(body)
                return
            self._apply_asset_cmd(body)
        else:
            self.publish_up('cmd_ack', {'messageId': mid, 'ok': True, 'result': {'type': ctype}})

    def release_held_asset(self):
        """释放被 hold_asset_ack 暂存的素材指令（按到达顺序处理并回 ACK）。"""
        held, self._held_assets = self._held_assets, []
        for b in held:
            self._apply_asset_cmd(b)
        return len(held)

    def _apply_asset_cmd(self, body):
        mid = body.get('messageId')
        payload = body.get('payload') or {}
        self.state['assetId'] = payload.get('assetId')
        self.state['imageUrl'] = payload.get('imageUrl')
        # 模拟下载并校验：GET 图片字节（失败也回执 ok=false）
        ok = True
        detail = None
        try:
            url = payload.get('imageUrl') or ''
            if url.startswith('/'):
                with urllib.request.urlopen(self.api_base + url, timeout=5) as r:
                    data = r.read()
                detail = {'bytes': len(data)}
        except Exception as e:
            ok = False
            detail = {'error': str(e)}
        self.publish_state({'applied': 'asset', 'assetId': payload.get('assetId')})
        self.publish_up('cmd_ack', {'messageId': mid, 'ok': ok, 'result': {'asset': detail, 'anim': payload.get('anim')}})

    # ------------------------------------------------------------------ OTA

    def on_ota_chunk(self, body):
        import base64
        task_id = body['taskId']
        index = int(body['index'])
        total = int(body['total'])
        chunk_size = int(body.get('chunkSize') or 1024)
        buf = self.ota_buffers.setdefault(task_id, {'total': total, 'chunkSize': chunk_size, 'parts': {}, 'done': False})
        buf['total'] = total
        buf['chunkSize'] = chunk_size

        if self.fault == 'drop_once' and index == 0 and task_id + '#drop' not in self._fault_fired:
            self._fault_fired.add(task_id + '#drop')
            return  # 丢弃首片不回 ack → 3s 后后端重发
        if self.fault == 'out_of_order' and index == 3 and task_id + '#ooo' not in self._fault_fired:
            self._fault_fired.add(task_id + '#ooo')
            buf['parts'][index] = base64.b64decode(body['data'])
            self.publish_up('ota_ack', {'taskId': task_id, 'index': index, 'ok': False, 'expected': max(0, index - 2)})
            return
        buf['parts'][index] = base64.b64decode(body['data'])
        self.publish_up('ota_ack', {'taskId': task_id, 'index': index, 'ok': True, 'isLast': bool(body.get('isLast'))})

    def on_ota_verify(self, body):
        task_id = body['taskId']
        ver = body.get('ver')
        expected = body.get('sha256')
        buf = self.ota_buffers.get(task_id)
        if not buf:
            self.publish_up('ota_ack', {'taskId': task_id, 'ok': False, 'reason': 'NO_BUFFER'})
            return
        total = buf['total']
        missing = [i for i in range(total) if i not in buf['parts']]
        raw = b''.join(buf['parts'].get(i, b'') for i in range(total))
        actual = sha256_hex(raw)
        if self.fault == 'bad_checksum' or missing or actual != expected:
            self.publish_up('ota_ack', {'taskId': task_id, 'ok': False, 'reason': 'CHECKSUM_MISMATCH'})
            self._report(task_id, 'rollback', 'CHECKSUM_MISMATCH')
            return
        self.device_firmware = ver
        buf['done'] = True
        self.publish_up('ota_ack', {'taskId': task_id, 'ok': True, 'reason': 'VERIFIED', 'ver': ver})
        self._report(task_id, 'success', None)
        self.publish_up('online', {'sn': self.sn, 'firmwareVer': ver, 'signal': 88, 'battery': 96})

    def on_ota_rollback(self, body):
        # 回滚保护：固件版本回退到升级前版本
        self.device_firmware = body.get('toVer') or self.device_firmware

    def _report(self, task_id, status, error_msg):
        if not self.token:
            return
        data = {'status': status}
        if error_msg:
            data['errorMsg'] = error_msg
        req = urllib.request.Request(self.api_base + '/api/ota/tasks/%s/report' % task_id,
                                     data=json.dumps(data).encode('utf-8'),
                                     headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + self.token},
                                     method='POST')
        try:
            with urllib.request.urlopen(req, timeout=8) as r:
                r.read()
        except Exception as e:
            self.events.append({'t': time.time(), 'report_error': repr(e)})

    # ------------------------------------------------------------------ 配网（HTTP 签名）

    def provision(self, api_base=None):
        base = (api_base or self.api_base).rstrip('/')
        ts = str(int(time.time() * 1000))
        nonce = os.urandom(8).hex()
        sign = hmac.new(self.key.encode('utf-8'), (self.sn + ts + nonce).encode('utf-8'), hashlib.sha256).hexdigest()
        req = urllib.request.Request(base + '/api/devices/provision',
                                     data=json.dumps({'sn': self.sn}).encode('utf-8'),
                                     headers={'Content-Type': 'application/json', 'X-Device-Id': self.sn,
                                              'X-Timestamp': ts, 'X-Nonce': nonce, 'X-Sign': sign},
                                     method='POST')
        try:
            with urllib.request.urlopen(req, timeout=8) as r:
                return r.status, json.loads(r.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode('utf-8', 'ignore') or '{}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sn', default='device-001')
    ap.add_argument('--secret', required=True)
    ap.add_argument('--api', default='http://127.0.0.1:8098')
    ap.add_argument('--mqtt-host', default='127.0.0.1')
    ap.add_argument('--mqtt-port', type=int, default=1883)
    ap.add_argument('--fault', default='none', choices=['none', 'drop_once', 'out_of_order', 'bad_checksum', 'asset_nack'])
    ap.add_argument('--token', default=None)
    ap.add_argument('--seconds', type=float, default=0, help='0=常驻；>0 运行 N 秒后退出')
    args = ap.parse_args()
    token = args.token
    if not token:
        try:
            req = urllib.request.Request(args.api.rstrip('/') + '/api/auth/login',
                                         data=json.dumps({'code': 'dev001'}).encode('utf-8'),
                                         headers={'Content-Type': 'application/json'}, method='POST')
            with urllib.request.urlopen(req, timeout=5) as r:
                token = json.loads(r.read().decode('utf-8'))['data']['token']
        except Exception:
            token = None
    dev = SimDevice(args.sn, args.secret, args.api, args.mqtt_host, args.mqtt_port, args.fault, token)
    dev.start()
    st, r = dev.provision()
    print('PROVISION', st, json.dumps(r, ensure_ascii=False))
    if args.seconds > 0:
        time.sleep(args.seconds)
        dev.stop()
        print('EVENTS', len(dev.events))
    else:
        while True:
            time.sleep(1)


if __name__ == '__main__':
    main()