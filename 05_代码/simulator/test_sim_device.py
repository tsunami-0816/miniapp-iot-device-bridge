# -*- coding: utf-8 -*-
"""T25 单元测试：模拟设备（sim_device.py）纯逻辑，不连 MQTT / 不起服务。

运行：py -3.11 -m pytest 05_代码/simulator/test_sim_device.py -q
"""
import base64
import hashlib
import io
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import sim_device  # noqa: E402


def new_dev(fault=None, token=None):
    """构造一个不联网的模拟设备，并把 publish_up 换成内存记录器。"""
    dev = sim_device.SimDevice('device-001', 'secret-abc', fault=fault, token=token)
    sent = []
    dev.publish_up = lambda event, payload: sent.append((event, payload))
    reports = []
    dev._report = lambda task_id, status, err: reports.append((task_id, status, err))
    return dev, sent, reports


# ---------------------------------------------------------------- 摘要 / 签名材料

def test_sha256_hex_accepts_str_and_bytes():
    assert sim_device.sha256_hex('abc') == hashlib.sha256(b'abc').hexdigest()
    assert sim_device.sha256_hex(b'abc') == sim_device.sha256_hex('abc')


def test_key_is_sha256_hex_of_secret():
    dev, _, _ = new_dev()
    assert dev.key == hashlib.sha256(b'secret-abc').hexdigest()
    assert len(dev.key) == 64


# ---------------------------------------------------------------- provision / state

def test_on_provision_publishes_online_with_nonce():
    dev, sent, _ = new_dev()
    dev.on_provision({'nonce': 'n-123'})
    assert sent[-1][0] == 'online'
    assert sent[-1][1]['nonce'] == 'n-123'
    assert sent[-1][1]['sn'] == 'device-001'


def test_publish_state_merges_sn_firmware_and_extra():
    dev, sent, _ = new_dev()
    dev.device_firmware = '2.1.0'
    dev.publish_state({'applied': 'param'})
    ev, payload = sent[-1]
    assert ev == 'state'
    assert payload['sn'] == 'device-001'
    assert payload['firmwareVer'] == '2.1.0'
    assert payload['applied'] == 'param'
    assert payload['brightness'] == 80


# ---------------------------------------------------------------- 指令

def test_on_cmd_param_updates_state_and_acks():
    dev, sent, _ = new_dev()
    dev.on_cmd({'messageId': 'm1', 'type': 'param',
                'payload': {'brightness': 30, 'refreshInterval': 120, 'carousel': False, 'unknown': 1}})
    assert dev.state['brightness'] == 30
    assert dev.state['refreshInterval'] == 120
    assert dev.state['carousel'] is False
    assert 'unknown' not in dev.state
    assert sent[-2][0] == 'state'
    assert sent[-1][0] == 'cmd_ack'
    assert sent[-1][1] == {'messageId': 'm1', 'ok': True, 'result': {'applied': {'brightness': 30, 'refreshInterval': 120, 'carousel': False, 'unknown': 1}}}


def test_on_cmd_param_partial_payload_only_changes_given_keys():
    dev, _, _ = new_dev()
    dev.on_cmd({'messageId': 'm2', 'type': 'param', 'payload': {'brightness': 55}})
    assert dev.state['brightness'] == 55
    assert dev.state['refreshInterval'] == 60
    assert dev.state['carousel'] is True


def test_on_cmd_asset_download_ok(monkeypatch):
    dev, sent, _ = new_dev()

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(sim_device.urllib.request, 'urlopen', lambda *a, **k: Resp(b'x' * 1024))
    dev.on_cmd({'messageId': 'm3', 'type': 'asset', 'payload': {'assetId': 7, 'imageUrl': '/files/assets/a.jpg', 'anim': {'type': 'fade', 'durationMs': 300}}})
    assert dev.state['assetId'] == 7
    assert dev.state['imageUrl'] == '/files/assets/a.jpg'
    ack = sent[-1][1]
    assert sent[-1][0] == 'cmd_ack'
    assert ack['messageId'] == 'm3' and ack['ok'] is True
    assert ack['result']['asset'] == {'bytes': 1024}


def test_on_cmd_asset_download_failure_acks_not_ok(monkeypatch):
    dev, sent, _ = new_dev()

    def boom(*a, **k):
        raise OSError('connection refused')

    monkeypatch.setattr(sim_device.urllib.request, 'urlopen', boom)
    dev.on_cmd({'messageId': 'm4', 'type': 'asset', 'payload': {'assetId': 8, 'imageUrl': '/files/assets/b.jpg'}})
    ack = sent[-1][1]
    assert ack['ok'] is False
    assert 'connection refused' in ack['result']['asset']['error']


def test_on_cmd_unknown_type_acks_ok():
    dev, sent, _ = new_dev()
    dev.on_cmd({'messageId': 'm5', 'type': 'reboot'})
    assert sent[-1][1]['ok'] is True
    assert sent[-1][1]['result'] == {'type': 'reboot'}


# ---------------------------------------------------------------- OTA 分片

def chunk(i, raw, total=2, chunk_size=1024, last=False):
    return {'taskId': 't1', 'index': i, 'total': total, 'chunkSize': chunk_size,
            'data': base64.b64encode(raw).decode(), 'isLast': last}


def test_on_ota_chunk_stores_part_and_acks():
    dev, sent, _ = new_dev()
    dev.on_ota_chunk(chunk(0, b'AAAA', last=False))
    assert dev.ota_buffers['t1']['parts'][0] == b'AAAA'
    ev, p = sent[-1]
    assert ev == 'ota_ack' and p == {'taskId': 't1', 'index': 0, 'ok': True, 'isLast': False}


def test_drop_once_drops_first_chunk_then_accepts_retry():
    dev, sent, _ = new_dev(fault='drop_once')
    dev.on_ota_chunk(chunk(0, b'AAAA'))
    assert sent == []
    assert 0 not in dev.ota_buffers['t1']['parts']
    dev.on_ota_chunk(chunk(0, b'AAAA'))
    assert dev.ota_buffers['t1']['parts'][0] == b'AAAA'
    assert sent[-1][1]['ok'] is True
    # 第二片不再丢
    dev.on_ota_chunk(chunk(1, b'BBBB', last=True))
    assert sent[-1][1] == {'taskId': 't1', 'index': 1, 'ok': True, 'isLast': True}


def test_out_of_order_requests_expected_rollback_then_recovers():
    dev, sent, _ = new_dev(fault='out_of_order')
    for i in range(3):
        dev.on_ota_chunk(chunk(i, b'x' * 1024, total=5))
    assert sent[-1][1]['ok'] is True
    dev.on_ota_chunk(chunk(3, b'y' * 1024, total=5))
    assert sent[-1][1] == {'taskId': 't1', 'index': 3, 'ok': False, 'expected': 1}
    # 第 3 片数据仍已缓存（即使要求回退）
    assert dev.ota_buffers['t1']['parts'][3] == b'y' * 1024
    # 回退续发 1..4，全部 ok；故障只触发一次
    for i in (1, 2, 3, 4):
        dev.on_ota_chunk(chunk(i, b'z' * 1024, total=5))
    assert sent[-1][1]['ok'] is True
    assert sorted(dev.ota_buffers['t1']['parts'].keys()) == [0, 1, 2, 3, 4]


# ---------------------------------------------------------------- OTA 校验 / 回滚

def test_verify_without_buffer_reports_no_buffer():
    dev, sent, reports = new_dev()
    dev.on_ota_verify({'taskId': 'nope', 'ver': '1.0.0', 'sha256': 'x'})
    assert sent[-1][1] == {'taskId': 'nope', 'ok': False, 'reason': 'NO_BUFFER'}
    assert reports == []


def test_bad_checksum_reports_rollback_and_keeps_firmware():
    dev, sent, reports = new_dev(fault='bad_checksum')
    raw = b'firmware-bytes'
    dev.on_ota_chunk(chunk(0, raw, total=1, last=True))
    dev.on_ota_verify({'taskId': 't1', 'ver': '9.9.9', 'sha256': sim_device.sha256_hex(raw)})
    assert sent[-1][1] == {'taskId': 't1', 'ok': False, 'reason': 'CHECKSUM_MISMATCH'}
    assert reports == [('t1', 'rollback', 'CHECKSUM_MISMATCH')]
    assert dev.device_firmware == '1.0.0'


def test_verify_missing_chunk_mismatch():
    dev, sent, reports = new_dev()
    dev.on_ota_chunk(chunk(0, b'a' * 10, total=2))
    dev.on_ota_verify({'taskId': 't1', 'ver': '9.9.9', 'sha256': sim_device.sha256_hex(b'a' * 10)})
    assert sent[-1][1]['reason'] == 'CHECKSUM_MISMATCH'
    assert reports == [('t1', 'rollback', 'CHECKSUM_MISMATCH')]
    assert dev.device_firmware == '1.0.0'


def test_verify_success_updates_firmware_and_publishes_online():
    dev, sent, reports = new_dev()
    raw = b'fw' * 600
    dev.on_ota_chunk(chunk(0, raw, total=1, last=True))
    dev.on_ota_verify({'taskId': 't1', 'ver': '3.2.1', 'sha256': sim_device.sha256_hex(raw)})
    assert dev.device_firmware == '3.2.1'
    assert dev.ota_buffers['t1']['done'] is True
    acks = [p for e, p in sent if e == 'ota_ack']
    assert acks[-1] == {'taskId': 't1', 'ok': True, 'reason': 'VERIFIED', 'ver': '3.2.1'}
    assert reports == [('t1', 'success', None)]
    assert sent[-1][0] == 'online' and sent[-1][1]['firmwareVer'] == '3.2.1'


def test_verify_tampered_payload_mismatch():
    dev, sent, reports = new_dev()
    dev.on_ota_chunk(chunk(0, b'good', total=1, last=True))
    dev.on_ota_verify({'taskId': 't1', 'ver': '3.2.1', 'sha256': sim_device.sha256_hex(b'other')})
    assert sent[-1][1]['reason'] == 'CHECKSUM_MISMATCH'
    assert dev.device_firmware == '1.0.0'


def test_on_ota_rollback_restores_given_version():
    dev, _, _ = new_dev()
    dev.device_firmware = '5.0.0'
    dev.on_ota_rollback({'toVer': '4.9.0'})
    assert dev.device_firmware == '4.9.0'
    dev.on_ota_rollback({})
    assert dev.device_firmware == '4.9.0'


# ---------------------------------------------------------------- 下行路由

class FakeMsg:
    def __init__(self, topic, payload):
        self.topic = topic
        self.payload = json.dumps(payload).encode('utf-8')


def test_on_message_dispatches_only_down_topics():
    dev, sent, _ = new_dev()
    dev._on_message(None, None, FakeMsg('iot/dev/device-001/up/state', {'brightness': 1}))
    assert dev.events == []
    dev._on_message(None, None, FakeMsg('iot/dev/device-001/down/provision', {'nonce': 'n1'}))
    assert dev.events[-1]['topic'] == 'provision'
    assert sent[-1][0] == 'online'


def test_on_message_records_bad_json_as_error_event():
    dev, _, _ = new_dev()

    class BadMsg:
        topic = 'iot/dev/device-001/down/cmd'
        payload = b'{not json'

    dev._on_message(None, None, BadMsg())
    assert 'error' in dev.events[-1]