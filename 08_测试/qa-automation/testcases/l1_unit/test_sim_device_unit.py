# -*- coding: utf-8 -*-
"""L1 单元测试：复用产品自带模拟设备纯逻辑单测（05_代码/simulator/test_sim_device.py，20 条）。

被测对象是真实产品代码 sim_device.py（签名材料 / 分片校验 / 乱序续发 / ACK 组包等纯函数），
不连 MQTT、不碰 DB/HTTP —— 符合 L1「纯函数/边界逻辑，不碰外部依赖」定位。
"""
import sys
from pathlib import Path

import pytest

SIM_DIR = Path(__file__).resolve().parents[3] / "05_代码" / "simulator"
if str(SIM_DIR) not in sys.path:
    sys.path.insert(0, str(SIM_DIR))

pytestmark = pytest.mark.l1

# 产品单测函数以 test_* 命名，直接导入即被 pytest 收集（同一份断言，不复制不改写）
from test_sim_device import *  # noqa: F401,F403,E402