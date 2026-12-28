# 慢查询与索引验证（T26 · 5A 后端）

- 执行库：`miniapp_iot`（容器 `iot-bridge-mysql`，MySQL 8.0，宿主机 3310）
- 执行时间：2026-12-25 05:49（夜间 05 轮）
- 说明：e2e 联调刚跑完，表中为真实联调数据（cmd_log 10 行 / state_event 31 行 / device_log 89 行）。数据量小，优化器倾向走聚簇主键 + 回表过滤；重点确认 **无 `type=ALL` 全表扫描、无 `Using filesort` 额外排序**。

## 1. 指令记录：按设备最近 N 条

```sql
EXPLAIN SELECT * FROM cmd_log WHERE device_id=1 ORDER BY id DESC LIMIT 20;
```

| id | select_type | table | type | possible_keys | key | key_len | rows | filtered | Extra |
|---|---|---|---|---|---|---|---|---|---|
| 1 | SIMPLE | cmd_log | index | idx_cmd_device_created | PRIMARY | 8 | 10 | 100.00 | Using where; Backward index scan |

- `key=PRIMARY` + `Backward index scan`：按自增主键倒序扫描，`device_id` 在扫描时过滤（`Using where`），无 filesort。
- 数据量增大后的走法：`idx_cmd_device_created (device_id, created_at)` 可命中 `device_id` 等值前缀；当前小表下优化器选 PK 倒序更省。
- 现有索引：`PRIMARY(id)`、`uk_cmd_message(message_id)`（幂等）、`idx_cmd_device_created(device_id, created_at)`。

## 2. 最新设备状态：按设备取 seq 最大一条

```sql
EXPLAIN SELECT * FROM state_event WHERE device_id=1 ORDER BY id DESC LIMIT 1;
```

| id | select_type | table | type | possible_keys | key | key_len | rows | filtered | Extra |
|---|---|---|---|---|---|---|---|---|---|
| 1 | SIMPLE | state_event | range | uk_state_dev_seq,idx_state_device_id | idx_state_device_id | 8 | 31 | 100.00 | Using index condition; Backward index scan |

- 走 `idx_state_device_id (device_id, id)`，`range` 访问且索引已覆盖排序，无 filesort。
- 现有索引：`PRIMARY(id)`、`uk_state_dev_seq(device_id, seq)`（状态事件幂等去重）、`idx_state_device_id(device_id, id)`。

## 3. 设备日志：按设备最近 N 条

```sql
EXPLAIN SELECT * FROM device_log WHERE device_id=1 ORDER BY id DESC LIMIT 20;
```

| id | select_type | table | type | possible_keys | key | key_len | rows | filtered | Extra |
|---|---|---|---|---|---|---|---|---|---|
| 1 | SIMPLE | device_log | index | idx_dlog_device | PRIMARY | 8 | 20 | 100.00 | Using where; Backward index scan |

- 同 1：小表走 PK 倒序扫描 + `device_id` 过滤，无 filesort。
- 现有索引：`PRIMARY(id)`、`idx_dlog_device(device_id, id)`。

## 4. 结论

| 查询 | 结果 |
|---|---|
| 三条高频查询均无 `type=ALL` 全表扫描 | ✅ |
| 三条均无 `Using filesort`（排序由索引顺序满足） | ✅ |
| 幂等类唯一键（`uk_cmd_message` / `uk_state_dev_seq`）已建 | ✅ |
| 诚实边界 | 联调数据量很小（≤89 行），优化器选择 PK 倒序而非二级索引属正常；若后续数据量上升到百万级，需 `ANALYZE TABLE` 后复测 `cmd_log.device_id` 等值选择性 |

复现命令（任选其一）：

```powershell
docker exec -i iot-bridge-mysql mysql -uroot -piot_bridge_root miniapp_iot -e "EXPLAIN SELECT * FROM cmd_log WHERE device_id=1 ORDER BY id DESC LIMIT 20;"
```

原始输出留存：本轮 `EXPLAIN` 输出见项目 `_生产运行日志.md` 当晚条目 / `_设计实施映射表.md` D-54/D-55 验证证据列。