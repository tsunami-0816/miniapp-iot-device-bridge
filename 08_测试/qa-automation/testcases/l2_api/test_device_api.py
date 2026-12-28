# -*- coding: utf-8 -*-
"""L2 接口集成：设备（列表/详情/快照/日志/凭证/配网）正向、反向、边界、越权。"""
import re
import uuid

import pytest

from api.device_api import DeviceApi
from common.assert_util import assert_fail, assert_ok, assert_page

pytestmark = pytest.mark.l2


@pytest.mark.p0
def test_device_list_admin_sees_seed_devices(admin_client, cfg):
    """正向：管理员 dev001 的设备列表含 seed 设备 device-001/002/003，字段齐全。"""
    data = DeviceApi(admin_client).list(page=1, size=100)
    assert_page(data, page=1)
    sns = {i["sn"] for i in data["items"]}
    assert {cfg["device"]["sn"], "device-002", "device-003"} <= sns
    first = data["items"][0]
    for k in ("sn", "model", "firmwareVer", "online", "signal", "battery"):
        assert k in first, "设备列表项缺字段 %s" % k
    assert isinstance(first["online"], bool)
    assert re.match(r"^\d+\.\d+\.\d+$", first["firmwareVer"])


def test_device_list_fresh_user_has_no_devices(fresh_user_client):
    """隔离：全新用户（无归属设备）列表 total=0、items 为空 —— 证明列表按 openid 隔离。"""
    data = DeviceApi(fresh_user_client).list(page=1, size=10)
    assert data["total"] == 0 and data["items"] == []


def test_device_list_pagination_no_overlap(admin_client):
    """分页：size=1 时第 1 页与第 2 页返回不同设备；超出 total 的页码返回空列表且 total 不变。"""
    api = DeviceApi(admin_client)
    p1 = api.list(page=1, size=1)
    p2 = api.list(page=2, size=1)
    assert len(p1["items"]) == 1 and len(p2["items"]) == 1
    assert p1["total"] == p2["total"] and p1["total"] >= 3
    assert p1["items"][0]["sn"] != p2["items"][0]["sn"]
    far = api.list(page=p1["total"] + 5, size=10)
    assert far["items"] == [] and far["total"] == p1["total"]


@pytest.mark.parametrize("query", ["page=0&size=10", "page=-1&size=10", "page=1&size=0", "page=1&size=101"])
def test_device_list_invalid_paging_rejected(admin_client, query):
    """边界：page<1 或 size 不在 1..100 → HTTP 400 / 1001。"""
    status, body, _ = admin_client.get("/api/devices?" + query)
    assert_fail(status, body, 1001, 400)


def test_device_list_size_upper_bound_100_ok(admin_client):
    """边界：size=100 合法上限可正常返回。"""
    data = DeviceApi(admin_client).list(page=1, size=100)
    assert len(data["items"]) <= 100 and data["total"] >= 3


def test_device_list_online_filter_recomputes_total(admin_client):
    """过滤：online=true/false 的 total 按过滤后重算，且 items 的 online 字段与过滤条件一致。"""
    api = DeviceApi(admin_client)
    all_data = api.list(page=1, size=100)
    online_items = [x for x in all_data["items"] if x["online"] is True]
    on = api.list(online=True, page=1, size=100)
    off = api.list(online=False, page=1, size=100)
    assert on["total"] == len(online_items)
    assert all(x["online"] is True for x in on["items"])
    assert off["total"] == all_data["total"] - len(online_items)
    assert all(x["online"] is False for x in off["items"])
    assert len(on["items"]) + len(off["items"]) == all_data["total"]


@pytest.mark.p0
def test_device_detail_returns_business_fields(admin_client, cfg):
    """正向：设备详情字段（sn/model/firmwareVer/online/currentAssetId/stateSeq）与契约一致。"""
    data = DeviceApi(admin_client).detail(cfg["device"]["sn"])
    assert data["sn"] == cfg["device"]["sn"]
    assert data["model"] == "smart-screen-v1"
    assert re.match(r"^\d+\.\d+\.\d+$", data["firmwareVer"])
    assert isinstance(data["online"], bool)
    assert isinstance(data["currentAssetId"], (int, type(None)))
    assert isinstance(data["stateSeq"], int) and data["stateSeq"] >= 0


def test_device_detail_forbidden_for_other_user(user_client, cfg):
    """越权：dev002 访问 dev001 的 device-001 → HTTP 403 / 1003。"""
    status, body, _ = user_client.get("/api/devices/%s" % cfg["device"]["sn"])
    assert_fail(status, body, 1003, 403)


def test_device_detail_not_found(admin_client):
    """反向：不存在的设备 sn → HTTP 404 / 1004。"""
    status, body, _ = admin_client.get("/api/devices/no-such-device")
    assert_fail(status, body, 1004, 404)


def test_device_detail_requires_auth(anon_client, cfg):
    """未授权：无 token 查设备详情 → HTTP 401 / 1002。"""
    status, body, _ = anon_client.get("/api/devices/%s" % cfg["device"]["sn"])
    assert_fail(status, body, 1002, 401)


@pytest.mark.p0
def test_device_snapshot_has_seq_and_server_seq(admin_client, cfg):
    """正向：快照返回 seq/serverSeq 整型字段（WS 断线补漏依据）。"""
    data = DeviceApi(admin_client).snapshot(cfg["device"]["sn"])
    assert isinstance(data["seq"], int) and data["seq"] >= 0
    assert isinstance(data["serverSeq"], int) and data["serverSeq"] >= data["seq"]
    assert "state" in data and "stateTime" in data


def test_device_snapshot_forbidden_for_other_user(user_client, cfg):
    """越权：dev002 拉 device-001 快照 → HTTP 403 / 1003。"""
    status, body, _ = user_client.get("/api/devices/%s/snapshot" % cfg["device"]["sn"])
    assert_fail(status, body, 1003, 403)


def test_device_logs_pagination_and_level_filter(admin_client, cfg):
    """正向：设备日志分页结构正确；带 level=WARN 过滤时返回项级别全是 WARN（若为空则仅校验结构）。"""
    api = DeviceApi(admin_client)
    data = api.logs(cfg["device"]["sn"], page=1, size=5)
    assert_page(data, page=1)
    assert len(data["items"]) <= 5
    warn = api.logs(cfg["device"]["sn"], level="WARN", page=1, size=20)
    assert_page(warn, page=1)
    assert all(item.get("level") == "WARN" for item in warn["items"])


def test_device_logs_forbidden_for_other_user(user_client, cfg):
    """越权：dev002 查 device-001 日志 → HTTP 403 / 1003。"""
    status, body, _ = user_client.get("/api/devices/%s/logs" % cfg["device"]["sn"])
    assert_fail(status, body, 1003, 403)


def test_issue_credential_returns_one_time_secret(admin_client):
    """正向：为归属设备签发凭证返回 48 位一次性明文 secret（DB 只存 hash，见 L3 用例）。"""
    data = DeviceApi(admin_client).issue_credential("device-003")
    assert data["deviceId"] == "device-003"
    assert isinstance(data["secret"], str) and len(data["secret"]) == 48
    assert "secretHash" not in data or data.get("secretHash") != data["secret"]


def test_issue_credential_forbidden_for_non_owner(fresh_user_client):
    """越权：全新用户为 device-001 签发凭证 → HTTP 403 / 1003。"""
    status, body, _ = fresh_user_client.post("/api/devices/device-001/credential/issue")
    assert_fail(status, body, 1003, 403)


def test_provision_bad_signature_rejected_2002(admin_client, cfg):
    """反向：配网签名头错误 → HTTP 200 / 业务码 2002（DEVICE_CRED_INVALID）。"""
    status, body, _ = admin_client.post(
        "/api/devices/provision",
        json_body={"sn": cfg["device"]["sn"]},
        headers={"X-Device-Id": cfg["device"]["sn"], "X-Timestamp": "1700000000000",
                 "X-Nonce": "bad-nonce", "X-Sign": "deadbeef"})
    assert status == 200
    assert body.get("code") == 2002, body


def test_provision_signed_pending_and_nonce_replay_rejected(admin_client):
    """正向+边界：签名配网首次通过返回 PENDING；同 nonce 重放被拒（2002 防重放）。"""
    api = DeviceApi(admin_client)
    secret = api.issue_credential("device-003")["secret"]
    nonce = "qa-nonce-" + uuid.uuid4().hex[:12]
    status, first = api.provision_signed("device-003", secret, nonce)
    assert status == 200 and first.get("code") == 0, first
    assert first["data"].get("state") == "PENDING"
    status2, replay = api.provision_signed("device-003", secret, nonce)
    assert status2 == 200 and replay.get("code") == 2002, replay
    assert "nonce" in (replay.get("message") or "")