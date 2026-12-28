# -*- coding: utf-8 -*-
"""设备接口层：列表 / 详情 / 快照 / 日志 / 凭证签发 / 配网。"""
import hashlib
import hmac
import json
import time

from common.assert_util import assert_ok


class DeviceApi:
    def __init__(self, client):
        self.client = client

    def list(self, online=None, page=1, size=10):
        params = {"page": page, "size": size}
        if online is not None:
            params["online"] = str(online).lower()
        status, body, _ = self.client.get("/api/devices", params=params)
        return assert_ok(status, body)

    def detail(self, sn):
        status, body, _ = self.client.get("/api/devices/%s" % sn)
        return assert_ok(status, body)

    def snapshot(self, sn):
        status, body, _ = self.client.get("/api/devices/%s/snapshot" % sn)
        return assert_ok(status, body)

    def logs(self, sn, level=None, page=1, size=20):
        params = {"page": page, "size": size}
        if level:
            params["level"] = level
        status, body, _ = self.client.get("/api/devices/%s/logs" % sn, params=params)
        return assert_ok(status, body)

    def issue_credential(self, sn):
        status, body, _ = self.client.post("/api/devices/%s/credential/issue" % sn)
        return assert_ok(status, body)

    def provision_signed(self, sn, secret, nonce, ts=None):
        ts = str(int(time.time() * 1000)) if ts is None else str(ts)
        key = hashlib.sha256(secret.encode("utf-8")).hexdigest()
        sign = hmac.new(key.encode("utf-8"), (sn + ts + nonce).encode("utf-8"), hashlib.sha256).hexdigest()
        headers = {"X-Device-Id": sn, "X-Timestamp": ts, "X-Nonce": nonce, "X-Sign": sign}
        status, body, _ = self.client.post(
            "/api/devices/provision", json_body={"sn": sn}, headers=headers)
        return status, body