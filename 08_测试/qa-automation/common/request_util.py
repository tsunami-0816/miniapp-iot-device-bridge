# -*- coding: utf-8 -*-
"""统一 HTTP 请求封装。

- ApiClient 构造时如传入 token，立即写入 session.headers["Authorization"]（硬规则 9，避免假 401）
- 每次请求打日志（pytest -o log_cli=true 可见）：方法/路径/HTTP 状态/业务 code/耗时
- 本地回环不走系统代理（trust_env=False）
"""
import logging
import time

import requests

log = logging.getLogger("qa.http")


class ApiClient:
    def __init__(self, base_url, token=None, timeout=20):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.token = None
        self.session = requests.Session()
        self.session.trust_env = False
        if token:
            self.set_token(token)

    def set_token(self, token):
        self.token = token
        # 硬规则 9：拿到 token 立刻进 header，不能只存实例属性忘了带
        self.session.headers["Authorization"] = "Bearer " + token

    def request(self, method, path, *, json_body=None, data=None, params=None,
                headers=None, timeout=None, raw=False, files=None):
        url = self.base_url + path
        h = dict(headers or {})
        t0 = time.perf_counter()
        resp = self.session.request(method, url, json=json_body, data=data, params=params,
                                    headers=h, timeout=timeout or self.timeout, files=files)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        if raw:
            body = resp.content
        else:
            try:
                body = resp.json()
            except ValueError:
                body = {"_raw": resp.text[:500]}
        code = body.get("code") if isinstance(body, dict) else None
        log.info("%s %s -> HTTP %s code=%s %.1fms", method, url, resp.status_code, code, elapsed_ms)
        return resp.status_code, body, elapsed_ms

    def get(self, path, **kw):
        return self.request("GET", path, **kw)

    def post(self, path, **kw):
        return self.request("POST", path, **kw)

    def delete(self, path, **kw):
        return self.request("DELETE", path, **kw)