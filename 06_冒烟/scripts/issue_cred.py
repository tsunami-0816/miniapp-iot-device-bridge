# -*- coding: utf-8 -*-
"""为指定设备签发一次性凭证，并把 secret 写到一个临时文件（供 start_demo.ps1 读取）。

用法：py -3.11 issue_cred.py <sn> [--code dev001] [--out <file>]
输出：最后一行打印 secret。
"""
import argparse
import json
import sys
import urllib.request

BASE = "http://127.0.0.1:8098"


def call(method, path, body=None, token=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sn")
    ap.add_argument("--code", default="dev001")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    tok = call("POST", "/api/auth/login", {"code": a.code})["data"]["token"]
    d = call("POST", "/api/devices/%s/credential/issue" % a.sn, {}, token=tok)
    if d.get("code") != 0:
        print("ISSUE_FAILED", json.dumps(d, ensure_ascii=False))
        return 1
    secret = d["data"]["secret"]
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(secret)
    print(secret)
    return 0


if __name__ == "__main__":
    sys.exit(main())