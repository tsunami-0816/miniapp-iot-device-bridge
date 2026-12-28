-- miniapp-iot-device-bridge · MySQL 8.0 初始化脚本（空库执行一次即可跑全流程）
-- 库：miniapp_iot；字符集 utf8mb4 / utf8mb4_0900_ai_ci；外键统一 ON DELETE RESTRICT
-- 9 张表：device / device_credential / cmd_log / asset / asset_anim / ota_version / ota_task / state_event / device_log
USE miniapp_iot;

CREATE TABLE IF NOT EXISTS device (
  id BIGINT NOT NULL AUTO_INCREMENT COMMENT '主键',
  sn VARCHAR(32) NOT NULL COMMENT '设备序列号',
  model VARCHAR(32) NOT NULL DEFAULT 'smart-screen-v1' COMMENT '设备型号',
  firmware_ver VARCHAR(16) NOT NULL DEFAULT '1.0.0' COMMENT '当前固件版本',
  online TINYINT NOT NULL DEFAULT 0 COMMENT '在线标记 0/1（Redis 为准，DB 兜底）',
  signal_strength TINYINT NOT NULL DEFAULT 0 COMMENT '信号强度（列名避开 MySQL 保留字 SIGNAL）',
  battery TINYINT NOT NULL DEFAULT 100 COMMENT '电量百分比',
  current_asset_id BIGINT NULL COMMENT '当前素材 id',
  owner_openid VARCHAR(64) NOT NULL COMMENT '归属用户 openid',
  last_seen DATETIME NULL COMMENT '最后心跳时间',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uk_device_sn (sn),
  KEY idx_device_owner (owner_openid),
  KEY idx_device_online (online)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='设备主表';

CREATE TABLE IF NOT EXISTS device_credential (
  id BIGINT NOT NULL AUTO_INCREMENT,
  device_id BIGINT NOT NULL COMMENT '设备 id',
  secret_hash CHAR(64) NOT NULL COMMENT 'SHA-256(secret)，不存明文',
  issued_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '签发时间',
  expire_at DATETIME NULL COMMENT '过期时间（NULL=长期有效）',
  status VARCHAR(16) NOT NULL DEFAULT 'active' COMMENT 'active/revoked/expired',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_cred_device (device_id),
  CONSTRAINT fk_cred_device FOREIGN KEY (device_id) REFERENCES device (id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='设备凭证（签名校验用）';

CREATE TABLE IF NOT EXISTS cmd_log (
  id BIGINT NOT NULL AUTO_INCREMENT,
  message_id CHAR(36) NOT NULL COMMENT '指令幂等键（UUID）',
  device_id BIGINT NOT NULL,
  cmd_type VARCHAR(16) NOT NULL COMMENT 'param/asset/ota',
  payload JSON NULL COMMENT '指令载荷',
  status VARCHAR(16) NOT NULL DEFAULT 'pending' COMMENT 'pending/acked/timeout/retry/failed',
  retry INT NOT NULL DEFAULT 0 COMMENT '已重试次数',
  ack_at DATETIME NULL COMMENT 'ACK 时间',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uk_cmd_message (message_id),
  KEY idx_cmd_device_created (device_id, created_at),
  CONSTRAINT fk_cmd_device FOREIGN KEY (device_id) REFERENCES device (id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='指令日志与幂等落库';

CREATE TABLE IF NOT EXISTS asset (
  id BIGINT NOT NULL AUTO_INCREMENT,
  owner_openid VARCHAR(64) NOT NULL,
  path VARCHAR(255) NOT NULL COMMENT '原图相对路径',
  thumb_path VARCHAR(255) NOT NULL COMMENT '缩略图相对路径',
  width INT NOT NULL,
  height INT NOT NULL,
  size_bytes INT NOT NULL,
  ratio VARCHAR(8) NOT NULL DEFAULT '16:9' COMMENT '16:9/4:3',
  status VARCHAR(16) NOT NULL DEFAULT 'active' COMMENT 'active/deleted（软删）',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_asset_owner (owner_openid, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='素材库';

CREATE TABLE IF NOT EXISTS asset_anim (
  id BIGINT NOT NULL AUTO_INCREMENT,
  asset_id BIGINT NOT NULL,
  anim_type VARCHAR(16) NOT NULL DEFAULT 'fade' COMMENT 'fade/translate',
  duration_ms INT NOT NULL DEFAULT 500 COMMENT '200-2000ms',
  params JSON NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_anim_asset (asset_id),
  CONSTRAINT fk_anim_asset FOREIGN KEY (asset_id) REFERENCES asset (id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='素材动画参数（1 素材 1 动画）';

CREATE TABLE IF NOT EXISTS ota_version (
  id BIGINT NOT NULL AUTO_INCREMENT,
  ver VARCHAR(16) NOT NULL COMMENT '版本号',
  package_path VARCHAR(255) NOT NULL COMMENT '固件包相对路径',
  sha256 CHAR(64) NOT NULL,
  chunk_size INT NOT NULL DEFAULT 1024 COMMENT '分片大小（B）',
  chunk_total INT NOT NULL COMMENT '分片总数',
  gray_list JSON NULL COMMENT '灰度设备白名单，NULL/空数组=全量',
  release_note VARCHAR(255) NULL COMMENT '更新说明',
  status VARCHAR(16) NOT NULL DEFAULT 'active' COMMENT 'active/disabled',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uk_ota_ver (ver)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='固件版本';

CREATE TABLE IF NOT EXISTS ota_task (
  id BIGINT NOT NULL AUTO_INCREMENT,
  task_id CHAR(36) NOT NULL,
  device_id BIGINT NOT NULL,
  version_id BIGINT NOT NULL,
  confirmed_chunk INT NOT NULL DEFAULT 0 COMMENT '已确认分片数（断点）',
  status VARCHAR(16) NOT NULL DEFAULT 'pending' COMMENT 'pending/running/success/rollback',
  error_msg VARCHAR(128) NULL,
  from_ver VARCHAR(16) NULL COMMENT '升级前版本',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uk_task_id (task_id),
  KEY idx_task_device_id (device_id, id),
  CONSTRAINT fk_task_device FOREIGN KEY (device_id) REFERENCES device (id) ON DELETE RESTRICT,
  CONSTRAINT fk_task_version FOREIGN KEY (version_id) REFERENCES ota_version (id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='OTA 升级任务与断点';

CREATE TABLE IF NOT EXISTS state_event (
  id BIGINT NOT NULL AUTO_INCREMENT,
  device_id BIGINT NOT NULL,
  event VARCHAR(32) NOT NULL COMMENT '事件名（ONLINE/HEARTBEAT/STATE/PARAM...）',
  payload JSON NULL,
  seq BIGINT NOT NULL COMMENT '每设备递增序号',
  ts DATETIME(3) NOT NULL COMMENT '事件时间',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_state_device_id (device_id, id),
  UNIQUE KEY uk_state_dev_seq (device_id, seq),
  CONSTRAINT fk_state_device FOREIGN KEY (device_id) REFERENCES device (id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='状态事件（推送与快照补齐）';

CREATE TABLE IF NOT EXISTS device_log (
  id BIGINT NOT NULL AUTO_INCREMENT,
  device_id BIGINT NULL,
  level VARCHAR(8) NOT NULL DEFAULT 'INFO' COMMENT 'INFO/WARN/ERROR',
  event VARCHAR(32) NOT NULL,
  detail VARCHAR(512) NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  KEY idx_dlog_device (device_id, id),
  CONSTRAINT fk_dlog_device FOREIGN KEY (device_id) REFERENCES device (id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='设备日志（与 cmd_log 组成双表）';

-- seed：3 台设备（归属 dev001 登录用户 openid=mock_openid_38811c92，见 AuthService mock code2session）
INSERT IGNORE INTO device (id, sn, model, firmware_ver, online, signal_strength, battery, owner_openid)
VALUES
  (1, 'device-001', 'smart-screen-v1', '1.0.0', 0, 90, 100, 'mock_openid_38811c92'),
  (2, 'device-002', 'smart-screen-v1', '1.0.0', 0, 90, 100, 'mock_openid_38811c92'),
  (3, 'device-003', 'smart-screen-v1', '1.0.0', 0, 90, 100, 'mock_openid_38811c92');