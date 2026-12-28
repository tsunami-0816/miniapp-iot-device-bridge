# -*- coding: utf-8 -*-
"""L3 中间件集成测试：真实 MySQL / Redis / RabbitMQ / Mosquitto（本机 compose 直连）。

说明：本环境未安装 testcontainers，无法在测试内拉起一次性容器；按 prompt 允许的降级方式，
直接针对 compose 已拉起的 4 个真实中间件容器验证数据一致性、缓存 TTL、队列拓扑与 Broker 收发。
"""
import hashlib
import json
import threading
import time
import uuid

import pytest
import requests

from api.asset_api import AssetApi
from api.auth_api import AuthApi
from api.device_api import DeviceApi
from api.ota_api import OtaApi
from common.assert_util import assert_fail, assert_ok
from common.data_util import firmware_bytes, make_png
from common.request_util import ApiClient

pytestmark = pytest.mark.l3

TABLES = {"device", "device_credential", "cmd_log", "asset", "asset_anim",
          "ota_version", "ota_task", "state_event", "device_log"}


# ---------------- MySQL ----------------

def test_mysql_schema_has_nine_tables(mysql_conn):
    """库表完整性：miniapp_iot 存在 9 张业务表。"""
    with mysql_conn.cursor() as cur:
        cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema=%s", (mysql_conn.db.decode() if isinstance(mysql_conn.db, bytes) else mysql_conn.db,))
        names = {r[0] for r in cur.fetchall()}
    assert TABLES.issubset(names), "缺少表: %s" % (TABLES - names)


def test_mysql_expected_indexes_exist(mysql_conn):
    """索引：cmd_log.message_id 唯一键、ota_task.device_id 索引、state_event(device_id,seq) 唯一键、device.log 复合索引。"""
    with mysql_conn.cursor() as cur:
        cur.execute("""SELECT table_name, index_name, GROUP_CONCAT(column_name ORDER BY seq_in_index)
                       FROM information_schema.statistics WHERE table_schema=DATABASE()
                       GROUP BY table_name, index_name""")
        idx = {(t, i): cols for t, i, cols in cur.fetchall()}
    all_idx = {(t, cols) for (t, _i), cols in idx.items()}
    assert ("cmd_log", "message_id") in all_idx
    assert ("ota_task", "device_id,id") in all_idx
    assert ("state_event", "device_id,seq") in all_idx
    assert ("state_event", "device_id,id") in all_idx
    assert ("device_log", "device_id,id") in all_idx


def test_mysql_transaction_rollback_no_residue(mysql_conn):
    """事务：插入后回滚不留下残留行（state_event 计数不变）。"""
    with mysql_conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM state_event")
        before = cur.fetchone()[0]
    conn2 = mysql_conn.__class__(host=mysql_conn.host, port=mysql_conn.port, user=mysql_conn.user,
                                 password=mysql_conn.password, database="miniapp_iot", charset="utf8mb4", autocommit=False)
    try:
        with conn2.cursor() as cur:
            cur.execute("INSERT INTO state_event(device_id, event, payload, seq, ts) VALUES (1, 'QA', JSON_OBJECT('qa', 1), 999999999, NOW(3))")
        conn2.rollback()
        with conn2.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM state_event WHERE seq=999999999")
            assert cur.fetchone()[0] == 0
    finally:
        conn2.close()
    with mysql_conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM state_event")
        assert cur.fetchone()[0] == before


def test_credential_stored_as_sha256_hash_not_plaintext(cfg, admin_client, mysql_conn):
    """安全：签发凭证后库里只存 64 位 SHA-256 哈希，不落明文 secret（哈希 == SHA256(secret)）。"""
    data = DeviceApi(admin_client).issue_credential(cfg["device"]["other_sn"])
    secret = data["secret"]
    with mysql_conn.cursor() as cur:
        cur.execute("""SELECT c.secret_hash, c.status FROM device_credential c JOIN device d ON d.id=c.device_id
                       WHERE d.sn=%s ORDER BY c.id DESC LIMIT 1""", (cfg["device"]["other_sn"],))
        row = cur.fetchone()
    assert row is not None and row[1] == "active"
    assert len(row[0]) == 64 and row[0] != secret
    assert row[0] == hashlib.sha256(secret.encode("utf-8")).hexdigest()


def test_asset_soft_delete_writes_deleted_status(admin_client, mysql_conn):
    """数据一致性：素材上传落库 active，删除后库里为 deleted（软删不物理删行）。"""
    api = AssetApi(admin_client)
    created = api.upload_ok(make_png(320, 180), animType="fade", durationMs=500)
    try:
        with mysql_conn.cursor() as cur:
            cur.execute("SELECT status FROM asset WHERE id=%s", (created["id"],))
            assert cur.fetchone()[0] == "active"
            cur.execute("SELECT COUNT(*) FROM asset_anim WHERE asset_id=%s", (created["id"],))
            assert cur.fetchone()[0] == 1
        api.delete(created["id"])
        with mysql_conn.cursor() as cur:
            cur.execute("SELECT status FROM asset WHERE id=%s", (created["id"],))
            assert cur.fetchone()[0] == "deleted"
    finally:
        with mysql_conn.cursor() as cur:
            cur.execute("UPDATE asset SET status='deleted' WHERE id=%s", (created["id"],))


def test_ota_version_upload_persists_metadata(admin_client, mysql_conn):
    """数据一致性：上传固件后 ota_version 落库 sha256/chunk_size/chunk_total 与接口返回一致。"""
    api = OtaApi(admin_client)
    ver = "8.%d.%d" % (int(time.time() * 1000) % 50 + 10, int(time.time() * 1000) % 700 + 100)
    data = api.upload_version_ok(ver, firmware_bytes(2048, seed=2048), chunk_size=512)
    with mysql_conn.cursor() as cur:
        cur.execute("SELECT sha256, chunk_size, chunk_total, status, package_path FROM ota_version WHERE ver=%s", (ver,))
        row = cur.fetchone()
    import os
    assert row is not None
    assert row[0] == data["sha256"] and row[1] == 512 and row[2] == 4 and row[3] == "active"
    assert data["packageSize"] == 2048
    if os.path.isabs(row[4]):
        assert os.path.getsize(row[4]) == 2048


# ---------------- Redis ----------------

def test_login_token_cached_in_redis_with_ttl(cfg, base_url, redis_client):
    """缓存：登录后 Redis 写入 iot:auth:token:{token} → openid，TTL 约 7 天（604800s）。"""
    code = "qa_" + uuid.uuid4().hex[:12]
    login = AuthApi(ApiClient(base_url)).login(code)
    key = "iot:auth:token:" + login["token"]
    assert redis_client.get(key) == login["openid"]
    ttl = redis_client.ttl(key)
    assert 604000 <= ttl <= 604800


def test_provision_writes_nonce_and_session_keys(cfg, admin_client, redis_client):
    """缓存：签名配网成功后写入 nonce 防重放键（≤600s）、配网会话 Hash（≤30s）、等待上线标记（≤60s），且 nonce 重放被拒。"""
    sn = cfg["device"]["other_sn"]
    cred_api = DeviceApi(admin_client)
    secret = cred_api.issue_credential(sn)["secret"]
    nonce = "qa" + uuid.uuid4().hex
    status, resp = cred_api.provision_signed(sn, secret, nonce)
    assert status == 200 and resp.get("code") == 0, resp
    assert resp["data"]["state"] == "PENDING"
    nonce_key = "iot:device:nonce:%s:%s" % (sn, nonce)
    assert redis_client.exists(nonce_key) == 1
    assert 0 < redis_client.ttl(nonce_key) <= 600
    prov_key = "iot:provision:" + sn
    await_key = "iot:provision:await:" + sn
    assert redis_client.exists(prov_key) == 1 and 0 < redis_client.ttl(prov_key) <= 30
    assert redis_client.exists(await_key) == 1 and 0 < redis_client.ttl(await_key) <= 60
    # 同一 nonce 重放 → HTTP 200 / 业务码 2002，message 含 nonce
    status2, resp2 = cred_api.provision_signed(sn, secret, nonce)
    assert status2 == 200 and resp2.get("code") == 2002, resp2
    assert "nonce" in (resp2.get("message") or "").lower()


def test_asset_upload_does_not_touch_redis_keys(admin_client, redis_client):
    """隔离性：素材上传/删除流程不破坏已有登录态缓存（iot:auth:token:* 键数量不减少、原 token 仍有效）。"""
    before = len(redis_client.keys("iot:auth:token:*"))
    api = AssetApi(admin_client)
    created = api.upload_ok(make_png(320, 180), animType="fade", durationMs=500)
    try:
        assert len(redis_client.keys("iot:auth:token:*")) >= before
        assert admin_client.token and redis_client.exists("iot:auth:token:" + admin_client.token) == 1
    finally:
        api.delete(created["id"])


# ---------------- RabbitMQ（管理 API 拓扑 + AMQP 收发） ----------------

def _mgmt(cfg, path):
    r = cfg["rabbitmq"]
    resp = requests.get(r["mgmt_url"] + path, auth=(r["user"], r["password"]), timeout=10)
    return resp


def test_rabbitmq_retry_queue_and_dlq_topology(cfg):
    """拓扑：iot.cmd.retry（durable，x-message-ttl=30000 → DLX=iot.cmd.dlx / dlq）、iot.cmd.dlq、iot.cmd.dlx 均存在。"""
    r = cfg["rabbitmq"]
    q1 = _mgmt(cfg, "/api/queues/%2F/" + r["retry_queue"])
    q2 = _mgmt(cfg, "/api/queues/%2F/" + r["dlq"])
    ex = _mgmt(cfg, "/api/exchanges/%2F/iot.cmd.dlx")
    assert q1.status_code == 200 and q2.status_code == 200 and ex.status_code == 200, (q1.status_code, q2.status_code, ex.status_code)
    args = q1.json().get("arguments", {})
    assert args.get("x-message-ttl") == 30000
    assert args.get("x-dead-letter-exchange") == "iot.cmd.dlx"
    assert args.get("x-dead-letter-routing-key") == r["dlq"]
    assert q1.json().get("durable") is True and q2.json().get("durable") is True
    assert ex.json().get("type") == "direct"


def test_rabbitmq_dlq_bound_to_dlx(cfg):
    """拓扑：iot.cmd.dlq 绑定到死信交换机 iot.cmd.dlx，routing_key=iot.cmd.dlq。"""
    r = cfg["rabbitmq"]
    resp = _mgmt(cfg, "/api/bindings/%2F/e/iot.cmd.dlx/q/" + r["dlq"])
    assert resp.status_code == 200, resp.text
    keys = {b.get("routing_key") for b in resp.json()}
    assert r["dlq"] in keys


def test_rabbitmq_amqp_publish_consume_roundtrip(cfg):
    """AMQP 收发：pika 连 5674 声明临时队列 → 绑定 iot.cmd.dlx → 经交换机发布 → 收到同 body 消息。"""
    import pika
    r = cfg["rabbitmq"]
    cred = pika.PlainCredentials(r["user"], r["password"])
    conn = pika.BlockingConnection(pika.ConnectionParameters(host=r["host"], port=int(r["amqp_port"]), credentials=cred, heartbeat=10))
    try:
        ch = conn.channel()
        probe_q = "qa.probe." + uuid.uuid4().hex[:10]
        ch.queue_declare(queue=probe_q, durable=False, auto_delete=False)
        ch.queue_bind(queue=probe_q, exchange="iot.cmd.dlx", routing_key="qa.probe")
        body = json.dumps({"probe": probe_q}).encode()
        ch.basic_publish(exchange="iot.cmd.dlx", routing_key="qa.probe", body=body)
        deadline = time.time() + 8
        got = None
        while time.time() < deadline:
            m, _props, payload = ch.basic_get(queue=probe_q, auto_ack=True)
            if m:
                got = payload
                break
            time.sleep(0.2)
        assert got == body
        ch.queue_delete(queue=probe_q)
    finally:
        if conn.is_open:
            conn.close()


# ---------------- Mosquitto MQTT ----------------

def test_mqtt_broker_pubsub_roundtrip(cfg):
    """MQTT 收发：paho 连 1883，订阅探针主题并发布，1 秒内回收同 payload。"""
    import paho.mqtt.client as mqtt

    host, port = cfg["mqtt"]["host"], int(cfg["mqtt"]["port"])
    topic = "qa/probe/" + uuid.uuid4().hex[:10]
    got = {}
    ev_conn = threading.Event()
    ev_msg = threading.Event()

    client = mqtt.Client(client_id="qa-probe-" + uuid.uuid4().hex[:8])

    def on_connect(c, u, flags, rc):
        got["rc"] = rc
        ev_conn.set()
        c.subscribe(topic, qos=0)

    def on_message(c, u, msg):
        got["payload"] = msg.payload
        ev_msg.set()

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(host, port, keepalive=15)
    client.loop_start()
    try:
        assert ev_conn.wait(5) and got.get("rc") == 0
        decoy = b"qa-mqtt-probe-" + uuid.uuid4().hex.encode()
        client.publish(topic, decoy, qos=0)
        assert ev_msg.wait(5), "未收到自己发布的探针消息"
        assert got["payload"] == decoy
    finally:
        client.loop_stop()
        client.disconnect()