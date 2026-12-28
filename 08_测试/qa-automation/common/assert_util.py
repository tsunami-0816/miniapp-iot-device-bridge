# -*- coding: utf-8 -*-
"""统一返回体断言：{code,message,data,traceId,timestamp}。

- assert_ok：HTTP 200/201 都接受（硬规则 10），code==0，且带 traceId/timestamp，返回 data
- assert_fail：校验 HTTP 状态 + 业务错误码（G6：不只断言 HTTP 200，必须打业务码/字段）
"""


def _envelope_ok(body):
    return isinstance(body, dict) and {"code", "message", "data", "traceId", "timestamp"} <= set(body.keys())


def assert_ok(status, body, http=(200, 201)):
    """断言成功响应，返回业务 data。"""
    assert status in http, "HTTP 状态应为 %s，实际 %s，body=%s" % (http, status, str(body)[:300])
    assert _envelope_ok(body), "响应体不是统一 Result 信封: %s" % str(body)[:300]
    assert body["code"] == 0, "业务 code 应为 0，实际 %s（%s）" % (body.get("code"), body.get("message"))
    assert body.get("traceId"), "traceId 不能为空"
    return body.get("data")


def assert_fail(status, body, code, http):
    """断言失败响应：HTTP 状态与业务错误码都要对。"""
    allowed = http if isinstance(http, (tuple, list, set)) else (http,)
    assert status in allowed, "HTTP 状态应为 %s，实际 %s，body=%s" % (allowed, status, str(body)[:300])
    assert isinstance(body, dict), "响应体应为 JSON"
    assert body.get("code") == code, "业务 code 应为 %s，实际 %s（%s）" % (code, body.get("code"), body.get("message"))
    return body


def assert_page(data, *, page=None):
    """分页结构 data={items,total,page,size} 的基础校验。"""
    assert isinstance(data, dict), "分页 data 应为对象"
    assert isinstance(data.get("items"), list), "分页 items 应为列表"
    assert isinstance(data.get("total"), int) and data["total"] >= 0, "total 应为非负整数"
    if page is not None:
        assert data.get("page") == page, "page 应为 %s，实际 %s" % (page, data.get("page"))
    assert len(data["items"]) <= int(data.get("size", len(data["items"]) or 1)) or not data["items"]
    return data