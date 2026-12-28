# -*- coding: utf-8 -*-
"""pytest 全局 fixture（四层共用）。

- 自动取得各类账号 token（mock code2session：dev001=管理员 seed 归属账号；dev002=普通用户；fresh_user=每次新 code 自动"注册"出新 openid 的临时用户）
- 直连真实中间件（MySQL/Redis）的 client
- L4 用模拟设备 SimDevice fixture（强制用真实产品代码 05_代码/simulator/sim_device.py）
"""
import sys
import time
import uuid
from pathlib import Path

import pytest

QA_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = QA_ROOT.parents[1]          # projects/miniapp-iot-device-bridge
SIM_DIR = PROJECT_ROOT / "05_代码" / "simulator"
for p in (str(QA_ROOT), str(SIM_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from common.config_loader import load_config  # noqa: E402
from common.request_util import ApiClient  # noqa: E402
from common.data_util import wait_until  # noqa: E402
from api.auth_api import AuthApi  # noqa: E402
from api.device_api import DeviceApi  # noqa: E402


@pytest.fixture(scope="session")
def cfg():
    return load_config()


@pytest.fixture(scope="session")
def base_url(cfg):
    return cfg["base_url"]


def _login(base_url, code):
    return AuthApi(ApiClient(base_url)).login(code)


@pytest.fixture(scope="session")
def admin_token(cfg):
    return _login(cfg["base_url"], cfg["auth"]["admin_code"])["token"]


@pytest.fixture(scope="session")
def admin_openid(cfg):
    return _login(cfg["base_url"], cfg["auth"]["admin_code"])["openid"]


@pytest.fixture(scope="session")
def admin_client(cfg, admin_token):
    return ApiClient(cfg["base_url"], admin_token)


@pytest.fixture(scope="session")
def user_token(cfg):
    return _login(cfg["base_url"], cfg["auth"]["user_code"])["token"]


@pytest.fixture(scope="session")
def user_client(cfg, user_token):
    return ApiClient(cfg["base_url"], user_token)


@pytest.fixture(scope="session")
def anon_client(cfg):
    return ApiClient(cfg["base_url"])


@pytest.fixture()
def fresh_user_client(cfg):
    """每次用一个全新 code 登录 → mock code2session 自动"注册"出全新 openid（无设备、非管理员）。"""
    code = "qa_" + uuid.uuid4().hex[:12]
    tok = _login(cfg["base_url"], code)["token"]
    return ApiClient(cfg["base_url"], tok)


@pytest.fixture(scope="session")
def mysql_conn(cfg):
    import pymysql
    m = cfg["mysql"]
    conn = pymysql.connect(host=m["host"], port=int(m["port"]), user=m["user"], password=m["password"],
                           database=m["database"], charset="utf8mb4", autocommit=True)
    yield conn
    conn.close()


@pytest.fixture(scope="session")
def redis_client(cfg):
    import redis
    r = cfg["redis"]
    client = redis.Redis(host=r["host"], port=int(r["port"]), db=int(r["db"]), password=r["password"],
                         decode_responses=True, socket_timeout=5)
    assert client.ping() is True
    yield client
    client.close()


@pytest.fixture(scope="session")
def sim(cfg, admin_client, admin_token):
    """L4 端到端用模拟设备 device-001（真实 MQTT 连接，真实产品代码 sim_device.SimDevice）。"""
    from sim_device import SimDevice

    dev_api = DeviceApi(admin_client)
    secret = dev_api.issue_credential(cfg["device"]["sn"])["secret"]
    device = SimDevice(cfg["device"]["sn"], secret, api_base=cfg["base_url"],
                       mqtt_host=cfg["mqtt"]["host"], mqtt_port=int(cfg["mqtt"]["port"]),
                       fault="none", token=admin_token, heartbeat_sec=5.0)
    device.start()
    wait_until(lambda: device.connected.is_set(), 10, desc="sim mqtt connected")
    wait_until(lambda: dev_api.detail(cfg["device"]["sn"]).get("online") is True, 10, desc="device-001 online")
    yield device
    try:
        device.stop()
    except Exception:
        pass
    # 停后给后端一个心跳 TTL 的缓冲，避免影响后续收尾
    time.sleep(0.5)