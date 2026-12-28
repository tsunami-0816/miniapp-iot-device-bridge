# -*- coding: utf-8 -*-
"""指令接口层：下发 / 按 messageId 查 / 设备指令分页。"""
from common.assert_util import assert_ok


class CommandApi:
    def __init__(self, client):
        self.client = client

    def send(self, sn, body):
        status, body_r, _ = self.client.post("/api/devices/%s/commands" % sn, json_body=body)
        return status, body_r

    def send_ok(self, sn, body):
        status, body_r = self.send(sn, body)
        return assert_ok(status, body_r)

    def get(self, message_id):
        status, body_r, _ = self.client.get("/api/commands/%s" % message_id)
        return status, body_r

    def get_ok(self, message_id):
        status, body_r = self.get(message_id)
        return assert_ok(status, body_r)

    def list(self, sn, page=1, size=10):
        status, body_r, _ = self.client.get("/api/devices/%s/commands" % sn, params={"page": page, "size": size})
        return assert_ok(status, body_r)