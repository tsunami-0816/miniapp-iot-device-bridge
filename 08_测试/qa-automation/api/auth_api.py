# -*- coding: utf-8 -*-
"""登录接口层。"""
from common.assert_util import assert_ok


class AuthApi:
    def __init__(self, client):
        self.client = client

    def login(self, code, expect=True):
        status, body, _ = self.client.post("/api/auth/login", json_body={"code": code})
        if expect:
            return assert_ok(status, body)
        return status, body

    def health(self):
        status, body, elapsed = self.client.get("/api/health")
        return status, body, elapsed