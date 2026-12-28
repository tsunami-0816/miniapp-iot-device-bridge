# -*- coding: utf-8 -*-
"""L2 接口集成：指令（参数校验 / 越权 / 离线 / 查询）。幂等 ACK 链路在 L4 端到端中验证。"""
import uuid

import pytest

from api.command_api import CommandApi
from common.assert_util import assert_fail, assert_page

pytestmark = pytest.mark.l2


@pytest.mark.parametrize("payload", [
    {"brightness": 200},
    {"brightness": -1},
    {"refreshInterval": 3},
    {"refreshInterval": 3601},
    {"carousel": "yes"},
    {},
])
def test_send_param_invalid_values_rejected(admin_client, payload):
    """反向/边界：参数越界或为空 → HTTP 400 / 1001（brightness 0-100、refreshInterval 10-3600、carousel 布尔）。"""
    api = CommandApi(admin_client)
    status, body = api.send("device-001", {"type": "param", "payload": payload})
    assert_fail(status, body, 1001, 400)


def test_send_direct_ota_via_command_rejected(admin_client):
    """反向：指令通道直发 type=ota 被拒 400/1001（必须走 /api/ota/tasks 专用接口）。"""
    api = CommandApi(admin_client)
    status, body = api.send("device-001", {"type": "ota", "payload": {"ver": "9.9.9"}})
    assert_fail(status, body, 1001, 400)
    assert "专用" in (body.get("message") or "")


def test_send_direct_asset_via_command_rejected(admin_client):
    """反向：指令通道直发 type=asset 被拒 400/1001（必须走 /api/assets/{id}/deploy）。"""
    api = CommandApi(admin_client)
    status, body = api.send("device-001", {"type": "asset", "payload": {"assetId": 1}})
    assert_fail(status, body, 1001, 400)


def test_send_unknown_type_rejected(admin_client):
    """反向：type 不在 param/asset/ota → 400/1001。"""
    api = CommandApi(admin_client)
    status, body = api.send("device-001", {"type": "reboot", "payload": {"brightness": 50}})
    assert_fail(status, body, 1001, 400)


def test_send_message_id_too_long_rejected(admin_client):
    """边界：messageId 长度 37（>36）→ 400/1001。"""
    api = CommandApi(admin_client)
    status, body = api.send("device-001", {"type": "param", "payload": {"brightness": 50}, "messageId": "x" * 37})
    assert_fail(status, body, 1001, 400)


def test_send_offline_device_returns_2001(admin_client):
    """业务失败：给离线设备 device-002 下发参数 → HTTP 200 / 业务码 2001（DEVICE_OFFLINE）。"""
    api = CommandApi(admin_client)
    body = {"type": "param", "payload": {"brightness": 10}, "messageId": str(uuid.uuid4())}
    status, resp = api.send("device-002", body)
    assert status == 200 and resp.get("code") == 2001, resp
    assert "离线" in (resp.get("message") or "")


def test_send_forbidden_for_other_user(user_client):
    """越权：dev002 给 device-001 下发指令 → HTTP 403 / 1003。"""
    api = CommandApi(user_client)
    status, body = api.send("device-001", {"type": "param", "payload": {"brightness": 50},
                                           "messageId": str(uuid.uuid4())})
    assert_fail(status, body, 1003, 403)


def test_send_requires_auth(anon_client):
    """未授权：无 token 下发指令 → HTTP 401 / 1002。"""
    status, body, _ = anon_client.post("/api/devices/device-001/commands",
                                       json_body={"type": "param", "payload": {"brightness": 50}})
    assert_fail(status, body, 1002, 401)


def test_get_command_unknown_message_id_404(admin_client):
    """反向：按不存在的 messageId 查指令 → HTTP 404 / 1004。"""
    api = CommandApi(admin_client)
    status, body = api.get("no-such-message-" + uuid.uuid4().hex[:8])
    assert_fail(status, body, 1004, 404)


def test_list_commands_pagination_structure(admin_client):
    """正向：设备指令记录分页结构 {items,total,page,size} 合法。"""
    data = CommandApi(admin_client).list("device-001", page=1, size=5)
    assert_page(data, page=1)
    assert len(data["items"]) <= 5


def test_list_commands_forbidden_for_other_user(user_client):
    """越权：dev002 查 device-001 的指令记录 → HTTP 403 / 1003。"""
    status, body, _ = user_client.get("/api/devices/device-001/commands")
    assert_fail(status, body, 1003, 403)


def test_list_commands_invalid_page_rejected(admin_client):
    """边界：page=0 → 400/1001。"""
    status, body, _ = admin_client.get("/api/devices/device-001/commands?page=0&size=10")
    assert_fail(status, body, 1001, 400)