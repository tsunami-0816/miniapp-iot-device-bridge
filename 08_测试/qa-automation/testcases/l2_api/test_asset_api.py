# -*- coding: utf-8 -*-
"""L2 接口集成：素材上传/列表/详情/软删/下发（类型·大小·尺寸·动画参数边界 + 越权）。"""
from contextlib import contextmanager

import pytest

from api.asset_api import AssetApi
from common.assert_util import assert_fail, assert_ok, assert_page
from common.data_util import make_jpeg, make_png

pytestmark = pytest.mark.l2


@contextmanager
def temp_asset(api, content=None, **fields):
    """自建自清：上传一个素材，用例结束软删（硬规则 3：用例独立、自造数据自清理）。"""
    content = content if content is not None else make_png(320, 180)
    data = api.upload_ok(content, **fields)
    try:
        yield data
    finally:
        try:
            api.delete(data["id"])
        except Exception:
            pass


@pytest.mark.p0
def test_upload_png_fade_success(admin_client, base_url):
    """正向：上传 1280x720 PNG + fade 600ms + 16:9 → 返回尺寸/动画/可访问 URL，静态图片可下载。"""
    api = AssetApi(admin_client)
    data = api.upload_ok(make_png(1280, 720), filename="qa.png", animType="fade", durationMs=600, ratio="16:9")
    try:
        assert data["width"] == 1280 and data["height"] == 720
        assert data["status"] == "active"
        assert data["ratio"] == "16:9"
        assert data["anim"]["type"] == "fade" and data["anim"]["durationMs"] == 600
        assert data["imageUrl"].startswith("/files/assets/") and data["thumbUrl"].startswith("/files/assets/")
        assert data["sizeBytes"] > 0 and data["id"] > 0
        s1 = admin_client.session.get(base_url + data["imageUrl"], timeout=10)
        s2 = admin_client.session.get(base_url + data["thumbUrl"], timeout=10)
        assert s1.status_code == 200 and len(s1.content) > 0
        assert s2.status_code == 200 and len(s2.content) > 0
    finally:
        api.delete(data["id"])


def test_upload_jpeg_translate_anim_success(admin_client):
    """正向：JPG + translate 800ms + 4:3 上传成功，动画参数落库回读一致。"""
    api = AssetApi(admin_client)
    with temp_asset(api, make_jpeg(640, 480), filename="qa.jpg", ctype="image/jpeg",
                    animType="translate", durationMs=800, ratio="4:3") as created:
        assert created["anim"]["type"] == "translate" and created["anim"]["durationMs"] == 800
        assert created["width"] == 640 and created["height"] == 480
        detail = api.detail(created["id"])
        assert detail["anim"]["type"] == "translate" and detail["anim"]["durationMs"] == 800


@pytest.mark.parametrize("fields", [
    {"animType": "zoom"},
    {"animType": "fade", "durationMs": 150},
    {"animType": "fade", "durationMs": 2500},
    {"animType": "fade", "durationMs": 600, "ratio": "1:1"},
])
def test_upload_invalid_anim_or_ratio_rejected(admin_client, fields):
    """反向/边界：animType 非 fade/translate、durationMs 越界(200–2000)、ratio 非 16:9/4:3 → 400/1001。"""
    status, body = AssetApi(admin_client).upload(make_png(320, 180), **fields)
    assert_fail(status, body, 1001, 400)


def test_upload_unsupported_type_rejected(admin_client):
    """反向：非 jpg/png（txt）→ HTTP 400 / 4001（ASSET_UNSUPPORTED）。"""
    status, body = AssetApi(admin_client).upload(b"hello", filename="note.txt", ctype="text/plain")
    assert_fail(status, body, 4001, 400)


def test_upload_oversize_file_rejected(admin_client):
    """边界：体积 >2MB → HTTP 400 / 4001。"""
    status, body = AssetApi(admin_client).upload(b"x" * (2 * 1024 * 1024 + 10), filename="huge.png", ctype="image/png")
    assert_fail(status, body, 4001, 400)


def test_upload_corrupted_image_rejected(admin_client):
    """反向：后缀 .png 但内容不是有效图片 → HTTP 400 / 4001。"""
    status, body = AssetApi(admin_client).upload(b"not-a-real-png", filename="fake.png", ctype="image/png")
    assert_fail(status, body, 4001, 400)


def test_upload_dimension_over_4000_rejected(admin_client):
    """边界：单边 4200px（>4000）→ HTTP 400 / 4001。"""
    status, body = AssetApi(admin_client).upload(make_png(4200, 100), filename="wide.png", ctype="image/png")
    assert_fail(status, body, 4001, 400)


@pytest.mark.xfail(strict=True, reason="Q-025 已知P2：非 multipart 请求 POST /api/assets 返回 500/5002（MultipartException 未映射），契约应为 400/1001")
def test_upload_missing_file_rejected(admin_client):
    """反向：缺 file 字段 → HTTP 400 / 1001。"""
    status, body, _ = admin_client.post("/api/assets", data={"animType": "fade"})
    assert_fail(status, body, 1001, 400)


def test_upload_requires_auth(anon_client):
    """未授权：无 token 上传素材 → HTTP 401 / 1002。"""
    status, body, _ = anon_client.post("/api/assets", files={"file": ("a.png", make_png(100, 100), "image/png")})
    assert_fail(status, body, 1002, 401)


def test_asset_list_contains_created_and_page_structure(admin_client):
    """正向：新建素材出现在列表第 1 页，分页结构正确、total≥1。"""
    api = AssetApi(admin_client)
    with temp_asset(api) as created:
        data = api.list(page=1, size=100)
        assert_page(data, page=1)
        assert any(i["id"] == created["id"] for i in data["items"])
        assert data["total"] >= 1


def test_asset_detail_and_soft_delete_then_404(admin_client):
    """正向+生命周期：软删后 status=deleted，详情/列表不可见（404/1004），且列表不再出现。"""
    api = AssetApi(admin_client)
    created = api.upload_ok(make_png(320, 180), animType="fade", durationMs=500)
    aid = created["id"]
    assert api.detail(aid)["id"] == aid
    api.delete(aid)
    status, body, _ = admin_client.get("/api/assets/%d" % aid)
    assert_fail(status, body, 1004, 404)
    listed = api.list(page=1, size=100)
    assert all(i["id"] != aid for i in listed["items"])
    # 软删后再次删除同 id：状态已 deleted → 按不存在处理 404/1004
    status2, body2, _ = admin_client.delete("/api/assets/%d" % aid)
    assert_fail(status2, body2, 1004, 404)


def test_asset_detail_forbidden_for_other_user(admin_client, user_client):
    """越权：dev002 查看 dev001 的素材详情 → HTTP 403 / 1003。"""
    api = AssetApi(admin_client)
    with temp_asset(api) as created:
        status, body, _ = user_client.get("/api/assets/%d" % created["id"])
        assert_fail(status, body, 1003, 403)


def test_asset_delete_forbidden_for_other_user(admin_client, user_client):
    """越权：dev002 删除 dev001 的素材 → HTTP 403 / 1003。"""
    api = AssetApi(admin_client)
    with temp_asset(api) as created:
        status, body, _ = user_client.delete("/api/assets/%d" % created["id"])
        assert_fail(status, body, 1003, 403)


def test_asset_deploy_missing_sn_rejected(admin_client):
    """反向：下发素材缺 sn → HTTP 400 / 1001。"""
    api = AssetApi(admin_client)
    with temp_asset(api) as created:
        status, body, _ = admin_client.post("/api/assets/%d/deploy" % created["id"], json_body={})
        assert_fail(status, body, 1001, 400)


def test_asset_deploy_offline_device_returns_2001(admin_client):
    """业务失败：向离线设备 device-002 下发素材 → HTTP 200 / 业务码 2001（DEVICE_OFFLINE）。"""
    api = AssetApi(admin_client)
    with temp_asset(api) as created:
        status, body = api.deploy(created["id"], "device-002")
        assert status == 200 and body.get("code") == 2001, body


def test_asset_deploy_forbidden_for_other_user(admin_client, fresh_user_client):
    """越权：全新用户下发他人的素材 → HTTP 403 / 1003。"""
    api = AssetApi(admin_client)
    with temp_asset(api) as created:
        status, body, _ = fresh_user_client.post("/api/assets/%d/deploy" % created["id"], json_body={"sn": "device-001"})
        assert_fail(status, body, 1003, 403)