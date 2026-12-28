# -*- coding: utf-8 -*-
"""
端到端联调脚本（T24）：真实 HTTP + 真实 MQTT + 真实 WS + 真实 MySQL/Redis/RabbitMQ，不用任何 mock（登录为本地 mock code2session）。
覆盖链路：
  L1 登录&设备列表 / L2 凭证签发+签名配网+设备上线 / L3 WS 状态推送与指令 ACK、快照 /
  L4 指令参数下发（幂等/参数校验/离线 2001） / L5 素材上传-下发-删除 / L6 OTA 分片（重发 drop_once、乱序续发、成功、校验失败回滚、灰度）
  L7 离线/超时：timeout→RabbitMQ 延迟队列→failed
输出：e2e_result.json（每步 ok/detail/耗时），全部通过退出码 0。
运行前提：后端 8098 已启动；中间件 4 容器健康；python 依赖 paho-mqtt / websocket-client / Pillow。
"""
import hashlib
import hmac
import io
import json
import os
import random
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sim_device import SimDevice  # noqa: E402

BASE = os.environ.get('E2E_BASE', 'http://127.0.0.1:8098')
WS_BASE = os.environ.get('E2E_WS', 'ws://127.0.0.1:8098')
RESULTS = []
T0 = time.time()


def step(name, ok, detail=''):
    RESULTS.append({'name': name, 'ok': bool(ok), 'detail': str(detail)[:500], 'elapsed': round(time.time() - T0, 2)})
    print(('PASS ' if ok else 'FAIL ') + name + ' | ' + str(detail)[:200])
    if not ok:
        raise AssertionError(name + ': ' + str(detail))


def http(method, path, token=None, body=None, headers=None, raw=None, ctype='application/json', timeout=20):
    h = dict(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode('utf-8')
        h['Content-Type'] = ctype
    if raw is not None:
        data = raw
        h['Content-Type'] = ctype
    if token:
        h['Authorization'] = 'Bearer ' + token
    req = urllib.request.Request(BASE + path, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            content = r.read()
            ctype_resp = r.headers.get('Content-Type', '')
            if 'json' in ctype_resp:
                txt = content.decode('utf-8')
                return r.status, (json.loads(txt) if txt else {})
            return r.status, {'bytes': len(content), 'contentType': ctype_resp}
    except urllib.error.HTTPError as e:
        txt = e.read().decode('utf-8', 'ignore')
        try:
            return e.code, json.loads(txt)
        except Exception:
            return e.code, {'raw': txt}


def multipart(fields, files):
    boundary = '----e2e' + uuid.uuid4().hex
    buf = io.BytesIO()
    for k, v in fields.items():
        buf.write(('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (boundary, k, v)).encode('utf-8'))
    for k, (fname, content, ftype) in files.items():
        buf.write(('--%s\r\nContent-Disposition: form-data; name="%s"; filename="%s"\r\nContent-Type: %s\r\n\r\n' % (boundary, k, fname, ftype)).encode('utf-8'))
        buf.write(content)
        buf.write(b'\r\n')
    buf.write(('--%s--\r\n' % boundary).encode('utf-8'))
    return buf.getvalue(), 'multipart/form-data; boundary=' + boundary


def make_png(w=800, h=450, color=(30, 120, 220)):
    from PIL import Image, ImageDraw
    img = Image.new('RGB', (w, h), color)
    d = ImageDraw.Draw(img)
    d.rectangle([20, 20, w - 20, h - 20], outline=(255, 255, 255), width=4)
    out = io.BytesIO()
    img.save(out, format='PNG')
    return out.getvalue()


def wait_until(fn, timeout=15, interval=0.25, desc=''):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = fn()
        if last:
            return last
        time.sleep(interval)
    raise AssertionError('wait_until timeout: ' + desc + ' last=' + str(last))


def provision_signed(sn, secret, nonce, ts=None):
    """按 D-45 规则签名调 POST /api/devices/provision（key=SHA-256_HEX(secret)，签 sn+ts+nonce）。"""
    ts = str(int(time.time() * 1000)) if ts is None else str(ts)
    key = hashlib.sha256(secret.encode('utf-8')).hexdigest()
    sign = hmac.new(key.encode('utf-8'), (sn + ts + nonce).encode('utf-8'), hashlib.sha256).hexdigest()
    headers = {'X-Device-Id': sn, 'X-Timestamp': ts, 'X-Nonce': nonce, 'X-Sign': sign}
    return http('POST', '/api/devices/provision', headers=headers,
                raw=json.dumps({'sn': sn}).encode('utf-8'), ctype='application/json')


def count_ops(doc):
    methods = {'get', 'post', 'put', 'delete', 'patch'}
    n = 0
    for p, item in (doc.get('paths') or {}).items():
        if p.startswith('/api/'):
            n += len([m for m in item.keys() if m.lower() in methods])
    return n


def main():
    sfx = int(time.time())
    V_OK = '1.%d.%d' % (sfx % 50 + 10, sfx % 800 + 100)
    V_OOO = '1.%d.%d' % (sfx % 50 + 11, sfx % 800 + 101)
    V_BAD = '1.%d.%d' % (sfx % 50 + 12, sfx % 800 + 102)
    V_GRAY = '1.%d.%d' % (sfx % 50 + 13, sfx % 800 + 103)
    rep = {}

    # ---------------- L1 登录 + 设备列表 + 鉴权
    st, r = http('POST', '/api/auth/login', body={'code': 'dev001'})
    step('L1.1 登录成功返回 token/openid', st == 200 and r.get('code') == 0 and r['data']['token'], r.get('data', {}).get('openid'))
    token = r['data']['token']
    openid = r['data']['openid']
    st, r = http('POST', '/api/auth/login', body={'code': 'dev002'})
    token2 = r['data']['token']
    st, r = http('POST', '/api/auth/login', body={'code': ''})
    step('L1.2 空 code 返回 1001', r.get('code') == 1001, r.get('message'))
    st, r = http('GET', '/api/devices')
    step('L1.3 未登录 401/1002', st == 401 and r.get('code') == 1002, r.get('code'))
    st, r = http('GET', '/api/devices', token=token)
    step('L1.4 设备列表=3 台 seed', st == 200 and r['data']['total'] >= 3 and any(i['sn'] == 'device-001' for i in r['data']['items']), r['data']['total'])
    st, r = http('GET', '/api/devices/device-001', token=token2)
    step('L1.5 越权访问他人设备 403/1003', st == 403 and r.get('code') == 1003, r.get('code'))
    st, r = http('GET', '/api/devices/no-such-device', token=token)
    step('L1.6 不存在设备 404/1004', st == 404 and r.get('code') == 1004, r.get('code'))
    st, r = http('GET', '/v3/api-docs')
    paths = list((r.get('paths') or {}).keys()) if isinstance(r, dict) else []
    ops = count_ops(r) if isinstance(r, dict) else 0
    step('L1.7 OpenAPI 接口操作数=23', st == 200 and ops == 23, 'paths=%d ops=%d' % (len(paths), ops))
    rep['openapi_paths'] = len(paths)
    rep['openapi_ops'] = ops

    # ---------------- L2 凭证签发 + 签名配网 + 上线
    st, r = http('POST', '/api/devices/device-001/credential/issue', token=token)
    step('L2.1 凭证签发返回一次性 secret', st == 200 and r['code'] == 0 and len(r['data'].get('secret', '')) == 48, {k: v for k, v in r.get('data', {}).items() if k != 'secret'})
    secret = r['data']['secret']

    sim = SimDevice('device-001', secret, BASE, fault='none', token=token, heartbeat_sec=5.0)
    sim.start()
    wait_until(lambda: sim.connected.is_set(), 8, desc='sim mqtt connected')
    # 设备已自行上线（on_connect 发 online）
    st, r = wait_until(lambda: (lambda x: x if x[1].get('data', {}).get('online') else None)(http('GET', '/api/devices/device-001', token=token)), 8, desc='device-001 online')
    step('L2.2 设备上线 online=true', r['data']['online'] is True, 'seq=' + str(r['data'].get('stateSeq')))
    st, r = http('POST', '/api/devices/provision', headers={'X-Device-Id': 'device-001', 'X-Timestamp': str(int(time.time() * 1000)), 'X-Nonce': 'abc', 'X-Sign': 'deadbeef', 'Content-Type': 'application/json'}, raw=b'{"sn":"device-001"}', ctype='application/json')
    step('L2.3 配网错误签名 2002', r.get('code') == 2002, r.get('code'))
    st, r = sim.provision()
    step('L2.4 配网正确签名通过（PENDING）', st == 200 and r.get('code') == 0 and r['data'].get('state') == 'PENDING', r.get('data'))
    wait_until(lambda: len([e for e in sim.events if e.get('topic') == 'provision']) > 0, 8, desc='sim got down/provision')

    # 5.5 返工 I-05：nonce 重放拒绝（同一 (sn, nonce) 二次提交 → 2002）
    replay_nonce = 'e2e-replay-%d' % sfx
    st1, r1 = provision_signed('device-001', secret, replay_nonce)
    st2, r2 = provision_signed('device-001', secret, replay_nonce)
    step('L2.5 nonce 重放被拒 2002', st1 == 200 and r1.get('code') == 0 and r2.get('code') == 2002 and 'nonce' in (r2.get('message') or ''),
         (r1.get('code'), r2.get('code'), r2.get('message')))

    # 5.5 返工 I-01：online 过滤 total 必须按过滤后重算（分页前后一致，items 全为在线/离线）
    wait_until(lambda: ((http('GET', '/api/devices/device-001', token=token)[1].get('data', {}) or {}).get('online') is True), 8, desc='device-001 online before filter check')
    st, r_all = http('GET', '/api/devices?page=1&size=100', token=token)
    total_all = r_all['data']['total']
    online_in_all = [x['sn'] for x in r_all['data']['items'] if x.get('online') is True]
    st, r_on = http('GET', '/api/devices?online=true&page=1&size=1', token=token)
    st, r_off = http('GET', '/api/devices?online=false&page=1&size=100', token=token)
    off_items = r_off['data']['items']
    on_ok = (r_on.get('code') == 0 and r_on['data']['total'] == len(online_in_all)
             and len(r_on['data']['items']) == min(1, len(online_in_all))
             and all(x.get('online') is True for x in r_on['data']['items'])
             and r_off.get('code') == 0 and r_off['data']['total'] == total_all - len(online_in_all)
             and all(x.get('online') is False for x in off_items) and len(off_items) == total_all - len(online_in_all))
    step('L2.6 设备列表 online 过滤 total 按过滤后重算', on_ok,
         'all=%d online=%d onlineTotal=%s onlineItems=%d offlineTotal=%s' % (
             total_all, len(online_in_all), r_on['data'].get('total'), len(r_on['data'].get('items', [])), r_off['data'].get('total')))

    # 5.5 返工 I-05：配网 30s 未上线 → 服务端判定 2003（后台等待 32s，与 L3-L6 重叠执行）
    probe_timeout = {}

    def _provision_timeout_probe():
        try:
            s, rr = http('POST', '/api/devices/device-002/credential/issue', token=token)
            if rr.get('code') != 0:
                probe_timeout['ok'] = False
                probe_timeout['detail'] = 'issue credential failed: %r' % (rr,)
                return
            sec2 = rr['data']['secret']
            n1 = 'e2e-timeout-%d-a' % sfx
            s1, rp1 = provision_signed('device-002', sec2, n1)
            if rp1.get('code') != 0 or rp1.get('data', {}).get('state') != 'PENDING':
                probe_timeout['ok'] = False
                probe_timeout['detail'] = 'device-002 provision not pending: %r' % (rp1,)
                return
            # 重复提交（新 nonce、30s 会话窗内）应复用会话、不重复下发
            s2, rp2 = provision_signed('device-002', sec2, 'e2e-timeout-%d-b' % sfx)
            reuse_ok = rp2.get('code') == 0 and rp2.get('data', {}).get('reused') is True and rp2.get('data', {}).get('mqttSent') is False
            time.sleep(32)
            s3, logs = http('GET', '/api/devices/device-002/logs?page=1&size=20', token=token)
            items = logs.get('data', {}).get('items', []) or []
            hit = [x for x in items if x.get('event') == 'PROVISION_TIMEOUT']
            log_ok = bool(hit) and hit[0].get('level') == 'WARN' and '2003' in (hit[0].get('detail') or '')
            probe_timeout['reuse_ok'] = reuse_ok
            probe_timeout['ok'] = reuse_ok and log_ok
            probe_timeout['detail'] = 'reuse=%s log=%s' % (reuse_ok, (hit[0] if hit else [x.get('event') for x in items[:6]]))
        except Exception as e:  # noqa: BLE001
            probe_timeout['ok'] = False
            probe_timeout['detail'] = repr(e)

    probe_thread = threading.Thread(target=_provision_timeout_probe, daemon=True)
    probe_thread.start()

    # ---------------- L3 WS 推送 + 快照
    for _k in ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'http_proxy', 'https_proxy', 'all_proxy'):
        os.environ.pop(_k, None)
    os.environ['NO_PROXY'] = '127.0.0.1,localhost'
    import websocket
    ws = None
    ws_msgs = []
    try:
        ws = websocket.create_connection(WS_BASE + '/ws/device?token=' + token, timeout=5)
        ws.settimeout(5)
        snap = None
        deadline = time.time() + 6
        while time.time() < deadline:
            m = json.loads(ws.recv())
            ws_msgs.append(m)
            if m.get('type') == 'state' and m.get('data', {}).get('snapshot') is True:
                snap = m
                break
        snap = snap or {}
        step('L3.1 WS 连接成功并收到 state 快照', snap.get('type') == 'state' and snap.get('data', {}).get('snapshot') is True and len(snap['data'].get('devices', [])) >= 1, 'devices=' + str(len(snap.get('data', {}).get('devices', []))))
        st, r = http('GET', '/api/devices/device-001/snapshot', token=token)
        step('L3.2 快照 seq 与 serverSeq 可读', st == 200 and r['data']['serverSeq'] >= 1 and r['data']['seq'] >= 1, (r['data'].get('seq'), r['data'].get('serverSeq')))
    except Exception as e:
        step('L3.1 WS 连接成功并收到 state 快照', False, repr(e))
        ws = None

    # ---------------- L4 参数指令
    bad_st, bad_r = http('POST', '/api/devices/device-001/commands', token=token, body={'type': 'param', 'payload': {'brightness': 200}})
    step('L4.1 参数越界 brightness=200 → 400/1001', bad_st == 400 and bad_r.get('code') == 1001, bad_r.get('message'))
    bad_st, bad_r = http('POST', '/api/devices/device-001/commands', token=token, body={'type': 'param', 'payload': {'refreshInterval': 3}})
    step('L4.2 参数越界 refreshInterval=3 → 1001', bad_r.get('code') == 1001, bad_r.get('message'))
    # 5.5 返工 I-04：指令通道禁止直发 asset/ota（防绕过素材归属/OTA 版本校验），必须走 /assets/{id}/deploy、/ota/tasks
    bad_st, bad_r = http('POST', '/api/devices/device-001/commands', token=token, body={'type': 'ota', 'payload': {'ver': '9.9.9'}})
    step('L4.2b 指令通道直发 ota/asset 被拒 → 400/1001（走专用业务接口）', bad_st == 400 and bad_r.get('code') == 1001 and '专用' in (bad_r.get('message') or ''), bad_r.get('message'))
    mid = str(uuid.uuid4())
    st, r = http('POST', '/api/devices/device-001/commands', token=token, body={'type': 'param', 'payload': {'brightness': 55, 'carousel': False}, 'messageId': mid})
    step('L4.3 参数下发成功 pending', st == 200 and r['code'] == 0 and r['data']['status'] == 'pending' and r['data']['messageId'] == mid, r['data'].get('status'))
    def cmd_status():
        s, rr = http('GET', '/api/commands/' + mid, token=token)
        if rr.get('code') == 0 and rr['data']['status'] == 'acked':
            return rr['data']
        return None
    c = wait_until(cmd_status, 10, desc='param ack')
    step('L4.4 设备 ACK 后状态 acked', c['status'] == 'acked' and c['ackAt'], c.get('ackAt'))
    st, r = http('POST', '/api/devices/device-001/commands', token=token, body={'type': 'param', 'payload': {'brightness': 66}, 'messageId': mid})
    step('L4.5 同 messageId 幂等返回原记录', st == 200 and r['code'] == 0 and r['data'].get('idempotentHit') is True and r['data']['payload']['brightness'] == 55, r['data'].get('idempotentHit'))
    st, r = http('GET', '/api/devices/device-001/commands', token=token)
    step('L4.6 设备指令记录分页可查', st == 200 and r['data']['total'] >= 1, r['data']['total'])
    st, r = http('POST', '/api/devices/device-002/commands', token=token, body={'type': 'param', 'payload': {'brightness': 10}})
    step('L4.7 离线设备下发 → 200/2001', r.get('code') == 2001, r.get('code'))
    if ws:
        try:
            got_cmd_result = False
            got_state = False
            deadline = time.time() + 4
            while time.time() < deadline and not (got_cmd_result and got_state):
                try:
                    m = json.loads(ws.recv())
                    ws_msgs.append(m)
                    if m.get('type') == 'cmd_result' and m.get('data', {}).get('messageId') == mid:
                        got_cmd_result = True
                    if m.get('type') == 'state' and m.get('data', {}).get('seq'):
                        got_state = True
                except Exception:
                    break
            step('L4.8 WS 收到 cmd_result + state 推送', got_cmd_result and got_state, 'cmd_result=%s state=%s' % (got_cmd_result, got_state))
        except Exception as e:
            step('L4.8 WS 收到 cmd_result + state 推送', False, repr(e))
    st, r = http('GET', '/api/devices/device-001/logs?level=INFO', token=token)
    step('L4.9 设备日志有事件流水', st == 200 and r['data']['total'] >= 1, r['data']['total'])

    # ---------------- L5 素材
    png = make_png(1280, 720)
    body_bytes, ctype = multipart({'animType': 'fade', 'durationMs': '600', 'ratio': '16:9'}, {'file': ('test.png', png, 'image/png')})
    st, r = http('POST', '/api/assets', token=token, raw=body_bytes, ctype=ctype)
    step('L5.1 上传 png 成功并生成缩略图', st == 200 and r['code'] == 0 and r['data']['width'] == 1280 and r['data']['anim']['type'] == 'fade', r.get('data'))
    asset_id = r['data']['id']
    step('L5.2 返回 imageUrl/thumbUrl', r['data']['imageUrl'].startswith('/files/assets/') and r['data']['thumbUrl'].startswith('/files/assets/'), r['data']['imageUrl'])
    st0, _ = http('GET', r['data']['imageUrl'])
    st10, _ = http('GET', r['data']['thumbUrl'])
    step('L5.3 静态图片 HTTP 可下载', st0 == 200 and st10 == 200, (st0, st10))
    badp = multipart({}, {'file': ('huge.png', b'x' * (2 * 1024 * 1024 + 10), 'image/png')})
    st, r = http('POST', '/api/assets', token=token, raw=badp[0], ctype=badp[1])
    step('L5.4 超过 2MB → 400/4001', st == 400 and r.get('code') == 4001, r.get('code'))
    badp = multipart({}, {'file': ('note.txt', b'hello', 'text/plain')})
    st, r = http('POST', '/api/assets', token=token, raw=badp[0], ctype=badp[1])
    step('L5.5 非图片类型 → 4001', r.get('code') == 4001, r.get('code'))
    st, r = http('GET', '/api/assets', token=token)
    step('L5.6 素材列表包含新素材', st == 200 and any(i['id'] == asset_id for i in r['data']['items']), r['data']['total'])
    st, r = http('GET', '/api/assets/%d' % asset_id, token=token)
    step('L5.7 素材详情含 anim', st == 200 and r['data']['anim']['durationMs'] == 600, r['data'].get('anim'))
    # 5.5 返工 I-02/I-06：下发时让设备暂不回 ACK（hold_asset_ack），验证 currentAssetId 只在 ACK 成功后才更新
    def dev_asset():
        s, rr = http('GET', '/api/devices/device-001', token=token)
        return rr.get('data', {}) if rr.get('code') == 0 else {}

    def cmd_data(mid):
        s, rr = http('GET', '/api/commands/' + mid, token=token)
        return rr.get('data') if rr.get('code') == 0 else None

    sim.hold_asset_ack = True
    st, r = http('POST', '/api/assets/%d/deploy' % asset_id, token=token, body={'sn': 'device-001'})
    step('L5.8 素材下发成功（pending，设备尚未 ACK）', st == 200 and r['code'] == 0 and r['data'].get('status') == 'pending', r['data'].get('status'))
    dmid = r['data']['messageId']
    time.sleep(1.0)
    before_ack = dev_asset().get('currentAssetId')
    step('L5.9a 下发后未 ACK：currentAssetId 不变（不提前改）', before_ack != asset_id, before_ack)
    released = sim.release_held_asset()
    c = wait_until(lambda: (lambda x: x if x and x.get('status') == 'acked' else None)(cmd_data(dmid)), 10, desc='asset ack')
    cur = wait_until(lambda: (lambda x: x if x.get('currentAssetId') == asset_id else None)(dev_asset()), 6, desc='currentAssetId after ack')
    step('L5.9b 设备 ACK 后 currentAssetId 更新为新素材', c.get('status') == 'acked' and cur.get('currentAssetId') == asset_id and released >= 1,
         (c.get('status'), cur.get('currentAssetId'), released))
    sim.hold_asset_ack = False
    # 5.5 返工 I-02：设备 ACK(ok=false) 失败场景 → currentAssetId 保持旧值
    png2 = make_png(640, 360, color=(200, 60, 60))
    bb2, ct2 = multipart({'animType': 'fade', 'durationMs': '500', 'ratio': '16:9'}, {'file': ('test2.png', png2, 'image/png')})
    st, r = http('POST', '/api/assets', token=token, raw=bb2, ctype=ct2)
    asset2 = r['data']['id']
    sim.fault = 'asset_nack'
    st, r = http('POST', '/api/assets/%d/deploy' % asset2, token=token, body={'sn': 'device-001'})
    fmid = r['data']['messageId']
    fc = wait_until(lambda: (lambda x: x if x and x.get('status') in ('failed', 'timeout') else None)(cmd_data(fmid)), 10, desc='asset nack failed')
    time.sleep(0.5)
    after_nack = dev_asset().get('currentAssetId')
    step('L5.9c 设备 ACK(ok=false) 后 currentAssetId 保持旧素材', fc.get('status') == 'failed' and after_nack == asset_id, (fc.get('status'), after_nack))
    sim.fault = 'none'
    st, r = http('DELETE', '/api/assets/%d' % asset2, token=token)
    st, r = http('DELETE', '/api/assets/%d' % asset_id, token=token)
    step('L5.10 删除素材 200', st == 200 and r.get('code') == 0, r.get('code'))
    st2, r2 = http('GET', '/api/assets/%d' % asset_id, token=token)
    step('L5.11 软删后详情 404', st2 == 404 and r2.get('code') == 1004, r2.get('code'))

    ws and ws.close()

    # ---------------- L6 OTA
    def upload_version(ver, data, gray=None, note='e2e'):
        fields = {'ver': ver, 'releaseNote': note}
        if gray:
            fields['grayList'] = gray
        b, ct = multipart(fields, {'file': ('fw.bin', data, 'application/octet-stream')})
        return http('POST', '/api/ota/versions', token=token, raw=b, ctype=ct)

    def wait_task(task_id, target, timeout=40):
        def check():
            s, rr = http('GET', '/api/ota/tasks/' + task_id, token=token)
            if rr.get('code') == 0 and rr['data']['status'] in target:
                return rr['data']
            return None
        return wait_until(check, timeout, interval=0.3, desc='ota task ' + task_id + ' -> ' + str(target))

    st, r = upload_version('bad', b'abc')
    step('L6.1 非法版本号 1001', r.get('code') == 1001, r.get('code'))
    # 5.5 返工 I-04：非管理员（dev002 的 openid 不在 admin-openids 白名单）上传固件 → 403/1003
    bb_deny, ct_deny = multipart({'ver': '9.9.9', 'releaseNote': 'deny'}, {'file': ('fw.bin', os.urandom(64), 'application/octet-stream')})
    st, r = http('POST', '/api/ota/versions', token=token2, raw=bb_deny, ctype=ct_deny)
    step('L6.1b 非管理员上传固件 → 403/1003', st == 403 and r.get('code') == 1003 and '管理员' in (r.get('message') or ''), (st, r.get('code'), r.get('message')))
    fw_ok = os.urandom(8 * 1024)      # 8KB → 8 片
    st, r = upload_version(V_OK, fw_ok)
    step('L6.2 上传固件 %s 成功' % V_OK, st == 200 and r['code'] == 0 and r['data']['chunkTotal'] == 8 and len(r['data']['sha256']) == 64, r['data'].get('chunkTotal'))
    st, r2 = upload_version(V_OK, fw_ok)
    step('L6.3 重复版本号 409/1005', st == 409 and r2.get('code') == 1005, r2.get('code'))
    st, r = http('GET', '/api/ota/versions?page=1&size=5', token=token)
    step('L6.4 版本列表可查', st == 200 and any(i['ver'] == V_OK for i in r['data']['items']), r['data']['total'])
    st, r = http('GET', '/api/ota/versions/latest?sn=device-001&currentVer=' + (http('GET', '/api/devices/device-001', token=token)[1]['data']['firmwareVer']), token=token)
    step('L6.5 latest 返回可升级版本', st == 200 and r['data'].get('ver') == V_OK and r['data'].get('update') is True, r['data'].get('ver'))

    # 6.6 成功场景 + drop_once 重发
    sim.fault = 'drop_once'
    sim.ota_buffers.clear()
    st, r = http('POST', '/api/ota/tasks', token=token, body={'sn': 'device-001', 'ver': V_OK})
    step('L6.6 创建 OTA 任务 pending', st == 200 and r['code'] == 0 and r['data']['status'] == 'pending', r['data'].get('taskId'))
    task_ok = r['data']['taskId']
    # 防重锁：同设备再建任务 → 1005
    st2, r2 = http('POST', '/api/ota/tasks', token=token, body={'sn': 'device-001', 'ver': V_OK})
    step('L6.7 同设备并发建任务被防重锁拦截 409/1005', st2 == 409 and r2.get('code') == 1005, (st2, r2.get('code')))
    done = wait_task(task_ok, ('success',), timeout=40)
    step('L6.8 [drop_once] OTA 重发后 success 且 8/8', done['status'] == 'success' and done['confirmedChunk'] == 8 and done['percent'] == 100, (done['status'], done['confirmedChunk']))
    st, r = http('GET', '/api/devices/device-001', token=token)
    step('L6.9 设备 firmwareVer 升级为 ' + V_OK, r['data']['firmwareVer'] == V_OK, r['data']['firmwareVer'])

    # 6.10 out_of_order 续发
    fw_ooo = os.urandom(6 * 1024)     # 6 片
    st, r = upload_version(V_OOO, fw_ooo)
    step('L6.10 上传固件 %s' % V_OOO, r.get('code') == 0, r.get('data', {}).get('chunkTotal'))
    sim.fault = 'out_of_order'
    st, r = http('POST', '/api/ota/tasks', token=token, body={'sn': 'device-001', 'ver': V_OOO})
    task_ooo = r['data']['taskId']
    done = wait_task(task_ooo, ('success',), timeout=40)
    step('L6.11 [out_of_order] expected 回退续发后 success', done['status'] == 'success' and done['confirmedChunk'] == 6, (done['status'], done['errorMsg']))
    st, r = http('GET', '/api/devices/device-001', token=token)
    step('L6.12 设备 firmwareVer=' + V_OOO, r['data']['firmwareVer'] == V_OOO, r['data']['firmwareVer'])

    # 6.13 校验失败回滚
    fw_bad = os.urandom(4 * 1024)
    st, r = upload_version(V_BAD, fw_bad)
    sim.fault = 'bad_checksum'
    st, r = http('POST', '/api/ota/tasks', token=token, body={'sn': 'device-001', 'ver': V_BAD})
    task_bad = r['data']['taskId']
    done = wait_task(task_bad, ('rollback', 'success'), timeout=40)
    step('L6.13 [bad_checksum] 校验失败 → rollback + CHECKSUM_MISMATCH', done['status'] == 'rollback' and done['errorMsg'] == 'CHECKSUM_MISMATCH', (done['status'], done['errorMsg']))
    st, r = http('GET', '/api/devices/device-001', token=token)
    step('L6.14 回滚后旧固件保留 ' + V_OOO, r['data']['firmwareVer'] == V_OOO, r['data']['firmwareVer'])
    st, r = http('GET', '/api/ota/tasks?sn=device-001&page=1&size=5', token=token)
    step('L6.15 任务列表可查', st == 200 and r['data']['total'] >= 3, r['data']['total'])

    # 6.16 灰度：grayList=device-003 的版本不给 device-001 推
    fw_gray = os.urandom(2 * 1024)
    st, r = upload_version(V_GRAY, fw_gray, gray='device-003')
    step('L6.16 灰度版本上传（仅 device-003）', r.get('code') == 0 and r['data']['grayList'] == ['device-003'], r['data'].get('grayList'))
    st, r = http('GET', '/api/ota/versions/latest?sn=device-001&currentVer=' + V_OOO, token=token)
    step('L6.17 device-001 不在灰度名单 → 不推 ' + V_GRAY, r['data'].get('ver') != V_GRAY, r['data'].get('ver'))
    st, r = http('GET', '/api/ota/versions/latest?sn=device-003&currentVer=' + V_OOO, token=token)
    step('L6.18 device-003 在灰度名单 → 推 ' + V_GRAY, r['data'].get('ver') == V_GRAY and r['data'].get('update') is True, r['data'].get('ver'))

    # 6.19 5.5 返工 I-03/I-06（D-19）：broker 重启 → 后端自动重连并重新 subscribe → 设备上行 state 仍能入库
    if os.environ.get('E2E_SKIP_BROKER_RESTART') == '1':
        step('L6.19 broker 重启后 MQTT 自动重连并重订阅', True, 'skipped by E2E_SKIP_BROKER_RESTART=1')
    else:
        try:
            s0, snap0 = http('GET', '/api/devices/device-001/snapshot', token=token)
            seq0 = snap0['data'].get('seq', 0) if snap0.get('code') == 0 else 0
            cp = subprocess.run(['docker', 'restart', 'iot-bridge-mosquitto'], capture_output=True, text=True, timeout=90)
            wait_until(lambda: sim.connected.is_set(), 30, interval=0.5, desc='sim reconnected after broker restart')
            probe_seq = {'round': 0}
            def uplink_after_restart():
                probe_seq['round'] += 1
                sim.publish_state({'e2e': 'after-broker-restart', 'round': probe_seq['round']})
                s, rr = http('GET', '/api/devices/device-001/snapshot', token=token)
                if rr.get('code') == 0 and rr['data'].get('seq', 0) > seq0:
                    return rr['data']
                return None
            snap1 = wait_until(uplink_after_restart, 40, interval=1.5, desc='uplink state ingested after broker restart')
            step('L6.19 broker 重启后 MQTT 自动重连并重订阅（上行 state 继续入库）',
                 cp.returncode == 0 and snap1['seq'] > seq0, 'docker_rc=%s seq %s→%s round=%s' % (cp.returncode, seq0, snap1['seq'], probe_seq['round']))
        except Exception as e:  # noqa: BLE001
            step('L6.19 broker 重启后 MQTT 自动重连并重订阅（上行 state 继续入库）', False, repr(e))

    # ---------------- L7 离线与超时（ACK 丢失 → 重发 3 次 → timeout → RabbitMQ 延迟队列 → failed）
    sim.fault = 'none'
    # 5.5 返工 I-06：停设备前先刷一次心跳把在线键 TTL 顶满 30s，随后立刻下发指令必进 pending（不允许再用 2001 蒙混）
    sim.publish_up('heartbeat', {'signal': 88, 'battery': 96})
    time.sleep(0.4)
    sim.stop()
    time.sleep(0.3)
    st, r = http('POST', '/api/devices/device-001/commands', token=token, body={'type': 'param', 'payload': {'brightness': 77}})
    step('L7.0 设备刚停但仍在线（心跳顶满 TTL）→ 指令进入 pending 而非 2001', st == 200 and r.get('code') == 0 and 'messageId' in r.get('data', {}), (st, r.get('code')))
    tmid = r['data']['messageId']
    def is_timeout():
        s, rr = http('GET', '/api/commands/' + tmid, token=token)
        if rr.get('code') == 0 and rr['data']['status'] in ('timeout', 'failed'):
            return rr['data']
        return None
    c = wait_until(is_timeout, 30, interval=0.5, desc='cmd timeout')
    step('L7.1 ACK 丢失：5s×4 → timeout（retry=3）', c['status'] in ('timeout', 'failed') and c['retry'] == 3, (c['status'], c['retry']))
    def is_failed():
        s, rr = http('GET', '/api/commands/' + tmid, token=token)
        if rr.get('code') == 0 and rr['data']['status'] == 'failed':
            return rr['data']
        return None
    c = wait_until(is_failed, 45, interval=1.0, desc='cmd dlq failed')
    step('L7.2 RabbitMQ 延迟队列 30s 后转 failed', c['status'] == 'failed', c['status'])

    # 5.5 返工 I-05/I-06：汇总后台配网超时探针（device-002 30s 未上线 → PROVISION_TIMEOUT 2003 + 复用会话）
    probe_thread.join(timeout=70)
    step('L8.1 配网 30s 未上线 → 服务端 PROVISION_TIMEOUT(WARN,2003)；窗内重复提交复用会话不重发',
         bool(probe_timeout.get('ok')), probe_timeout.get('detail'))

    rep['versions'] = {'success': V_OK, 'reordered': V_OOO, 'checksum_bad': V_BAD, 'gray': V_GRAY}
    rep['tasks'] = {'success': task_ok, 'reordered': task_ooo, 'rollback': task_bad}
    rep['total'] = len(RESULTS)
    rep['passed'] = len([x for x in RESULTS if x['ok']])
    rep['failed'] = len([x for x in RESULTS if not x['ok']])
    rep['elapsed'] = round(time.time() - T0, 1)
    rep['steps'] = RESULTS
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'e2e_result.json')
    with open(out, 'w', encoding='utf-8') as fp:
        json.dump(rep, fp, ensure_ascii=False, indent=2)
    print('E2E_RESULT passed=%d failed=%d total=%d elapsed=%ss -> %s' % (rep['passed'], rep['failed'], rep['total'], rep['elapsed'], out))
    return 0 if rep['failed'] == 0 else 1


if __name__ == '__main__':
    try:
        rc = main()
    except Exception as e:
        rep = {'total': len(RESULTS) + 1, 'passed': len([x for x in RESULTS if x['ok']]), 'failed': len([x for x in RESULTS if not x['ok']]) + 1,
               'error': repr(e), 'elapsed': round(time.time() - T0, 1), 'steps': RESULTS}
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'e2e_result.json'), 'w', encoding='utf-8') as fp:
            json.dump(rep, fp, ensure_ascii=False, indent=2)
        print('E2E_ABORTED', repr(e))
        rc = 1
    sys.exit(rc)