# -*- coding: utf-8 -*-
"""素材接口层：上传（multipart）/ 列表 / 详情 / 软删 / 下发设备。"""
from common.assert_util import assert_ok


class AssetApi:
    def __init__(self, client):
        self.client = client

    def upload(self, content, filename="qa.png", ctype="image/png", **fields):
        data = {k: str(v) for k, v in fields.items() if v is not None}
        files = {"file": (filename, content, ctype)}
        status, body, _ = self.client.post("/api/assets", data=data, files=files)
        return status, body

    def upload_ok(self, content, filename="qa.png", ctype="image/png", **fields):
        status, body = self.upload(content, filename, ctype, **fields)
        return assert_ok(status, body)

    def list(self, page=1, size=10):
        status, body, _ = self.client.get("/api/assets", params={"page": page, "size": size})
        return assert_ok(status, body)

    def detail(self, asset_id):
        status, body, _ = self.client.get("/api/assets/%s" % asset_id)
        return assert_ok(status, body)

    def delete(self, asset_id):
        status, body, _ = self.client.delete("/api/assets/%s" % asset_id)
        return assert_ok(status, body)

    def deploy(self, asset_id, sn):
        status, body, _ = self.client.post("/api/assets/%s/deploy" % asset_id, json_body={"sn": sn})
        return status, body

    def deploy_ok(self, asset_id, sn):
        status, body = self.deploy(asset_id, sn)
        return assert_ok(status, body)