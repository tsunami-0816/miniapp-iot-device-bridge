# -*- coding: utf-8 -*-
"""T23 健康检查脚本：调用 GET /api/health，汇总 db/redis/mqtt/rabbitmq 四组件与 WS 会话数。

用法：
    py -3.11 health_check.py                         # 单次检查，全 UP 退出 0，否则 1
    py -3.11 health_check.py --base http://127.0.0.1:8098
    py -3.11 health_check.py --watch 10              # 每 10s 检查一次（Ctrl+C 退出）
    py -3.11 health_check.py --json                  # 原样输出响应 JSON（便于接入监控）
不依赖第三方库，仅标准库 urllib。
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request


def fetch_health(base, timeout=5.0):
    url = base.rstrip('/') + '/api/health'
    req = urllib.request.Request(url, headers={'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


def evaluate(body):
    """返回 (ok: bool, lines: list[str])。"""
    data = (body or {}).get('data') or {}
    comps = data.get('components') or {}
    lines = ['service=%s version=%s status=%s wsSessions=%s time=%s' % (
        data.get('service'), data.get('version'), data.get('status'), data.get('wsSessions'), data.get('time'))]
    ok = body.get('code') == 0 and data.get('status') == 'UP'
    for name in ('db', 'redis', 'mqtt', 'rabbitmq'):
        st = comps.get(name)
        lines.append('  %-9s %s' % (name, st if st is not None else 'MISSING'))
        if st != 'UP':
            ok = False
    return ok, lines


def check_once(base, as_json=False, timeout=5.0):
    try:
        body = fetch_health(base, timeout)
    except urllib.error.HTTPError as e:
        print('FAIL /api/health HTTP %s' % e.code)
        return 1
    except Exception as e:
        print('FAIL /api/health unreachable: %r' % (e,))
        return 1
    ok, lines = evaluate(body)
    if as_json:
        print(json.dumps(body, ensure_ascii=False))
    else:
        for l in lines:
            print(l)
        print('RESULT: %s' % ('UP' if ok else 'DOWN'))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description='miniapp-iot-device-bridge 健康检查')
    ap.add_argument('--base', default=os.environ.get('E2E_BASE', 'http://127.0.0.1:8098'))
    ap.add_argument('--timeout', type=float, default=5.0)
    ap.add_argument('--watch', type=float, default=0, help='>0 时按该间隔循环检查')
    ap.add_argument('--json', action='store_true', help='输出原始 JSON')
    args = ap.parse_args()
    if args.watch > 0:
        try:
            while True:
                rc = check_once(args.base, args.json, args.timeout)
                print('--- %s rc=%d ---' % (time.strftime('%H:%M:%S'), rc))
                time.sleep(args.watch)
        except KeyboardInterrupt:
            return 0
    return check_once(args.base, args.json, args.timeout)


if __name__ == '__main__':
    sys.exit(main())