# -*- coding: utf-8 -*-
"""测试数据构造工具：内存生成 PNG/JPG、固件字节、轮询等待终态（硬规则 8：显式等终态，不 sleep 死等）。"""
import io
import os
import time

from PIL import Image, ImageDraw


def make_png(w=1280, h=720, color=(30, 120, 220)):
    img = Image.new("RGB", (w, h), color)
    d = ImageDraw.Draw(img)
    d.rectangle([20, 20, w - 20, h - 20], outline=(255, 255, 255), width=4)
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def make_jpeg(w=640, h=480, color=(200, 80, 60)):
    img = Image.new("RGB", (w, h), color)
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=85)
    return out.getvalue()


def firmware_bytes(n=8 * 1024, seed=None):
    """确定性伪随机固件字节（便于复现；默认随机）。"""
    if seed is not None:
        import random
        rnd = random.Random(seed)
        return bytes(rnd.randrange(256) for _ in range(n))
    return os.urandom(n)


def wait_until(fn, timeout=15, interval=0.25, desc=""):
    """轮询直到 fn() 返回 truthy；超时抛 AssertionError。"""
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = fn()
        if last:
            return last
        time.sleep(interval)
    raise AssertionError("wait_until timeout: %s last=%r" % (desc, last))