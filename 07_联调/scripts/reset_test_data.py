"""第 7.5 步 · 测试数据重置脚本（miniapp-iot-device-bridge）

用途：把项目专属库 miniapp_iot 与 Redis 复位到「干净库 + 最小种子」，供干净交接与后续回归。
口径（与 07_联调/数据重置记录.md 一致）：
  1) 重置前先 mysqldump 全量快照到 07_联调/evidence/db_snapshot_before_reset.sql；
  2) 清空本项目 9 张业务表（仅 TRUNCATE，不含 DROP DATABASE / DROP SCHEMA）；
  3) 回放 05_代码/backend/sql/init.sql（建表 + 3 台设备种子 device-001/002/003，固件 1.0.0）；
  4) 回放演示种子 07_联调/scripts/seed/*.sql：
       - ota_version：3 条 active（1.58.748 / 1.59.749 / 1.60.750[灰度 device-003]）
       - asset：2 条 active 素材（id 8、9）+ 对应 asset_anim（前端 e2e 素材库/OTA 页依赖）
  5) device-001 复位为阶段二走查基线：firmware_ver=1.58.748、current_asset_id=9、online=0；
  6) Redis（专用容器 iot-bridge-redis）FLUSHDB 清缓存；
  7) 重置后 SELECT 断言行数 + 中文回读。

只允许在本项目目录与专属容器内操作；不连其它库。
"""
from __future__ import annotations

import subprocess
import sys
from datetime import datetime
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
SCRIPT_DIR = Path(__file__).resolve().parent
EVIDENCE = PROJECT / "07_联调" / "evidence"
SEED_DIR = SCRIPT_DIR / "seed"
INIT_SQL = PROJECT / "05_代码" / "backend" / "sql" / "init.sql"

MYSQL_CONTAINER = "iot-bridge-mysql"
REDIS_CONTAINER = "iot-bridge-redis"
REDIS_PWD = "iot_bridge_pwd"
DB = "miniapp_iot"
MYSQL_USER = "root"
MYSQL_PWD = "iot_bridge_root"

TABLES = [
    "device_log",
    "state_event",
    "cmd_log",
    "device_credential",
    "ota_task",
    "ota_version",
    "asset_anim",
    "asset",
    "device",
]

EXPECT_ROWS = {
    "device": 3,
    "device_credential": 0,
    "cmd_log": 0,
    "asset": 2,
    "asset_anim": 2,
    "ota_version": 3,
    "ota_task": 0,
    "state_event": 0,
    "device_log": 0,
}

COUNT_SQL = " UNION ALL ".join(
    f"SELECT '{t}' AS t, COUNT(*) AS c FROM {t}" for t in TABLES
) + ";"


def mysql_cmd(*extra: str) -> list[str]:
    return [
        "docker", "exec", "-i", MYSQL_CONTAINER,
        "mysql", f"-u{MYSQL_USER}", f"-p{MYSQL_PWD}",
        "--default-character-set=utf8mb4", "-N", "-B", DB, *extra,
    ]


def mysql_bytes(sql_bytes: bytes) -> str:
    r = subprocess.run(mysql_cmd(), input=sql_bytes, capture_output=True)
    out = r.stdout.decode("utf-8", "replace").strip()
    if r.returncode != 0:
        err = r.stderr.decode("utf-8", "replace")
        err = "\n".join(l for l in err.splitlines() if "Using a password" not in l)
        raise RuntimeError(f"mysql failed rc={r.returncode}: {err}\nSTDOUT:\n{out}")
    return out


def mysql_text(sql: str) -> str:
    return mysql_bytes(sql.encode("utf-8"))


def read_counts() -> dict[str, int]:
    out = mysql_text(COUNT_SQL)
    counts: dict[str, int] = {}
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) == 2 and parts[0] in TABLES:
            counts[parts[0]] = int(parts[1])
    return counts


def redis_cmd(*args: str) -> str:
    r = subprocess.run(
        ["docker", "exec", REDIS_CONTAINER, "redis-cli",
         "-a", REDIS_PWD, "--no-auth-warning", *args],
        capture_output=True,
    )
    if r.returncode != 0:
        raise RuntimeError(f"redis-cli failed: {r.stderr.decode('utf-8', 'replace')}")
    return r.stdout.decode("utf-8", "replace").strip()


def snapshot() -> Path:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    target = EVIDENCE / "db_snapshot_before_reset.sql"
    if target.exists() and target.stat().st_size > 1000:
        # 已存在首轮重置前快照，不覆盖（重复执行脚本时保护原始快照）
        return target
    cmd = [
        "docker", "exec", MYSQL_CONTAINER,
        "mysqldump", f"-u{MYSQL_USER}", f"-p{MYSQL_PWD}",
        "--default-character-set=utf8mb4", "--single-transaction",
        "--databases", DB, "--routines", "--triggers",
    ]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0 or len(r.stdout) < 1000:
        raise RuntimeError(f"mysqldump failed rc={r.returncode} size={len(r.stdout)}")
    target.write_bytes(r.stdout)
    return target


def main() -> int:
    for p in (INIT_SQL, SEED_DIR / "01_ota_version.sql", SEED_DIR / "02_asset.sql", SEED_DIR / "03_asset_anim.sql"):
        if not p.exists():
            print(f"[FAIL] 缺少输入文件: {p}")
            return 2

    print(f"== reset_test_data {datetime.now():%Y-%m-%d %H:%M:%S} ==")

    # 1) 快照
    snap = snapshot()
    print(f"[1/6] 快照: {snap.name} ({snap.stat().st_size} bytes)")

    # 2) 重置前行数
    before = read_counts()
    print("[2/6] 重置前行数: " + ", ".join(f"{k}={before.get(k, -1)}" for k in TABLES))
    before_txt = EVIDENCE / "重置前行数.txt"
    if not before_txt.exists():
        before_txt.write_text(
            f"{datetime.now():%Y-%m-%d %H:%M:%S}\n"
            + "\n".join(f"{k}\t{before.get(k, -1)}" for k in TABLES) + "\n",
            encoding="utf-8",
        )

    # 3) TRUNCATE 9 张业务表（无 DROP DATABASE / DROP SCHEMA）
    truncate_sql = "SET FOREIGN_KEY_CHECKS=0;\n" + "\n".join(
        f"TRUNCATE TABLE {t};" for t in TABLES
    ) + "\nSET FOREIGN_KEY_CHECKS=1;\n"
    mysql_text(truncate_sql)
    print("[3/6] 已清空 9 张业务表")

    # 4) 回放 init.sql + 演示种子
    mysql_bytes(INIT_SQL.read_bytes())
    print("[4/6] 已回放 init.sql（建表 + 3 台设备种子）")
    for f in ("01_ota_version.sql", "02_asset.sql", "03_asset_anim.sql"):
        mysql_bytes((SEED_DIR / f).read_bytes())
        print(f"      已回放 seed/{f}")

    # 5) device-001 基线字段
    mysql_text(
        "UPDATE device SET firmware_ver='1.58.748', current_asset_id=9, online=0 "
        "WHERE sn='device-001';"
    )
    print("[5/6] device-001 已复位 firmware_ver=1.58.748, current_asset_id=9, online=0")

    # 6) Redis 清缓存
    dbsize_before = redis_cmd("DBSIZE")
    redis_cmd("FLUSHDB")
    dbsize_after = redis_cmd("DBSIZE")
    print(f"[6/6] Redis DBSIZE: {dbsize_before} -> {dbsize_after}")

    # 断言
    after = read_counts()
    print("重置后行数: " + ", ".join(f"{k}={after.get(k, -1)}" for k in TABLES))
    errors: list[str] = []
    for t, exp in EXPECT_ROWS.items():
        if after.get(t) != exp:
            errors.append(f"表 {t} 行数应为 {exp}，实际 {after.get(t)}")

    check = mysql_text(
        "SELECT id, sn, model, firmware_ver, IFNULL(current_asset_id,'NULL'), online, "
        "signal_strength, battery, owner_openid FROM device ORDER BY id;"
    )
    print("device 行:\n" + check)
    rows = [l.split("\t") for l in check.splitlines() if l.strip()]
    if len(rows) != 3:
        errors.append(f"device 行数应=3，实际 {len(rows)}")
    else:
        d1 = rows[0]
        if d1[3] != "1.58.748" or d1[4] != "9" or d1[5] != "0":
            errors.append(f"device-001 基线不符: {d1}")
        for r in rows[1:]:
            if r[3] != "1.0.0":
                errors.append(f"{r[1]} 固件应=1.0.0，实际 {r[3]}")

    ota = mysql_text(
        "SELECT id, ver, status, IFNULL(gray_list,'NULL'), package_path FROM ota_version ORDER BY id;"
    )
    print("ota_version 行:\n" + ota)
    if len([l for l in ota.splitlines() if l.strip()]) != 3:
        errors.append("ota_version 应=3 行")

    asset = mysql_text(
        "SELECT a.id, a.owner_openid, a.path, a.thumb_path, a.width, a.height, a.status "
        "FROM asset a ORDER BY a.id;"
    )
    print("asset 行:\n" + asset)
    if len([l for l in asset.splitlines() if l.strip()]) != 2:
        errors.append("asset 应=2 行")

    anim = mysql_text("SELECT id, asset_id, anim_type, duration_ms FROM asset_anim ORDER BY id;")
    print("asset_anim 行:\n" + anim)
    if len([l for l in anim.splitlines() if l.strip()]) != 2:
        errors.append("asset_anim 应=2 行")

    if dbsize_after != "0":
        errors.append(f"Redis FLUSHDB 后 DBSIZE 应=0，实际 {dbsize_after}")

    # 磁盘文件存在性
    data_dir = PROJECT / "05_代码" / "data"
    for rel in ("assets/b630f0fc228243c09c723bd7256ed0cd.jpg",
                "assets/b630f0fc228243c09c723bd7256ed0cd_thumb.jpg",
                "assets/5ffc9268a1994214b1dcc683043b1062.jpg",
                "assets/5ffc9268a1994214b1dcc683043b1062_thumb.jpg",
                "firmware/1.58.748.bin", "firmware/1.59.749.bin", "firmware/1.60.750.bin"):
        if not (data_dir / rel).exists():
            errors.append(f"种子文件缺失: {rel}")

    (EVIDENCE / "重置后行数.txt").write_text(
        f"{datetime.now():%Y-%m-%d %H:%M:%S}\n"
        + "\n".join(f"{k}\t{after.get(k, -1)}" for k in TABLES)
        + "\n\ndevice:\n" + check + "\nota_version:\n" + ota
        + "\nasset:\n" + asset + "\nasset_anim:\n" + anim + "\n",
        encoding="utf-8",
    )

    if errors:
        print("RESET_FAIL")
        for e in errors:
            print("  - " + e)
        return 1
    print("RESET_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())