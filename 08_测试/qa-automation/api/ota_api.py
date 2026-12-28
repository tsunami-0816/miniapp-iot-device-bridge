# -*- coding: utf-8 -*-
"""OTA 接口层：上传固件版本 / 版本列表 / 最新可升级 / 任务创建·查询·列表·上报。"""
from common.assert_util import assert_ok


class OtaApi:
    def __init__(self, client):
        self.client = client

    def upload_version(self, ver, content, filename="fw.bin", release_note="qa", gray_list=None, chunk_size=None):
        data = {"ver": ver, "releaseNote": release_note}
        if gray_list:
            data["grayList"] = gray_list
        if chunk_size:
            data["chunkSize"] = str(chunk_size)
        files = {"file": (filename, content, "application/octet-stream")}
        status, body, _ = self.client.post("/api/ota/versions", data=data, files=files)
        return status, body

    def upload_version_ok(self, ver, content, filename="fw.bin", release_note="qa", gray_list=None, chunk_size=None):
        status, body = self.upload_version(ver, content, filename, release_note, gray_list, chunk_size)
        return assert_ok(status, body)

    def list_versions(self, page=1, size=10):
        status, body, _ = self.client.get("/api/ota/versions", params={"page": page, "size": size})
        return assert_ok(status, body)

    def latest(self, sn, current_ver=None):
        params = {"sn": sn}
        if current_ver:
            params["currentVer"] = current_ver
        status, body, _ = self.client.get("/api/ota/versions/latest", params=params)
        return assert_ok(status, body)

    def create_task(self, sn, ver):
        status, body, _ = self.client.post("/api/ota/tasks", json_body={"sn": sn, "ver": ver})
        return status, body

    def create_task_ok(self, sn, ver):
        status, body = self.create_task(sn, ver)
        return assert_ok(status, body)

    def list_tasks(self, sn=None, device_id=None, page=1, size=10):
        params = {"page": page, "size": size}
        if sn:
            params["sn"] = sn
        if device_id is not None:
            params["deviceId"] = device_id
        status, body, _ = self.client.get("/api/ota/tasks", params=params)
        return assert_ok(status, body)

    def get_task(self, task_id):
        status, body, _ = self.client.get("/api/ota/tasks/%s" % task_id)
        return status, body

    def report(self, task_id, body_report):
        status, body, _ = self.client.post("/api/ota/tasks/%s/report" % task_id, json_body=body_report)
        return status, body