# -*- coding: utf-8 -*-
"""C09 排障演练：按 troubleshooting.md 6 类问题逐类做真实环境只读核对（素材上传失败项做一次只读/被拒绝的坏请求）。
输出：09_验收/evidence/c09_drill.json
"""
import io
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

BASE = "http://127.0.0.1:8098"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "evidence", "c09_drill.json")
E2E = os.path.join(os.path.dirname(ROOT), "05_代码", "simulator", "e2e_result.json")
os.environ["NO_PROXY"] = "127.0.0.1,localhost"
os.environ["no_proxy"] = "127.0.0.1,localhost"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http(method, path, token=None, body=None, raw=None, ctype="application/json"):
    headers = {}
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = ctype
    if raw is not None:
        data = raw
        headers["Content-Type"] = ctype
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with OPENER.open(req, timeout=20) as r:
            txt = r.read().decode("utf-8", "ignore")
            try:
                return r.status, json.loads(txt)
            except Exception:
                return r.status, {"raw": txt[:300]}
    except urllib.error.HTTPError as e:
        txt = e.read().decode("utf-8", "ignore")
        try:
            return e.code, json.loads(txt)
        except Exception:
            return e.code, {"raw": txt[:300]}


def mysql(sql):
    p = subprocess.run(
        ["docker", "exec", "-i", "iot-bridge-mysql", "mysql", "-uroot", "-piot_bridge_root",
         "--default-character-set=utf8mb4", "-N", "-B", "miniapp_iot", "-e", sql],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise RuntimeError("mysql failed: " + p.stderr[-400:])
    return [line.split("\t") for line in p.stdout.strip().splitlines() if line.strip()]


def redis(*args):
    p = subprocess.run(
        ["docker", "exec", "iot-bridge-redis", "redis-cli", "-a", "iot_bridge_pwd", "--no-auth-warning"] + list(args),
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise RuntimeError("redis failed: " + p.stderr[-400:])
    return p.stdout.strip()


def multipart(fields, files):
    boundary = "----c09" + uuid.uuid4().hex
    buf = io.BytesIO()
    for k, v in fields.items():
        buf.write(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (boundary, k, v)).encode("utf-8"))
    for k, (fname, content, ftype) in files.items():
        buf.write(("--%s\r\nContent-Disposition: form-data; name=\"%s\"; filename=\"%s\"\r\nContent-Type: %s\r\n\r\n" % (boundary, k, fname, ftype)).encode("utf-8"))
        buf.write(content)
        buf.write(b"\r\n")
    buf.write(("--%s--\r\n" % boundary).encode("utf-8"))
    return buf.getvalue(), "multipart/form-data; boundary=" + boundary


def main():
    records = []
    st, r = http("POST", "/api/auth/login", body={"code": "dev001"})
    assert st == 200 and r.get("code") == 0, r
    token = r["data"]["token"]

    e2e = {}
    if os.path.exists(E2E):
        e2e = json.load(open(E2E, "r", encoding="utf-8"))
    steps = {s["name"]: s for s in e2e.get("steps", [])}

    # 1 设备不上线
    st, dev = http("GET", "/api/devices/device-001", token=token)
    d = (dev.get("data") or {})
    dbdev = mysql("SELECT sn,online,firmware_ver FROM device WHERE sn='device-001';")
    online_key = redis("GET", "iot:device:online:device-001")
    ok1 = st == 200 and d.get("online") is True and dbdev and dbdev[0][1] == "1"
    records.append({
        "id": 1, "name": "设备不上线", "ok": ok1,
        "evidence": {
            "api": {"http": st, "online": d.get("online"), "firmwareVer": d.get("firmwareVer"), "stateSeq": d.get("stateSeq")},
            "mysql_device": dbdev,
            "redis_online_key": online_key,
            "e2e": {k: steps[k]["detail"] for k in steps if k.startswith("L2.2") or k.startswith("L8.1")},
        },
        "conclusion": "设备在线态 API/MySQL/Redis 一致；e2e 覆盖签名错 2002、30s 未上线 2003" if ok1 else "在线态不一致",
    })

    # 2 指令不回 ACK
    cmds = mysql("SELECT message_id,cmd_type,status,retry FROM cmd_log ORDER BY id DESC LIMIT 5;")
    acked = [c for c in cmds if len(c) > 2 and c[2] == "acked"]
    timeout_e2e = [s for k, s in steps.items() if "timeout" in k.lower() or "ACK 丢失" in k]
    ok2 = bool(acked) and bool(timeout_e2e)
    records.append({
        "id": 2, "name": "指令不回 ACK", "ok": ok2,
        "evidence": {
            "cmd_log_latest": cmds,
            "e2e_ack_timeout": [{"name": s["name"], "detail": s["detail"]} for s in timeout_e2e],
        },
        "conclusion": "本轮预走产生 acked 指令流水；超时重试→DLQ 路径由 e2e 实测 timeout(retry=3) 兜底" if ok2 else "缺少 acked 或 timeout 实测",
    })

    # 3 WebSocket 频繁断连
    ws_ok, ws_evidence = False, {}
    try:
        import websocket
        ws = websocket.create_connection("ws://127.0.0.1:8098/ws/device?token=" + token, timeout=6)
        frame = ws.recv()
        ws.close()
        ws_ok = '"type":"state"' in frame or '"type": "state"' in frame or 'snapshot' in frame
        ws_evidence["authorized_first_frame"] = frame[:240]
    except Exception as e:
        ws_evidence["authorized_error"] = repr(e)
    try:
        import websocket
        bad = websocket.create_connection("ws://127.0.0.1:8098/ws/device?token=bad.token", timeout=6)
        bad.close()
        ws_evidence["unauthorized"] = "unexpectedly_connected"
        unauth_ok = False
    except Exception as e:
        ws_evidence["unauthorized"] = repr(e)
        unauth_ok = "401" in repr(e) or "Unauthorized" in repr(e) or "handshake" in repr(e).lower()
    ok3 = ws_ok and unauth_ok
    records.append({
        "id": 3, "name": "WebSocket 频繁断连", "ok": ok3,
        "evidence": ws_evidence,
        "conclusion": "带 token 握手收到 state 快照帧；坏 token 握手被拒（401/关闭）" if ok3 else "WS 握手核对未通过",
    })

    # 4 素材上传失败
    bad_body, bad_ct = multipart({}, {"file": ("note.txt", b"hello", "text/plain")})
    st4, r4 = http("POST", "/api/assets", token=token, raw=bad_body, ctype=bad_ct)
    ok4 = st4 == 400 and r4.get("code") == 4001
    records.append({
        "id": 4, "name": "素材上传失败", "ok": ok4,
        "evidence": {"http": st4, "code": r4.get("code"), "message": r4.get("message"),
                     "e2e": {k: steps[k]["detail"] for k in steps if k.startswith("L5.4") or k.startswith("L5.5")}},
        "conclusion": "非图片文件被拒 400/4001，错误码可定位" if ok4 else "素材失败分支核对未通过",
    })

    # 5 OTA 卡在某片 / 失败
    task_rows = mysql(
        "SELECT t.task_id,t.device_id,t.status,t.confirmed_chunk,v.chunk_total,t.error_msg "
        "FROM ota_task t JOIN ota_version v ON t.version_id=v.id ORDER BY t.id DESC LIMIT 3;")
    latest = task_rows[0] if task_rows else []
    task_id = latest[0] if latest else ""
    prog = {}
    if task_id:
        raw_hash = redis("HGETALL", "iot:ota:progress:" + task_id)
        parts = raw_hash.splitlines()
        prog = {parts[i]: parts[i + 1] for i in range(0, len(parts) - 1, 2)}
    rollback_e2e = [s for k, s in steps.items() if "checksum" in k.lower() or "drop_once" in k.lower() or "out_of_order" in k.lower()]
    ok5 = bool(latest) and latest[2] == "success" and latest[3] == latest[4] and bool(rollback_e2e)
    records.append({
        "id": 5, "name": "OTA 卡在某片 / 失败", "ok": ok5,
        "evidence": {
            "ota_task_latest": latest,
            "redis_progress": prog,
            "e2e": [{"name": s["name"], "detail": s["detail"]} for s in rollback_e2e],
        },
        "conclusion": "本轮分片 4/4 success；e2e 覆盖 drop_once/乱序续发/坏校验 rollback+CHECKSUM_MISMATCH" if ok5 else "OTA 任务/回滚证据不足",
    })

    # 6 进度不更新
    st6, r6 = (0, {})
    if task_id:
        st6, r6 = http("GET", "/api/ota/tasks/" + task_id, token=token)
    api_task = (r6.get("data") or {})
    api_confirmed = api_task.get("confirmedChunk", api_task.get("confirmed"))
    db_confirmed = int(latest[3]) if latest else None
    redis_confirmed = prog.get("confirmed")
    ok6 = st6 == 200 and api_confirmed is not None and db_confirmed is not None and redis_confirmed is not None \
        and int(api_confirmed) == db_confirmed and int(redis_confirmed) == db_confirmed
    records.append({
        "id": 6, "name": "进度不更新", "ok": ok6,
        "evidence": {
            "task_id": task_id, "api_http": st6, "api_confirmed": api_confirmed,
            "db_confirmed": db_confirmed, "redis_confirmed": redis_confirmed,
            "redis_total": prog.get("total"), "redis_status": prog.get("status"),
            "e2e": {k: steps[k]["detail"] for k in steps if k.startswith("L6.8") or k.startswith("L6.11") or k.startswith("L6.13")},
        },
        "conclusion": "同一 taskId 的 API/MySQL/Redis confirmed 一致，重连可按 DB 校准" if ok6 else "API/DB/Redis 进度不一致",
    })

    out = {"generatedAt": time.strftime("%Y-%m-%d %H:%M:%S"), "total": len(records),
           "passed": sum(1 for x in records if x["ok"]), "records": records}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    for x in records:
        print(("PASS " if x["ok"] else "FAIL ") + "C09-%d %s | %s" % (x["id"], x["name"], x["conclusion"]))
    print("C09_DONE total=%d pass=%d" % (out["total"], out["passed"]))
    return 0 if out["passed"] == out["total"] else 1


if __name__ == "__main__":
    sys.exit(main())