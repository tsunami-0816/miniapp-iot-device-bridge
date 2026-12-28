# -*- coding: utf-8 -*-
"""L2 接口集成：OTA 版本上传/列表/最新版本/任务（权限·版本号·分片边界·灰度）。"""
import re
import time

import pytest

from api.ota_api import OtaApi
from common.assert_util import assert_fail, assert_page, assert_ok
from common.data_util import firmware_bytes

pytestmark = pytest.mark.l2


def _ver(prefix=8):
    """生成不在种子里的唯一版本号（8.<时间派生>.<随机>）。"""
    t = int(time.time() * 1000) % 100000
    return "%d.%d.%d" % (prefix, t % 50 + 10, t % 700 + 100)


@pytest.mark.p0
def test_upload_version_admin_success(admin_client):
    """正向：管理员上传 2048B 固件（默认 1024B 分片）→ 2 片、sha256 64 位、包大小 2048。"""
    api = OtaApi(admin_client)
    ver = _ver()
    data = api.upload_version_ok(ver, firmware_bytes(2048, seed=2048))
    assert data["ver"] == ver
    assert data["chunkSize"] == 1024 and data["chunkTotal"] == 2
    assert re.match(r"^[0-9a-f]{64}$", data["sha256"])
    assert data["packageSize"] == 2048
    assert data["status"] == "active"


def test_upload_version_custom_chunk_size(admin_client):
    """边界：chunkSize=512（合法范围 256..4096）→ 2048B 固件切成 4 片。"""
    api = OtaApi(admin_client)
    data = api.upload_version_ok(_ver(), firmware_bytes(2048, seed=512), chunk_size=512)
    assert data["chunkSize"] == 512 and data["chunkTotal"] == 4


@pytest.mark.parametrize("ver", ["bad", "1.2", "v1.2.3", "1.2.3.4", ""])
def test_upload_version_invalid_format_rejected(admin_client, ver):
    """反向/边界：版本号非 x.y.z → HTTP 400 / 1001。"""
    status, body = OtaApi(admin_client).upload_version(ver, firmware_bytes(1024, seed=1))
    assert_fail(status, body, 1001, 400)


@pytest.mark.parametrize("chunk", [100, 5000])
def test_upload_version_chunk_size_out_of_range_rejected(admin_client, chunk):
    """边界：chunkSize 不在 256..4096 → HTTP 400 / 1001。"""
    status, body = OtaApi(admin_client).upload_version(_ver(), firmware_bytes(1024, seed=2), chunk_size=chunk)
    assert_fail(status, body, 1001, 400)


@pytest.mark.p0
def test_upload_version_duplicate_conflict(admin_client):
    """反向：重复版本号 → HTTP 409 / 1005（CONFLICT）。"""
    api = OtaApi(admin_client)
    ver = _ver()
    api.upload_version_ok(ver, firmware_bytes(1024, seed=3))
    status, body = api.upload_version(ver, firmware_bytes(1024, seed=4))
    assert_fail(status, body, 1005, 409)


@pytest.mark.p0
def test_upload_version_non_admin_forbidden(user_client):
    """越权：非管理员 dev002 上传固件 → HTTP 403 / 1003，message 含「管理员」。"""
    status, body = OtaApi(user_client).upload_version("9.9.9", firmware_bytes(1024, seed=5))
    assert_fail(status, body, 1003, 403)
    assert "管理员" in (body.get("message") or "")


def test_upload_version_anonymous_unauthorized(anon_client):
    """未授权：无 token 上传固件 → HTTP 401 / 1002。"""
    status, body, _ = anon_client.post("/api/ota/versions",
                                       data={"ver": "9.9.9"}, files={"file": ("fw.bin", b"abc", "application/octet-stream")})
    assert_fail(status, body, 1002, 401)


def test_list_versions_contains_uploaded_and_pagination(admin_client):
    """正向：新上传版本出现在版本列表第 1 页；分页结构正确且按 id 倒序（最新在前）。"""
    api = OtaApi(admin_client)
    ver = _ver()
    api.upload_version_ok(ver, firmware_bytes(1024, seed=6))
    data = api.list_versions(page=1, size=100)
    assert_page(data, page=1)
    assert any(i["ver"] == ver for i in data["items"])
    assert data["total"] >= 4
    ids = [i["id"] for i in data["items"]]
    assert ids == sorted(ids, reverse=True)


def test_list_versions_invalid_page_rejected(admin_client):
    """边界：page=0 → HTTP 400 / 1001。"""
    status, body, _ = admin_client.get("/api/ota/versions?page=0&size=10")
    assert_fail(status, body, 1001, 400)


@pytest.mark.p0
def test_latest_version_update_available_for_older_device(admin_client):
    """正向：当前版本 0.0.1 时存在可升级版本（update=true 且返回 ver/sha256/chunkSize/chunkTotal）。"""
    data = OtaApi(admin_client).latest("device-001", "0.0.1")
    assert data["update"] is True
    assert re.match(r"^\d+\.\d+\.\d+$", data["ver"])
    assert len(data["sha256"]) == 64
    assert 256 <= data["chunkSize"] <= 4096
    assert data["chunkTotal"] >= 1 and data["packageSize"] >= 1024


def test_latest_version_no_update_when_current_high(admin_client):
    """边界：当前版本 999.0.0 高于所有版本 → update=false。"""
    data = OtaApi(admin_client).latest("device-001", "999.0.0")
    assert data["update"] is False
    assert "reason" in data


def test_latest_version_missing_sn_rejected(admin_client):
    """反向：缺 sn → HTTP 400 / 1001。"""
    status, body, _ = admin_client.get("/api/ota/versions/latest")
    assert_fail(status, body, 1001, 400)


def test_latest_version_gray_list_isolation(admin_client):
    """灰度：只灰度 device-003 的最高版本，device-001 查 latest 不会拿到它，device-003 拿到。"""
    api = OtaApi(admin_client)
    gray_ver = "99.99.%d" % (int(time.time() * 1000) % 800 + 100)
    api.upload_version_ok(gray_ver, firmware_bytes(1024, seed=7), gray_list="device-003")
    d1 = api.latest("device-001", "0.0.1")
    d3 = api.latest("device-003", "0.0.1")
    assert d1["ver"] != gray_ver, "device-001 不在灰度名单，不应拿到灰度版本"
    assert d3["ver"] == gray_ver and d3["update"] is True
    assert d3["grayCount"] == 1


@pytest.mark.p0
def test_create_task_offline_device_returns_2001(admin_client):
    """业务失败：设备离线时创建 OTA 任务 → HTTP 200 / 业务码 2001（DEVICE_OFFLINE）。"""
    status, body = OtaApi(admin_client).create_task("device-001", "1.59.749")
    assert status == 200 and body.get("code") == 2001, body
    assert "离线" in (body.get("message") or "")


def test_create_task_missing_sn_rejected(admin_client):
    """反向：缺 sn → HTTP 400 / 1001。"""
    status, body, _ = admin_client.post("/api/ota/tasks", json_body={"ver": "1.59.749"})
    assert_fail(status, body, 1001, 400)


def test_list_tasks_requires_device_param(admin_client):
    """反向：listTasks 既无 sn 也无 deviceId → HTTP 400 / 1001。"""
    status, body, _ = admin_client.get("/api/ota/tasks")
    assert_fail(status, body, 1001, 400)


def test_list_tasks_by_sn_pagination_structure(admin_client):
    """正向：按 sn 查任务列表分页结构合法。"""
    data = OtaApi(admin_client).list_tasks(sn="device-001", page=1, size=5)
    assert_page(data, page=1)
    assert len(data["items"]) <= 5


def test_list_tasks_forbidden_for_other_user(user_client):
    """越权：dev002 查 device-001 的任务列表 → HTTP 403 / 1003。"""
    status, body, _ = user_client.get("/api/ota/tasks?sn=device-001")
    assert_fail(status, body, 1003, 403)


def test_get_task_unknown_returns_404(admin_client):
    """反向：不存在的 taskId → HTTP 404 / 1004。"""
    status, body, _ = admin_client.get("/api/ota/tasks/no-such-task")
    assert_fail(status, body, 1004, 404)


def test_report_unknown_task_returns_404(admin_client):
    """反向：对不存在的任务上报结果 → HTTP 404 / 1004。"""
    status, body, _ = admin_client.post("/api/ota/tasks/no-such-task/report", json_body={"status": "success"})
    assert_fail(status, body, 1004, 404)


def test_report_requires_auth(anon_client):
    """未授权：无 token 上报 OTA 结果 → HTTP 401 / 1002。"""
    status, body, _ = anon_client.post("/api/ota/tasks/any-task/report", json_body={"status": "success"})
    assert_fail(status, body, 1002, 401)


def test_upload_version_response_is_unified_envelope(admin_client):
    """统一信封：上传成功的响应体包含 code/message/data/traceId/timestamp 五字段。"""
    ver = _ver()
    status, body, _ = admin_client.post("/api/ota/versions",
                                        data={"ver": ver, "releaseNote": "信封校验"},
                                        files={"file": ("fw.bin", firmware_bytes(1024, seed=8), "application/octet-stream")})
    data = assert_ok(status, body)
    assert data["ver"] == ver and data["releaseNote"] == "信封校验"