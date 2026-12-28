# -*- coding: utf-8 -*-
"""L2 接口集成：登录 / 健康检查（正向、反向、边界、未授权）。"""
import pytest

from common.assert_util import assert_fail
from common.request_util import ApiClient
from api.auth_api import AuthApi

pytestmark = pytest.mark.l2


@pytest.mark.p0
def test_login_success_returns_token_and_seed_openid(cfg):
    """正向：dev001 登录返回 48 位 token 与确定性 openid（管理员白名单账号）。"""
    data = AuthApi(ApiClient(cfg["base_url"])).login(cfg["auth"]["admin_code"])
    assert data["openid"] == cfg["auth"]["admin_openid"]
    assert isinstance(data["token"], str) and len(data["token"]) == 48
    assert data["expiresIn"] == 7 * 24 * 3600


def test_login_same_code_deterministic_different_code_new_openid(base_url):
    """边界：同 code 两次登录 openid 相同；不同 code 得到不同 openid（mock code2session 确定性映射）。"""
    a1 = AuthApi(ApiClient(base_url)).login("qa-deterministic-1")
    a2 = AuthApi(ApiClient(base_url)).login("qa-deterministic-1")
    b1 = AuthApi(ApiClient(base_url)).login("qa-deterministic-2")
    assert a1["openid"] == a2["openid"]
    assert a1["openid"].startswith("mock_openid_") and len(a1["openid"]) == len("mock_openid_") + 8
    assert a1["openid"] != b1["openid"]
    assert a1["token"] != a2["token"]


def test_login_empty_code_rejected(base_url):
    """反向：空 code → HTTP 400 / code 1001。"""
    status, body, _ = ApiClient(base_url).post("/api/auth/login", json_body={"code": ""})
    assert_fail(status, body, 1001, 400)


def test_login_missing_code_field_rejected(base_url):
    """反向：缺 code 字段 → HTTP 400 / 1001。"""
    status, body, _ = ApiClient(base_url).post("/api/auth/login", json_body={})
    assert_fail(status, body, 1001, 400)


def test_login_code_too_long_rejected(base_url):
    """边界：code 长度 129（>128）→ HTTP 400 / 1001。"""
    status, body, _ = ApiClient(base_url).post("/api/auth/login", json_body={"code": "x" * 129})
    assert_fail(status, body, 1001, 400)


@pytest.mark.p0
def test_unauthorized_without_token(anon_client):
    """未授权：无 Bearer token 访问设备列表 → HTTP 401 / 1002。"""
    status, body, _ = anon_client.get("/api/devices")
    assert_fail(status, body, 1002, 401)


def test_unauthorized_with_bogus_token(base_url):
    """未授权：伪造 token → HTTP 401 / 1002。"""
    status, body, _ = ApiClient(base_url, token="not-a-real-token").get("/api/devices")
    assert_fail(status, body, 1002, 401)


@pytest.mark.p0
def test_health_check_all_components_up(anon_client):
    """正向：GET /api/health 白名单可达，db/redis/mqtt/rabbitmq 全部 UP。"""
    status, body, _ = anon_client.get("/api/health")
    assert status == 200 and body["code"] == 0
    data = body["data"]
    assert data["status"] == "UP" and data["service"] == "miniapp-iot-device-bridge"
    for comp in ("db", "redis", "mqtt", "rabbitmq"):
        assert data["components"][comp] == "UP", "%s=%s" % (comp, data["components"].get(comp))
    assert isinstance(data["wsSessions"], int)


def test_health_check_no_auth_required_and_trace_envelope(anon_client):
    """统一信封：即便成功响应也带 traceId/timestamp/message。"""
    status, body, _ = anon_client.get("/api/health")
    assert status == 200
    assert set(body.keys()) >= {"code", "message", "data", "traceId", "timestamp"}
    assert body["message"] == "OK" and isinstance(body["timestamp"], int)