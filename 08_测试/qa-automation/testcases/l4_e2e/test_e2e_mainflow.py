# -*- coding: utf-8 -*-
"""L4 端到端链路：真实 MQTT 设备（SimDevice）+ 真实 WS + 真实后端与中间件。

覆盖基线 C03（WS 推送 P95≤300ms、断线重连快照不丢）、C04（同 messageId 5 次只 1 条 acked）、
C06（OTA 1024B×200 片 100% 成功）、素材下发 ACK 后才切 currentAssetId。
"""
import json
import threading
import time
import uuid

import pytest
import websocket

from api.asset_api import AssetApi
from api.command_api import CommandApi
from api.device_api import DeviceApi
from api.ota_api import OtaApi
from common.assert_util import assert_ok
from common.data_util import firmware_bytes, make_png, wait_until

pytestmark = pytest.mark.l4


def _ws_messages(token, cfg):
    """连 WS 并把收到的帧放进线程安全列表（供等待匹配用）。"""
    ws = websocket.create_connection(cfg["ws_url"] + "/ws/device?token=" + token, timeout=10)
    ws.settimeout(0.2)
    messages = []
    lock = threading.Lock()
    stop = threading.Event()

    def reader():
        while not stop.is_set():
            try:
                raw = ws.recv()
                if raw:
                    with lock:
                        messages.append((time.time(), json.loads(raw)))
            except websocket.WebSocketTimeoutException:
                continue
            except Exception:
                break

    th = threading.Thread(target=reader, daemon=True)
    th.start()
    return ws, messages, lock, stop


def _wait_msg(messages, lock, pred, timeout=8, desc=""):
    deadline = time.time() + timeout
    while time.time() < deadline:
        with lock:
            for ts, m in messages:
                if pred(m):
                    return ts, m
        time.sleep(0.01)
    raise AssertionError("WS 等待超时：%s" % desc)


@pytest.mark.p0
def test_ws_snapshot_and_state_push_latency_p95(cfg, admin_client, admin_token, sim):
    """C03：WS 首帧收到全量快照；连续 24 次设备上报 state，WS 推送 P95 延迟 ≤300ms。"""
    ws, messages, lock, stop = _ws_messages(admin_token, cfg)
    try:
        _, snap = _wait_msg(messages, lock, lambda m: m.get("type") == "state" and m.get("data", {}).get("snapshot") is True,
                            desc="WS 首帧快照")
        assert len(snap["data"].get("devices", [])) >= 1
        dev_api = DeviceApi(admin_client)
        seq0 = dev_api.snapshot(cfg["device"]["sn"])["seq"]
        latencies = []
        n = 24
        for i in range(n):
            marker = "lat-%d-%s" % (i, uuid.uuid4().hex[:6])
            t0 = time.time()
            sim.publish_state({"qaMarker": marker})
            ts, m = _wait_msg(
                messages, lock,
                lambda msg, mk=marker: msg.get("type") == "state" and msg.get("data", {}).get("sn") == cfg["device"]["sn"]
                and not msg.get("data", {}).get("snapshot") and msg.get("data", {}).get("event") == "STATE"
                and (msg.get("data", {}).get("state") or {}).get("qaMarker") == mk,
                desc="state push %s" % marker)
            latencies.append((ts - t0) * 1000.0)
        latencies.sort()
        p95 = latencies[max(0, int(round(0.95 * (n - 1))))]
        avg = sum(latencies) / n
        print("[C03] WS state push n=%d avg=%.1fms p95=%.1fms max=%.1fms" % (n, avg, p95, latencies[-1]))
        assert p95 <= 300.0, "P95=%.1fms 超过 300ms（avg=%.1f max=%.1f）" % (p95, avg, latencies[-1])
        snap_after = dev_api.snapshot(cfg["device"]["sn"])
        assert snap_after["seq"] >= seq0 + n, "快照 seq 未连续递增：%s -> %s" % (seq0, snap_after["seq"])
    finally:
        stop.set()
        try:
            ws.close()
        except Exception:
            pass


def test_ws_cmd_result_and_device_state_applied(cfg, admin_client, admin_token, sim):
    """正向：下发 param(brightness=42) → 设备 ACK → cmd 状态 acked，WS 收到 cmd_result，快照/设备状态生效。"""
    ws, messages, lock, stop = _ws_messages(admin_token, cfg)
    try:
        _wait_msg(messages, lock, lambda m: m.get("type") == "state" and m.get("data", {}).get("snapshot") is True, desc="snapshot")
        cmd = CommandApi(admin_client)
        mid = str(uuid.uuid4())
        data = cmd.send_ok(cfg["device"]["sn"], {"type": "param", "payload": {"brightness": 42, "carousel": False}, "messageId": mid})
        assert data["status"] == "pending" and data["messageId"] == mid
        done = wait_until(lambda: (lambda d: d if d["status"] == "acked" else None)(cmd.get_ok(mid)), 10, 0.2, "cmd acked")
        assert done["status"] == "acked" and done["ackAt"]
        _, frame = _wait_msg(messages, lock, lambda m: m.get("type") == "cmd_result" and m.get("data", {}).get("messageId") == mid,
                             desc="WS cmd_result")
        assert frame["data"]["status"] == "acked"
        # 设备状态与云端快照一致
        snap = DeviceApi(admin_client).snapshot(cfg["device"]["sn"])
        assert snap["state"]["brightness"] == 42 and snap["state"]["carousel"] is False
        assert sim.state["brightness"] == 42 and sim.state["carousel"] is False
    finally:
        stop.set()
        try:
            ws.close()
        except Exception:
            pass


@pytest.mark.p0
def test_command_same_message_id_5_sends_only_one_dispatch(admin_client, sim, mysql_conn):
    """C04：同一 messageId 连发 5 次 → 仅 1 条 cmd_log、仅 1 次 MQTT 下发、仅 1 条 acked。"""
    cmd = CommandApi(admin_client)
    mid = str(uuid.uuid4())
    body = {"type": "param", "payload": {"brightness": 57, "refreshInterval": 120}, "messageId": mid}
    results = []
    for _ in range(5):
        results.append(cmd.send_ok("device-001", body))
        time.sleep(0.15)
    # 首次无 idempotentHit，后 4 次命中幂等且返回同一条记录
    assert not results[0].get("idempotentHit")
    for r in results[1:]:
        assert r.get("idempotentHit") is True and r["messageId"] == mid
    # 等终态 acked
    wait_until(lambda: (lambda d: d if d["status"] == "acked" else None)(cmd.get_ok(mid)), 10, 0.2, "acked")
    with mysql_conn.cursor() as cur:
        cur.execute("SELECT COUNT(*), SUM(status='acked'), MAX(retry) FROM cmd_log WHERE message_id=%s", (mid,))
        total, acked, retry = cur.fetchone()
    dispatched = [e for e in sim.events if e.get("topic") == "cmd" and (e.get("body") or {}).get("messageId") == mid]
    assert total == 1 and int(acked) == 1, "cmd_log 行数=%s acked=%s" % (total, acked)
    assert len(dispatched) == 1, "设备收到同 messageId 的 cmd 下发次数=%d（应为 1）" % len(dispatched)


@pytest.mark.p0
def test_asset_deploy_ack_updates_current_asset_only_after_ack(admin_client, sim):
    """素材链路：下发后 hold 设备 ACK，ACK 前 currentAssetId 不变；释放 ACK 后切到新素材且指令 acked。"""
    dev = DeviceApi(admin_client)
    asset_api = AssetApi(admin_client)
    cmd = CommandApi(admin_client)
    before_asset = dev.detail("device-001")["currentAssetId"]
    created = asset_api.upload_ok(make_png(640, 360), animType="fade", durationMs=500)
    aid = created["id"]
    sim.hold_asset_ack = True
    try:
        data = asset_api.deploy_ok(aid, "device-001")
        mid = data["messageId"]
        assert data["status"] == "pending" and mid
        # 等设备收到指令（被 hold 住，还没回 ACK）
        wait_until(lambda: any((e.get("body") or {}).get("messageId") == mid for e in sim.events if e.get("topic") == "cmd")
                   and len(sim._held_assets) >= 1, 10, 0.2, "设备已收到素材指令但被 hold")
        time.sleep(0.8)
        assert dev.detail("device-001")["currentAssetId"] == before_asset, "ACK 前 currentAssetId 不应变化"
        assert cmd.get_ok(mid)["status"] == "pending"
        # 释放 ACK → 云端 currentAssetId 切换、指令 acked、设备侧 assetId 一致
        released = sim.release_held_asset()
        assert released >= 1
        sim.hold_asset_ack = False
        wait_until(lambda: (lambda d: d if d["status"] == "acked" else None)(cmd.get_ok(mid)), 10, 0.2, "素材指令 acked")
        assert dev.detail("device-001")["currentAssetId"] == aid
        assert sim.state["assetId"] == aid
    finally:
        sim.hold_asset_ack = False
        try:
            asset_api.delete(aid)
        except Exception:
            pass


@pytest.mark.p0
def test_ota_200_chunks_success_and_firmware_upgraded(admin_client, sim, mysql_conn):
    """C06：上传 1024B×200 片（204800B）版本 → 创建任务 → 设备 200/200 收齐校验成功 → 固件升级。"""
    ota = OtaApi(admin_client)
    dev = DeviceApi(admin_client)
    # 版本号取 900.<ts>.<n>：主版本 900 恒高于种子(1.x)、L2 上传的 8.x 与 99.99 灰度（灰度只给 device-003，不影响 device-001），保证可重复运行
    t = int(time.time() * 1000) % 100000
    ver = "900.%d.%d" % (t % 90 + 10, t % 700 + 100)
    fw = firmware_bytes(200 * 1024, seed=200)
    up = ota.upload_version_ok(ver, fw, chunk_size=1024)
    assert up["chunkTotal"] == 200 and up["chunkSize"] == 1024 and up["packageSize"] == 204800
    # latest 应推荐该最高版本（当前版本从设备详情读取，低于 90.x）
    cur = dev.detail("device-001")["firmwareVer"]
    latest = ota.latest("device-001", cur)
    assert latest["update"] is True and latest["ver"] == ver, (cur, latest)
    sim.fault = "none"
    sim.ota_buffers.clear()
    task = ota.create_task_ok("device-001", ver)
    task_id = task["taskId"]
    assert task["status"] == "pending"
    # 进行中防重锁：同设备再建任务 → 409/1005（任务很大，200 片需要时间；若已完成则跳过该断言）
    st2, body2 = ota.create_task("device-001", ver)
    if st2 != 200:
        assert st2 == 409 and body2.get("code") == 1005, (st2, body2)

    def poll():
        st, b = ota.get_task(task_id)
        d = assert_ok(st, b)
        return d if d["status"] in ("success", "rollback", "failed", "timeout") else None

    done = wait_until(poll, 150, 0.5, "OTA 200 片任务终态")
    assert done["status"] == "success" and done["confirmedChunk"] == 200 and done["percent"] == 100, done
    buf = sim.ota_buffers.get(task_id)
    assert buf and buf["done"] is True and len(buf["parts"]) == 200 and buf["total"] == 200
    assert sim.device_firmware == ver
    assert dev.detail("device-001")["firmwareVer"] == ver
    with mysql_conn.cursor() as cur:
        cur.execute("SELECT status, confirmed_chunk FROM ota_task WHERE task_id=%s", (task_id,))
        row = cur.fetchone()
    assert row is not None and row[0] == "success" and row[1] == 200
    # 同设备再建任务：目标版本不高于当前（ver == 当前）→ 409/1005
    st3, body3 = ota.create_task("device-001", ver)
    assert st3 == 409 and body3.get("code") == 1005, (st3, body3)


def test_disconnect_reconnect_state_not_lost(cfg, admin_client, admin_token, sim):
    """C03 断线：设备断线重连后上报 state，云端快照 seq 连续、最新状态完整（0 丢失）。放最后：本用例会停 sim。"""
    dev = DeviceApi(admin_client)
    marker1 = "before-" + uuid.uuid4().hex[:8]
    sim.publish_state({"qaMarker": marker1})
    snap1 = wait_until(lambda: (lambda s: s if (s.get("state") or {}).get("qaMarker") == marker1 else None)(
        dev.snapshot("device-001")), 8, 0.2, "断线前状态入库")
    seq1 = snap1["seq"]
    secret = DeviceApi(admin_client).issue_credential("device-001")["secret"]
    sim.stop()
    time.sleep(1.0)
    # 用同一套产品 SimDevice 代码重新上线（相当于设备重启重连）
    from sim_device import SimDevice
    sim2 = SimDevice("device-001", secret, api_base=cfg["base_url"], mqtt_host=cfg["mqtt"]["host"],
                     mqtt_port=int(cfg["mqtt"]["port"]), fault="none", token=admin_token, heartbeat_sec=5.0)
    sim2.start()
    try:
        wait_until(lambda: sim2.connected.is_set(), 10, 0.2, "重连 MQTT")
        marker2 = "after-" + uuid.uuid4().hex[:8]
        sim2.state["brightness"] = 66
        sim2.publish_state({"qaMarker": marker2})
        snap2 = wait_until(lambda: (lambda s: s if (s.get("state") or {}).get("qaMarker") == marker2 else None)(
            dev.snapshot("device-001")), 10, 0.2, "重连后状态入库")
        assert snap2["seq"] > seq1, "断线重连后 seq 应继续递增：%s -> %s" % (seq1, snap2["seq"])
        assert snap2["state"]["brightness"] == 66 and snap2["state"]["qaMarker"] == marker2
        assert dev.detail("device-001")["online"] is True
    finally:
        try:
            sim2.stop()
        except Exception:
            pass