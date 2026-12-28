-- MySQL dump 10.13  Distrib 8.0.46, for Linux (x86_64)
--
-- Host: localhost    Database: miniapp_iot
-- ------------------------------------------------------
-- Server version	8.0.46

/*!40101 SET @OLD_CHARACTER_SET_CLIENT=@@CHARACTER_SET_CLIENT */;
/*!40101 SET @OLD_CHARACTER_SET_RESULTS=@@CHARACTER_SET_RESULTS */;
/*!40101 SET @OLD_COLLATION_CONNECTION=@@COLLATION_CONNECTION */;
/*!50503 SET NAMES utf8mb4 */;
/*!40103 SET @OLD_TIME_ZONE=@@TIME_ZONE */;
/*!40103 SET TIME_ZONE='+00:00' */;
/*!40014 SET @OLD_UNIQUE_CHECKS=@@UNIQUE_CHECKS, UNIQUE_CHECKS=0 */;
/*!40014 SET @OLD_FOREIGN_KEY_CHECKS=@@FOREIGN_KEY_CHECKS, FOREIGN_KEY_CHECKS=0 */;
/*!40101 SET @OLD_SQL_MODE=@@SQL_MODE, SQL_MODE='NO_AUTO_VALUE_ON_ZERO' */;
/*!40111 SET @OLD_SQL_NOTES=@@SQL_NOTES, SQL_NOTES=0 */;

--
-- Table structure for table `asset`
--

DROP TABLE IF EXISTS `asset`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `asset` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `owner_openid` varchar(64) NOT NULL,
  `path` varchar(255) NOT NULL COMMENT '原图相对路径',
  `thumb_path` varchar(255) NOT NULL COMMENT '缩略图相对路径',
  `width` int NOT NULL,
  `height` int NOT NULL,
  `size_bytes` int NOT NULL,
  `ratio` varchar(8) NOT NULL DEFAULT '16:9' COMMENT '16:9/4:3',
  `status` varchar(16) NOT NULL DEFAULT 'active' COMMENT 'active/deleted（软删）',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_asset_owner` (`owner_openid`,`created_at`)
) ENGINE=InnoDB AUTO_INCREMENT=12 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='素材库';
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `asset`
--

LOCK TABLES `asset` WRITE;
/*!40000 ALTER TABLE `asset` DISABLE KEYS */;
INSERT INTO `asset` VALUES (8,'mock_openid_38811c92','assets/b630f0fc228243c09c723bd7256ed0cd.jpg','assets/b630f0fc228243c09c723bd7256ed0cd_thumb.jpg',1080,810,117502,'4:3','active','2026-12-25 06:42:07','2026-12-25 06:42:07'),(9,'mock_openid_38811c92','assets/5ffc9268a1994214b1dcc683043b1062.jpg','assets/5ffc9268a1994214b1dcc683043b1062_thumb.jpg',1080,810,117502,'4:3','active','2026-12-25 06:43:49','2026-12-25 06:43:49'),(10,'mock_openid_38811c92','assets/8e15a793a2784756922ca82e0db57157.png','assets/8e15a793a2784756922ca82e0db57157_thumb.jpg',1280,720,4370,'16:9','deleted','2026-12-28 19:37:26','2026-12-28 19:37:29'),(11,'mock_openid_38811c92','assets/1c7b2f4505d449dda7062bdbadc131ec.png','assets/1c7b2f4505d449dda7062bdbadc131ec_thumb.jpg',640,360,1529,'16:9','deleted','2026-12-28 19:37:28','2026-12-28 19:37:29');
/*!40000 ALTER TABLE `asset` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `asset_anim`
--

DROP TABLE IF EXISTS `asset_anim`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `asset_anim` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `asset_id` bigint NOT NULL,
  `anim_type` varchar(16) NOT NULL DEFAULT 'fade' COMMENT 'fade/translate',
  `duration_ms` int NOT NULL DEFAULT '500' COMMENT '200-2000ms',
  `params` json DEFAULT NULL,
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_anim_asset` (`asset_id`),
  CONSTRAINT `fk_anim_asset` FOREIGN KEY (`asset_id`) REFERENCES `asset` (`id`) ON DELETE RESTRICT
) ENGINE=InnoDB AUTO_INCREMENT=12 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='素材动画参数（1 素材 1 动画）';
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `asset_anim`
--

LOCK TABLES `asset_anim` WRITE;
/*!40000 ALTER TABLE `asset_anim` DISABLE KEYS */;
INSERT INTO `asset_anim` VALUES (8,8,'translate',500,NULL,'2026-12-25 06:42:07','2026-12-25 06:42:07'),(9,9,'translate',500,NULL,'2026-12-25 06:43:49','2026-12-25 06:43:49'),(10,10,'fade',600,NULL,'2026-12-28 19:37:26','2026-12-28 19:37:26'),(11,11,'fade',500,NULL,'2026-12-28 19:37:28','2026-12-28 19:37:28');
/*!40000 ALTER TABLE `asset_anim` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `cmd_log`
--

DROP TABLE IF EXISTS `cmd_log`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `cmd_log` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `message_id` char(36) NOT NULL COMMENT '指令幂等键（UUID）',
  `device_id` bigint NOT NULL,
  `cmd_type` varchar(16) NOT NULL COMMENT 'param/asset/ota',
  `payload` json DEFAULT NULL COMMENT '指令载荷',
  `status` varchar(16) NOT NULL DEFAULT 'pending' COMMENT 'pending/acked/timeout/retry/failed',
  `retry` int NOT NULL DEFAULT '0' COMMENT '已重试次数',
  `ack_at` datetime DEFAULT NULL COMMENT 'ACK 时间',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_cmd_message` (`message_id`),
  KEY `idx_cmd_device_created` (`device_id`,`created_at`),
  CONSTRAINT `fk_cmd_device` FOREIGN KEY (`device_id`) REFERENCES `device` (`id`) ON DELETE RESTRICT
) ENGINE=InnoDB AUTO_INCREMENT=4 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='指令日志与幂等落库';
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `cmd_log`
--

LOCK TABLES `cmd_log` WRITE;
/*!40000 ALTER TABLE `cmd_log` DISABLE KEYS */;
INSERT INTO `cmd_log` VALUES (1,'76870b89-4b93-4ed3-85ff-7c9f4c27bc34',1,'param','{\"carousel\": false, \"brightness\": 55}','acked',0,'2026-12-28 19:37:21','2026-12-28 19:37:20','2026-12-28 19:37:21'),(2,'b3411889-22f9-4b43-a9e3-dff0f9e4fc5b',1,'asset','{\"anim\": {\"type\": \"fade\", \"durationMs\": 600}, \"ratio\": \"16:9\", \"assetId\": 10, \"imageUrl\": \"/files/assets/8e15a793a2784756922ca82e0db57157.png\"}','acked',0,'2026-12-28 19:37:28','2026-12-28 19:37:27','2026-12-28 19:37:28'),(3,'5834b1c4-2210-4a43-8bfd-cea6008dbce6',1,'asset','{\"anim\": {\"type\": \"fade\", \"durationMs\": 500}, \"ratio\": \"16:9\", \"assetId\": 11, \"imageUrl\": \"/files/assets/1c7b2f4505d449dda7062bdbadc131ec.png\"}','failed',0,'2026-12-28 19:37:28','2026-12-28 19:37:28','2026-12-28 19:37:28');
/*!40000 ALTER TABLE `cmd_log` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `device`
--

DROP TABLE IF EXISTS `device`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `device` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键',
  `sn` varchar(32) NOT NULL COMMENT '设备序列号',
  `model` varchar(32) NOT NULL DEFAULT 'smart-screen-v1' COMMENT '设备型号',
  `firmware_ver` varchar(16) NOT NULL DEFAULT '1.0.0' COMMENT '当前固件版本',
  `online` tinyint NOT NULL DEFAULT '0' COMMENT '在线标记 0/1（Redis 为准，DB 兜底）',
  `signal_strength` tinyint NOT NULL DEFAULT '0' COMMENT '信号强度（列名避开 MySQL 保留字 SIGNAL）',
  `battery` tinyint NOT NULL DEFAULT '100' COMMENT '电量百分比',
  `current_asset_id` bigint DEFAULT NULL COMMENT '当前素材 id',
  `owner_openid` varchar(64) NOT NULL COMMENT '归属用户 openid',
  `last_seen` datetime DEFAULT NULL COMMENT '最后心跳时间',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_device_sn` (`sn`),
  KEY `idx_device_owner` (`owner_openid`),
  KEY `idx_device_online` (`online`)
) ENGINE=InnoDB AUTO_INCREMENT=4 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='设备主表';
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `device`
--

LOCK TABLES `device` WRITE;
/*!40000 ALTER TABLE `device` DISABLE KEYS */;
INSERT INTO `device` VALUES (1,'device-001','smart-screen-v1','1.58.748',0,88,96,10,'mock_openid_38811c92','2026-12-28 19:37:24','2026-12-27 07:36:38','2026-12-28 19:38:02'),(2,'device-002','smart-screen-v1','1.0.0',0,90,100,NULL,'mock_openid_38811c92',NULL,'2026-12-27 07:36:38','2026-12-27 07:36:38'),(3,'device-003','smart-screen-v1','1.0.0',0,90,100,NULL,'mock_openid_38811c92',NULL,'2026-12-27 07:36:38','2026-12-27 07:36:38');
/*!40000 ALTER TABLE `device` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `device_credential`
--

DROP TABLE IF EXISTS `device_credential`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `device_credential` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `device_id` bigint NOT NULL COMMENT '设备 id',
  `secret_hash` char(64) NOT NULL COMMENT 'SHA-256(secret)，不存明文',
  `issued_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '签发时间',
  `expire_at` datetime DEFAULT NULL COMMENT '过期时间（NULL=长期有效）',
  `status` varchar(16) NOT NULL DEFAULT 'active' COMMENT 'active/revoked/expired',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_cred_device` (`device_id`),
  CONSTRAINT `fk_cred_device` FOREIGN KEY (`device_id`) REFERENCES `device` (`id`) ON DELETE RESTRICT
) ENGINE=InnoDB AUTO_INCREMENT=3 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='设备凭证（签名校验用）';
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `device_credential`
--

LOCK TABLES `device_credential` WRITE;
/*!40000 ALTER TABLE `device_credential` DISABLE KEYS */;
INSERT INTO `device_credential` VALUES (1,1,'d42cb35f2018387c0b4fa6e86f725a97c417d442a61c4a8f0857507b4834c49f','2026-12-28 19:37:19',NULL,'active','2026-12-28 19:37:19','2026-12-28 19:37:19'),(2,2,'dffaed4715114420a842e87049bcde20219e22a4966b05374c605ed92f491924','2026-12-28 19:37:20',NULL,'active','2026-12-28 19:37:20','2026-12-28 19:37:20');
/*!40000 ALTER TABLE `device_credential` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `device_log`
--

DROP TABLE IF EXISTS `device_log`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `device_log` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `device_id` bigint DEFAULT NULL,
  `level` varchar(8) NOT NULL DEFAULT 'INFO' COMMENT 'INFO/WARN/ERROR',
  `event` varchar(32) NOT NULL,
  `detail` varchar(512) DEFAULT NULL,
  `created_at` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (`id`),
  KEY `idx_dlog_device` (`device_id`,`id`),
  CONSTRAINT `fk_dlog_device` FOREIGN KEY (`device_id`) REFERENCES `device` (`id`) ON DELETE RESTRICT
) ENGINE=InnoDB AUTO_INCREMENT=22 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='设备日志（与 cmd_log 组成双表）';
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `device_log`
--

LOCK TABLES `device_log` WRITE;
/*!40000 ALTER TABLE `device_log` DISABLE KEYS */;
INSERT INTO `device_log` VALUES (1,1,'INFO','CRED_ISSUE','credentialId=1','2026-12-28 19:37:19.330'),(2,1,'INFO','ONLINE','seq=1','2026-12-28 19:37:19.400'),(3,1,'INFO','PROVISION','nonce=fd33d6d2fa5cd3f2 mqttSent=true','2026-12-28 19:37:19.467'),(4,1,'INFO','ONLINE','seq=2','2026-12-28 19:37:19.495'),(5,1,'INFO','PROVISION','重复提交复用会话 retry=1 nonce=e2e-replay-1798457838','2026-12-28 19:37:19.506'),(6,1,'INFO','PROVISION','state=SUCCESS','2026-12-28 19:37:19.511'),(7,1,'WARN','PROVISION_REPLAY','nonce 重放被拒 code=2002 nonce=e2e-replay-1798457838','2026-12-28 19:37:19.556'),(8,2,'INFO','CRED_ISSUE','credentialId=2','2026-12-28 19:37:19.675'),(9,2,'INFO','PROVISION','nonce=e2e-timeout-1798457838-a mqttSent=true','2026-12-28 19:37:19.709'),(10,2,'INFO','PROVISION','重复提交复用会话 retry=1 nonce=e2e-timeout-1798457838-b','2026-12-28 19:37:19.743'),(11,1,'INFO','CMD_SEND','type=param messageId=76870b89-4b93-4ed3-85ff-7c9f4c27bc34 sent=true','2026-12-28 19:37:20.490'),(12,1,'INFO','STATE','seq=3','2026-12-28 19:37:20.513'),(13,1,'INFO','CMD_ACK','messageId=76870b89-4b93-4ed3-85ff-7c9f4c27bc34 ok=true','2026-12-28 19:37:20.535'),(14,1,'INFO','CMD_SEND','type=asset messageId=b3411889-22f9-4b43-a9e3-dff0f9e4fc5b sent=true','2026-12-28 19:37:26.535'),(15,1,'INFO','STATE','seq=4','2026-12-28 19:37:27.587'),(16,1,'INFO','ASSET_APPLIED','messageId=b3411889-22f9-4b43-a9e3-dff0f9e4fc5b assetId=10','2026-12-28 19:37:27.612'),(17,1,'INFO','CMD_ACK','messageId=b3411889-22f9-4b43-a9e3-dff0f9e4fc5b ok=true','2026-12-28 19:37:27.628'),(18,1,'INFO','CMD_SEND','type=asset messageId=5834b1c4-2210-4a43-8bfd-cea6008dbce6 sent=true','2026-12-28 19:37:27.986'),(19,1,'WARN','CMD_ACK','messageId=5834b1c4-2210-4a43-8bfd-cea6008dbce6 ok=false','2026-12-28 19:37:28.042'),(20,2,'WARN','PROVISION_TIMEOUT','code=2003 30s 内未收到 up/online','2026-12-28 19:37:49.729'),(21,1,'WARN','OFFLINE','30s 无心跳，置为离线 seq=5','2026-12-28 19:38:02.131');
/*!40000 ALTER TABLE `device_log` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `ota_task`
--

DROP TABLE IF EXISTS `ota_task`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `ota_task` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `task_id` char(36) NOT NULL,
  `device_id` bigint NOT NULL,
  `version_id` bigint NOT NULL,
  `confirmed_chunk` int NOT NULL DEFAULT '0' COMMENT '已确认分片数（断点）',
  `status` varchar(16) NOT NULL DEFAULT 'pending' COMMENT 'pending/running/success/rollback',
  `error_msg` varchar(128) DEFAULT NULL,
  `from_ver` varchar(16) DEFAULT NULL COMMENT '升级前版本',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_task_id` (`task_id`),
  KEY `idx_task_device_id` (`device_id`,`id`),
  KEY `fk_task_version` (`version_id`),
  CONSTRAINT `fk_task_device` FOREIGN KEY (`device_id`) REFERENCES `device` (`id`) ON DELETE RESTRICT,
  CONSTRAINT `fk_task_version` FOREIGN KEY (`version_id`) REFERENCES `ota_version` (`id`) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='OTA 升级任务与断点';
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `ota_task`
--

LOCK TABLES `ota_task` WRITE;
/*!40000 ALTER TABLE `ota_task` DISABLE KEYS */;
/*!40000 ALTER TABLE `ota_task` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `ota_version`
--

DROP TABLE IF EXISTS `ota_version`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `ota_version` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `ver` varchar(16) NOT NULL COMMENT '版本号',
  `package_path` varchar(255) NOT NULL COMMENT '固件包相对路径',
  `sha256` char(64) NOT NULL,
  `chunk_size` int NOT NULL DEFAULT '1024' COMMENT '分片大小（B）',
  `chunk_total` int NOT NULL COMMENT '分片总数',
  `gray_list` json DEFAULT NULL COMMENT '灰度设备白名单，NULL/空数组=全量',
  `release_note` varchar(255) DEFAULT NULL COMMENT '更新说明',
  `status` varchar(16) NOT NULL DEFAULT 'active' COMMENT 'active/disabled',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_ota_ver` (`ver`)
) ENGINE=InnoDB AUTO_INCREMENT=11 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='固件版本';
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `ota_version`
--

LOCK TABLES `ota_version` WRITE;
/*!40000 ALTER TABLE `ota_version` DISABLE KEYS */;
INSERT INTO `ota_version` VALUES (7,'1.58.748','firmware/1.58.748.bin','8b2ecff5ba0120de53045a9a18f2139b607ea8e35354dcd4959c2500908634a1',1024,6,NULL,'e2e','active','2026-12-25 05:44:15','2026-12-25 10:50:46'),(8,'1.59.749','firmware/1.59.749.bin','c606f42e09664441c6091f5ffd71093942e5a2dfc73b98364bb0f0c98d27d203',1024,4,NULL,'e2e','active','2026-12-25 05:44:16','2026-12-25 10:50:46'),(9,'1.60.750','firmware/1.60.750.bin','d5cf9e575ca6d9675e2a178e2d86823152e6a74d111fd06c77446816d12851d1',1024,2,'[\"device-003\"]','e2e','active','2026-12-25 05:44:16','2026-12-25 05:44:16'),(10,'1.48.338','firmware/1.48.338.bin','8b03bc2c290c94372d450b3eedbae9cac5e46e49d9bb4d2377c919202358236c',1024,8,NULL,'e2e','active','2026-12-28 19:37:29','2026-12-28 19:37:29');
/*!40000 ALTER TABLE `ota_version` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `state_event`
--

DROP TABLE IF EXISTS `state_event`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `state_event` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `device_id` bigint NOT NULL,
  `event` varchar(32) NOT NULL COMMENT '事件名（ONLINE/HEARTBEAT/STATE/PARAM...）',
  `payload` json DEFAULT NULL,
  `seq` bigint NOT NULL COMMENT '每设备递增序号',
  `ts` datetime(3) NOT NULL COMMENT '事件时间',
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_state_dev_seq` (`device_id`,`seq`),
  KEY `idx_state_device_id` (`device_id`,`id`),
  CONSTRAINT `fk_state_device` FOREIGN KEY (`device_id`) REFERENCES `device` (`id`) ON DELETE RESTRICT
) ENGINE=InnoDB AUTO_INCREMENT=6 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='状态事件（推送与快照补齐）';
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `state_event`
--

LOCK TABLES `state_event` WRITE;
/*!40000 ALTER TABLE `state_event` DISABLE KEYS */;
INSERT INTO `state_event` VALUES (1,1,'ONLINE','{\"sn\": \"device-001\", \"signal\": 88, \"battery\": 96}',1,'2026-12-28 19:37:19.369','2026-12-28 19:37:19'),(2,1,'ONLINE','{\"sn\": \"device-001\", \"nonce\": \"fd33d6d2fa5cd3f2\", \"signal\": 88, \"battery\": 96}',2,'2026-12-28 19:37:19.477','2026-12-28 19:37:19'),(3,1,'STATE','{\"sn\": \"device-001\", \"applied\": \"param\", \"assetId\": null, \"carousel\": false, \"imageUrl\": null, \"brightness\": 55, \"firmwareVer\": \"1.0.0\", \"refreshInterval\": 60}',3,'2026-12-28 19:37:20.500','2026-12-28 19:37:20'),(4,1,'STATE','{\"sn\": \"device-001\", \"applied\": \"asset\", \"assetId\": 10, \"carousel\": false, \"imageUrl\": \"/files/assets/8e15a793a2784756922ca82e0db57157.png\", \"brightness\": 55, \"firmwareVer\": \"1.0.0\", \"refreshInterval\": 60}',4,'2026-12-28 19:37:27.576','2026-12-28 19:37:28'),(5,1,'OFFLINE','{}',5,'2026-12-28 19:38:02.111','2026-12-28 19:38:02');
/*!40000 ALTER TABLE `state_event` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Dumping routines for database 'miniapp_iot'
--
/*!40103 SET TIME_ZONE=@OLD_TIME_ZONE */;

/*!40101 SET SQL_MODE=@OLD_SQL_MODE */;
/*!40014 SET FOREIGN_KEY_CHECKS=@OLD_FOREIGN_KEY_CHECKS */;
/*!40014 SET UNIQUE_CHECKS=@OLD_UNIQUE_CHECKS */;
/*!40101 SET CHARACTER_SET_CLIENT=@OLD_CHARACTER_SET_CLIENT */;
/*!40101 SET CHARACTER_SET_RESULTS=@OLD_CHARACTER_SET_RESULTS */;
/*!40101 SET COLLATION_CONNECTION=@OLD_COLLATION_CONNECTION */;
/*!40111 SET SQL_NOTES=@OLD_SQL_NOTES */;

-- Dump completed on 2026-12-28 19:38:51
