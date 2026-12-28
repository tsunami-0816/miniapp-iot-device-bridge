package com.iot.devicebridge.service;

import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.UpdateWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.ObjectMapper;
import com.iot.devicebridge.common.BizException;
import com.iot.devicebridge.common.ErrorCode;
import com.iot.devicebridge.common.PageData;
import com.iot.devicebridge.entity.Device;
import com.iot.devicebridge.entity.OtaTask;
import com.iot.devicebridge.entity.OtaVersion;
import com.iot.devicebridge.mapper.DeviceMapper;
import com.iot.devicebridge.mapper.OtaTaskMapper;
import com.iot.devicebridge.mapper.OtaVersionMapper;
import com.iot.devicebridge.mqtt.MqttGateway;
import com.iot.devicebridge.util.CryptoUtil;
import com.iot.devicebridge.ws.DeviceWebSocketHandler;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.web.multipart.MultipartFile;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.time.Duration;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.Base64;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;

/**
 * OTA 域服务：固件版本上传/查询/最新版本、升级任务创建（Redis 防重锁 300s + 看门狗每 120s 续期）、
 * 1024B 分片 MQTT 下发（单片 3s 重发 ≤3 次、乱序按 expected 续发、断线按 confirmedChunk 续传）、
 * 进度写 Redis Hash iot:ota:progress:{taskId}(1h) 并经 WS ota_progress 推送、设备上报 success/rollback。
 * P1-3：后端链路验证用本段 e2e JSON 日志（含 taskId/ver/chunk/checksum）。
 */
@Service
public class OtaService {
    private static final Logger log = LoggerFactory.getLogger(OtaService.class);
    public static final String PROGRESS_KEY = "iot:ota:progress:";
    public static final String LOCK_KEY = "iot:ota:lock:";
    public static final int LOCK_TTL_SECONDS = 300;
    private static final long CHUNK_ACK_TIMEOUT_MS = 3000;
    private static final int CHUNK_MAX_RETRY = 3;

    private final OtaVersionMapper versionMapper;
    private final OtaTaskMapper taskMapper;
    private final DeviceMapper deviceMapper;
    private final DeviceService deviceService;
    private final AuthService authService;
    private final StringRedisTemplate redis;
    private final ObjectProvider<MqttGateway> mqttProvider;
    private final ObjectProvider<DeviceWebSocketHandler> wsProvider;
    private final ObjectMapper om = new ObjectMapper();
    private final Path firmwareDir;
    private final ExecutorService workers = Executors.newFixedThreadPool(2, r -> {
        Thread t = new Thread(r, "ota-sender");
        t.setDaemon(true);
        return t;
    });
    private final Map<String, CompletableFuture<Map<String, Object>>> ackWaiters = new ConcurrentHashMap<>();
    private final Map<String, Long> activeLocks = new ConcurrentHashMap<>();

    public OtaService(OtaVersionMapper versionMapper, OtaTaskMapper taskMapper, DeviceMapper deviceMapper,
                      DeviceService deviceService, AuthService authService, StringRedisTemplate redis,
                      ObjectProvider<MqttGateway> mqttProvider,
                      ObjectProvider<DeviceWebSocketHandler> wsProvider,
                      @Value("${app.data-dir:./data}") String dataDir) {
        this.versionMapper = versionMapper;
        this.taskMapper = taskMapper;
        this.deviceMapper = deviceMapper;
        this.deviceService = deviceService;
        this.authService = authService;
        this.redis = redis;
        this.mqttProvider = mqttProvider;
        this.wsProvider = wsProvider;
        this.firmwareDir = Paths.get(dataDir, "firmware").toAbsolutePath().normalize();
        try {
            Files.createDirectories(firmwareDir);
        } catch (IOException e) {
            log.warn("create firmware dir failed: {}", e.getMessage());
        }
    }

    // ------------------------------------------------------------------ 版本管理

    public Map<String, Object> uploadVersion(String openid, MultipartFile file, String ver, String releaseNote, String grayList, Integer chunkSize) {
        // I-04 返工（D-34）：固件上传仅管理员（app.auth.admin-openids 白名单）；非管理员 → 403/1003
        if (!authService.isAdmin(openid)) {
            log.warn("OTA upload forbidden openid={} (not admin) code=1003", openid);
            throw new BizException(ErrorCode.FORBIDDEN, "仅管理员可上传固件版本");
        }
        if (ver == null || !ver.matches("^\\d{1,3}\\.\\d{1,3}\\.\\d{1,3}$")) {
            throw new BizException(ErrorCode.INVALID_PARAM, "ver 需为 x.y.z 格式（如 1.1.0）");
        }
        if (file == null || file.isEmpty()) {
            throw new BizException(ErrorCode.INVALID_PARAM, "固件包不能为空");
        }
        if (file.getSize() > 10L * 1024 * 1024) {
            throw new BizException(ErrorCode.INVALID_PARAM, "固件包超过 10MB 上限");
        }
        int cs = chunkSize == null ? 1024 : chunkSize;
        if (cs < 256 || cs > 4096) {
            throw new BizException(ErrorCode.INVALID_PARAM, "chunkSize 需在 256-4096");
        }
        if (versionMapper.selectCount(new QueryWrapper<OtaVersion>().eq("ver", ver)) > 0) {
            throw new BizException(ErrorCode.CONFLICT, "版本号已存在");
        }
        byte[] bytes;
        try {
            bytes = file.getBytes();
        } catch (IOException e) {
            throw new BizException(ErrorCode.INTERNAL_ERROR, "读取固件失败");
        }
        int total = (int) Math.ceil(bytes.length / (double) cs);
        String sha = CryptoUtil.sha256Hex(bytes);
        try {
            Files.write(firmwareDir.resolve(ver + ".bin"), bytes);
        } catch (IOException e) {
            throw new BizException(ErrorCode.INTERNAL_ERROR, "保存固件失败");
        }
        OtaVersion v = new OtaVersion();
        v.ver = ver;
        v.packagePath = "firmware/" + ver + ".bin";
        v.sha256 = sha;
        v.chunkSize = cs;
        v.chunkTotal = total;
        v.grayList = normalizeGrayList(grayList);
        v.releaseNote = releaseNote == null ? null : (releaseNote.length() > 250 ? releaseNote.substring(0, 250) : releaseNote);
        v.status = "active";
        v.createdAt = LocalDateTime.now();
        v.updatedAt = LocalDateTime.now();
        versionMapper.insert(v);
        log.info("[OTA-E2E] upload ver={} size={} sha256={} chunkSize={} chunkTotal={}", ver, bytes.length, sha, cs, total);
        return versionView(v, bytes.length);
    }

    public Map<String, Object> listVersions(int page, int size) {
        PageData.checkPage(page, size);
        Page<OtaVersion> p = versionMapper.selectPage(new Page<>(page, size), new QueryWrapper<OtaVersion>().orderByDesc("id"));
        List<Map<String, Object>> items = new ArrayList<>();
        for (OtaVersion v : p.getRecords()) {
            items.add(versionView(v, (int) fileSize(v.packagePath)));
        }
        return new LinkedHashMap<>(Map.of("items", (Object) items, "total", p.getTotal(), "page", page, "size", size));
    }

    public Map<String, Object> latestVersion(String sn, String currentVer) {
        if (sn == null || sn.isBlank()) {
            throw new BizException(ErrorCode.INVALID_PARAM, "sn 不能为空");
        }
        List<OtaVersion> list = versionMapper.selectList(new QueryWrapper<OtaVersion>().eq("status", "active").orderByDesc("id"));
        String cur = currentVer == null ? "" : currentVer.trim();
        for (OtaVersion v : list) {
            if (!grayContains(v.grayList, sn)) {
                continue;
            }
            // I-08 返工：按语义化版本号比较，只有比设备当前版本更新才提示升级（避免高版本设备被「升级」到更旧 active 版本）
            if (!cur.isEmpty() && compareVer(v.ver, cur) <= 0) {
                continue;
            }
            Map<String, Object> data = new LinkedHashMap<>();
            data.put("sn", sn);
            data.put("currentVer", currentVer);
            data.put("update", true);
            data.put("ver", v.ver);
            data.put("sha256", v.sha256);
            data.put("chunkSize", v.chunkSize);
            data.put("chunkTotal", v.chunkTotal);
            data.put("packageSize", fileSize(v.packagePath));
            data.put("releaseNote", v.releaseNote);
            data.put("grayCount", grayCount(v.grayList));
            return data;
        }
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("sn", sn);
        data.put("currentVer", currentVer);
        data.put("update", false);
        data.put("ver", cur.isEmpty() ? null : cur);
        data.put("reason", list.isEmpty() ? "版本池为空" : "设备当前版本不低于可用版本（或无灰度名额）");
        return data;
    }

    /** I-08 返工：x.y.z 语义化版本号比较（返回 <0 / 0 / >0；非法/空按 0.0.0 处理）。 */
    public static int compareVer(String a, String b) {
        int[] pa = parseVer(a);
        int[] pb = parseVer(b);
        for (int i = 0; i < 3; i++) {
            if (pa[i] != pb[i]) {
                return Integer.compare(pa[i], pb[i]);
            }
        }
        return 0;
    }

    private static int[] parseVer(String v) {
        int[] out = new int[]{0, 0, 0};
        if (v == null || v.isBlank()) {
            return out;
        }
        String[] parts = v.trim().split("\\.");
        for (int i = 0; i < 3 && i < parts.length; i++) {
            try {
                out[i] = Integer.parseInt(parts[i].trim());
            } catch (NumberFormatException ignore) {
                out[i] = 0;
            }
        }
        return out;
    }

    // ------------------------------------------------------------------ 任务

    public Map<String, Object> createTask(String openid, Map<String, Object> body) {
        if (body == null || body.get("sn") == null || String.valueOf(body.get("sn")).isBlank()) {
            throw new BizException(ErrorCode.INVALID_PARAM, "sn 不能为空");
        }
        String sn = String.valueOf(body.get("sn")).trim();
        Device d = deviceService.requireOwned(sn, openid);
        String taskIdIn = body.get("taskId") == null ? null : String.valueOf(body.get("taskId")).trim();
        if (taskIdIn != null && !taskIdIn.isEmpty()) {
            OtaTask existed = findByTaskId(taskIdIn);
            if (existed != null) {
                if (!existed.deviceId.equals(d.id)) {
                    throw new BizException(ErrorCode.CONFLICT, "taskId 已被其它设备使用");
                }
                return taskView(existed, d.sn);
            }
        }
        if (!deviceService.isOnline(sn)) {
            throw new BizException(ErrorCode.DEVICE_OFFLINE, "设备离线，无法创建 OTA 任务");
        }
        String ver = body.get("ver") == null ? null : String.valueOf(body.get("ver")).trim();
        OtaVersion v = null;
        if (ver != null && !ver.isEmpty()) {
            v = versionMapper.selectOne(new QueryWrapper<OtaVersion>().eq("ver", ver).eq("status", "active").last("limit 1"));
        } else {
            for (OtaVersion cand : versionMapper.selectList(new QueryWrapper<OtaVersion>().eq("status", "active").orderByDesc("id"))) {
                if (grayContains(cand.grayList, sn) && compareVer(cand.ver, d.firmwareVer) > 0) {
                    v = cand;
                    break;
                }
            }
        }
        if (v == null) {
            throw new BizException(ErrorCode.NOT_FOUND, "没有可用的固件版本");
        }
        if (v.ver.equals(d.firmwareVer) || compareVer(v.ver, d.firmwareVer) <= 0) {
            throw new BizException(ErrorCode.CONFLICT, "目标版本不高于设备当前版本（当前 " + d.firmwareVer + "，目标 " + v.ver + "）");
        }
        String taskId = (taskIdIn == null || taskIdIn.isEmpty()) ? UUID.randomUUID().toString() : taskIdIn;
        if (taskId.length() > 36) {
            throw new BizException(ErrorCode.INVALID_PARAM, "taskId 长度需 ≤36");
        }
        // 防重锁：同设备同时只允许 1 个 OTA 任务（SET NX EX 300）
        Boolean locked = redis.opsForValue().setIfAbsent(LOCK_KEY + d.id, taskId, Duration.ofSeconds(LOCK_TTL_SECONDS));
        if (!Boolean.TRUE.equals(locked)) {
            throw new BizException(ErrorCode.CONFLICT, "该设备已有 OTA 任务进行中（或回滚保护窗口未过）");
        }
        OtaTask t = new OtaTask();
        t.taskId = taskId;
        t.deviceId = d.id;
        t.versionId = v.id;
        t.confirmedChunk = 0;
        t.status = "pending";
        t.fromVer = d.firmwareVer;
        t.createdAt = LocalDateTime.now();
        t.updatedAt = LocalDateTime.now();
        try {
            taskMapper.insert(t);
        } catch (Exception e) {
            redis.delete(LOCK_KEY + d.id);
            throw new BizException(ErrorCode.CONFLICT, "任务创建冲突，请重试");
        }
        activeLocks.put(taskId, d.id);
        setProgress(taskId, 0, v.chunkTotal, "pending", null);
        pushProgress(t, d.ownerOpenid, v.chunkTotal, "pending", 0, d.sn);
        log.info("[OTA-E2E] task_created taskId={} sn={} ver={} fromVer={} total={}", taskId, sn, v.ver, d.firmwareVer, v.chunkTotal);
        workers.submit(() -> runTask(taskId));
        return taskView(t, d.sn);
    }

    public Map<String, Object> getTask(String taskId, String openid) {
        OtaTask t = findByTaskId(taskId);
        if (t == null) {
            throw new BizException(ErrorCode.NOT_FOUND, "任务不存在");
        }
        Device d = deviceService.requireById(t.deviceId, openid);
        return taskView(t, d.sn);
    }

    public Map<String, Object> listTasks(String openid, Long deviceId, String sn, int page, int size) {
        PageData.checkPage(page, size);
        Device d;
        if (deviceId != null) {
            d = deviceService.requireById(deviceId, openid);
        } else if (sn != null && !sn.isBlank()) {
            d = deviceService.requireOwned(sn, openid);
        } else {
            throw new BizException(ErrorCode.INVALID_PARAM, "deviceId 或 sn 至少传一个");
        }
        Page<OtaTask> p = taskMapper.selectPage(new Page<>(page, size),
                new QueryWrapper<OtaTask>().eq("device_id", d.id).orderByDesc("id"));
        List<Map<String, Object>> items = new ArrayList<>();
        for (OtaTask t : p.getRecords()) {
            items.add(taskView(t, d.sn));
        }
        return new LinkedHashMap<>(Map.of("items", (Object) items, "total", p.getTotal(), "page", page, "size", size));
    }

    public Map<String, Object> report(String taskId, String openid, Map<String, Object> body) {
        OtaTask t = findByTaskId(taskId);
        if (t == null) {
            throw new BizException(ErrorCode.NOT_FOUND, "任务不存在");
        }
        Device d = deviceService.requireById(t.deviceId, openid);
        if (body == null || body.get("status") == null) {
            throw new BizException(ErrorCode.INVALID_PARAM, "status 不能为空（success/rollback）");
        }
        String status = String.valueOf(body.get("status")).trim();
        if (!List.of("success", "rollback").contains(status)) {
            throw new BizException(ErrorCode.INVALID_PARAM, "status 仅支持 success/rollback");
        }
        if (List.of("success", "rollback").contains(t.status)) {
            return taskView(t, d.sn); // 终态幂等
        }
        String errorMsg = body.get("errorMsg") == null ? null : String.valueOf(body.get("errorMsg"));
        if (errorMsg != null && errorMsg.toUpperCase().contains("CHECKSUM_MISMATCH")) {
            errorMsg = "CHECKSUM_MISMATCH"; // 校验失败统一错误码文本（与架构/D-39 一致）
        }
        if (errorMsg != null && errorMsg.length() > 120) {
            errorMsg = errorMsg.substring(0, 120);
        }
        LocalDateTime now = LocalDateTime.now();
        int rows = taskMapper.update(null, new UpdateWrapper<OtaTask>().eq("id", t.id).in("status", "pending", "running")
                .set("status", status).set("error_msg", errorMsg).set("updated_at", now));
        if (rows == 0) {
            return taskView(findByTaskId(taskId), d.sn);
        }
        OtaVersion v = versionMapper.selectById(t.versionId);
        if ("success".equals(status) && v != null) {
            deviceMapper.update(null, new UpdateWrapper<Device>().eq("id", d.id).set("firmware_ver", v.ver).set("updated_at", now));
        }
        deviceService.insertLog(d.id, "success".equals(status) ? "INFO" : "WARN", "OTA_REPORT",
                "taskId=" + taskId + " status=" + status + (errorMsg == null ? "" : " errorMsg=" + errorMsg));
        setProgress(taskId, t.confirmedChunk, v == null ? 0 : v.chunkTotal, status, errorMsg);
        releaseLock(taskId, d.id);
        OtaTask fresh = findByTaskId(taskId);
        pushProgress(fresh, d.ownerOpenid, v == null ? 0 : v.chunkTotal, status, fresh.confirmedChunk, d.sn);
        log.info("[OTA-E2E] report taskId={} sn={} status={} errorMsg={}", taskId, d.sn, status, errorMsg);
        return taskView(fresh, d.sn);
    }

    // ------------------------------------------------------------------ 分片下发主循环

    private void runTask(String taskId) {
        OtaTask t = findByTaskId(taskId);
        if (t == null) {
            return;
        }
        Device d = deviceMapper.selectById(t.deviceId);
        OtaVersion v = versionMapper.selectById(t.versionId);
        if (d == null || v == null) {
            failTask(taskId, "任务关联数据缺失");
            return;
        }
        byte[] bytes;
        try {
            bytes = Files.readAllBytes(firmwareDir.resolve(v.ver + ".bin"));
        } catch (IOException e) {
            failTask(taskId, "固件文件缺失");
            return;
        }
        taskMapper.update(null, new UpdateWrapper<OtaTask>().eq("id", t.id).set("status", "running").set("updated_at", LocalDateTime.now()));
        setProgress(taskId, t.confirmedChunk, v.chunkTotal, "running", null);
        pushProgress(t, d.ownerOpenid, v.chunkTotal, "running", t.confirmedChunk, d.sn);
        int chunkSize = v.chunkSize;
        int total = v.chunkTotal;
        int i = Math.max(0, t.confirmedChunk);
        // I-09 返工：乱序续发（out_of_order expected 回退）若无轮次上限，畸形设备可让 worker 空转；总轮次上限=片数×3+5
        int rounds = 0;
        int maxRounds = total * 3 + 5;
        while (i < total) {
            if (++rounds > maxRounds) {
                failTask(taskId, "CHUNK_LOOP_LIMIT rounds=" + rounds + " total=" + total);
                return;
            }
            int from = i * chunkSize;
            int to = Math.min(bytes.length, from + chunkSize);
            String b64 = Base64.getEncoder().encodeToString(java.util.Arrays.copyOfRange(bytes, from, to));
            Map<String, Object> payload = new LinkedHashMap<>();
            payload.put("taskId", taskId);
            payload.put("index", i);
            payload.put("total", total);
            payload.put("chunkSize", chunkSize);
            payload.put("isLast", i == total - 1);
            payload.put("data", b64);
            boolean acked = false;
            int attempt = 0;
            int next = i + 1;
            while (!acked) {
                CompletableFuture<Map<String, Object>> f = new CompletableFuture<>();
                ackWaiters.put(waiterKey(taskId, i), f);
                mqttProvider.getObject().publish("iot/dev/" + d.sn + "/down/ota_chunk", toJson(payload));
                Map<String, Object> ack;
                try {
                    ack = f.get(CHUNK_ACK_TIMEOUT_MS, TimeUnit.MILLISECONDS);
                } catch (TimeoutException te) {
                    ack = null;
                } catch (Exception e) {
                    ack = null;
                } finally {
                    ackWaiters.remove(waiterKey(taskId, i), f);
                }
                if (ack == null) {
                    attempt++;
                    if (attempt > CHUNK_MAX_RETRY) {
                        failTask(taskId, "CHUNK_TIMEOUT index=" + i);
                        return;
                    }
                    log.info("[OTA-E2E] chunk resend taskId={} index={} attempt={}", taskId, i, attempt);
                    continue;
                }
                if (ack.containsKey("expected")) {
                    // 设备端乱序/缺片：跳到设备期望的分片继续发
                    int exp = toIntSafe(ack.get("expected"), i);
                    log.info("[OTA-E2E] out_of_order taskId={} sent={} expected={}", taskId, i, exp);
                    next = Math.max(0, Math.min(exp, total - 1));
                    acked = true;
                    break;
                }
                if (ack.containsKey("confirmedChunk")) {
                    int c = toIntSafe(ack.get("confirmedChunk"), i);
                    log.info("[OTA-E2E] resume taskId={} confirmedChunk={}", taskId, c);
                    next = Math.max(0, Math.min(c, total));
                    acked = true;
                    break;
                }
                Object okObj = ack.get("ok");
                boolean ok = !(Boolean.FALSE.equals(okObj) || "false".equalsIgnoreCase(String.valueOf(okObj)));
                String reason = ack.get("reason") == null ? null : String.valueOf(ack.get("reason"));
                if (!ok && "CHECKSUM_MISMATCH".equalsIgnoreCase(reason)) {
                    failTask(taskId, "CHECKSUM_MISMATCH");
                    return;
                }
                if (!ok) {
                    attempt++;
                    if (attempt > CHUNK_MAX_RETRY) {
                        failTask(taskId, "CHUNK_NACK index=" + i + " reason=" + reason);
                        return;
                    }
                    continue;
                }
                acked = true;
                next = i + 1;
            }
            if (next > i) {
                int confirmed = Math.min(next, total);
                taskMapper.update(null, new UpdateWrapper<OtaTask>().eq("id", t.id).set("confirmed_chunk", confirmed).set("updated_at", LocalDateTime.now()));
                setProgress(taskId, confirmed, total, "running", null);
                OtaTask cur = findByTaskId(taskId);
                if (cur != null) {
                    pushProgress(cur, d.ownerOpenid, total, "running", confirmed, d.sn);
                }
                if (confirmed % 20 == 0 || confirmed == total) {
                    log.info("[OTA-E2E] progress taskId={} confirmed={}/{}", taskId, confirmed, total);
                }
            }
            i = next;
        }
        // 全部分片确认 → 下发校验指令，等设备上报 success/rollback
        Map<String, Object> verify = new LinkedHashMap<>();
        verify.put("taskId", taskId);
        verify.put("ver", v.ver);
        verify.put("sha256", v.sha256);
        verify.put("total", total);
        mqttProvider.getObject().publish("iot/dev/" + d.sn + "/down/ota_verify", toJson(verify));
        setProgress(taskId, total, total, "verifying", null);
        OtaTask cur = findByTaskId(taskId);
        if (cur != null) {
            pushProgress(cur, d.ownerOpenid, total, "verifying", total, d.sn);
        }
        log.info("[OTA-E2E] verify_sent taskId={} ver={} sha256={}", taskId, v.ver, v.sha256);
    }

    private void failTask(String taskId, String reason) {
        OtaTask t = findByTaskId(taskId);
        if (t == null) {
            return;
        }
        String errorMsg = reason != null && reason.startsWith("CHECKSUM_MISMATCH") ? "CHECKSUM_MISMATCH" : (reason == null ? "OTA_FAILED" : reason);
        if (errorMsg.length() > 120) {
            errorMsg = errorMsg.substring(0, 120);
        }
        int rows = taskMapper.update(null, new UpdateWrapper<OtaTask>().eq("id", t.id).in("status", "pending", "running")
                .set("status", "rollback").set("error_msg", errorMsg).set("updated_at", LocalDateTime.now()));
        Device d = deviceMapper.selectById(t.deviceId);
        OtaVersion v = versionMapper.selectById(t.versionId);
        int total = v == null ? 0 : v.chunkTotal;
        if (rows > 0) {
            // 回滚：设备固件版本保持旧值（fromVer），不更新 device.firmware_ver
            if (d != null) {
                Map<String, Object> rollback = new LinkedHashMap<>();
                rollback.put("taskId", taskId);
                rollback.put("toVer", t.fromVer);
                rollback.put("reason", errorMsg);
                mqttProvider.getObject().publish("iot/dev/" + d.sn + "/down/ota_rollback", toJson(rollback));
                deviceService.insertLog(d.id, "ERROR", "OTA_ROLLBACK", "taskId=" + taskId + " reason=" + errorMsg);
                pushProgress(findByTaskId(taskId), d.ownerOpenid, total, "rollback", t.confirmedChunk, d.sn);
                log.warn("[OTA-E2E] rollback taskId={} sn={} reason={} keepVer={}", taskId, d.sn, errorMsg, t.fromVer);
            }
            releaseLock(taskId, t.deviceId);
        }
    }

    // ------------------------------------------------------------------ 设备上行 ota_ack

    public void onOtaAck(String sn, Map<String, Object> body) {
        if (body == null || body.get("taskId") == null) {
            return;
        }
        String taskId = String.valueOf(body.get("taskId"));
        if (body.containsKey("index")) {
            int index = toIntSafe(body.get("index"), -1);
            CompletableFuture<Map<String, Object>> f = ackWaiters.get(waiterKey(taskId, index));
            if (f != null) {
                f.complete(body);
                return;
            }
        }
        String reason = body.get("reason") == null ? null : String.valueOf(body.get("reason"));
        if ("CHECKSUM_MISMATCH".equalsIgnoreCase(reason)) {
            failTask(taskId, "CHECKSUM_MISMATCH");
            return;
        }
        if (body.containsKey("confirmedChunk")) {
            // 断线重连后设备上报已确认分片，唤醒任意在等的分片等待者按 confirmed 续传
            for (Map.Entry<String, CompletableFuture<Map<String, Object>>> e : ackWaiters.entrySet()) {
                if (e.getKey().startsWith(taskId + "#")) {
                    e.getValue().complete(body);
                    return;
                }
            }
        }
        log.info("[OTA-E2E] ota_ack sn={} body={}", sn, body);
    }

    // ------------------------------------------------------------------ 看门狗 / 工具

    /** 看门狗：每 120s 给进行中任务的防重锁续期 300s（P1-1）。 */
    @Scheduled(fixedDelay = 120000, initialDelay = 120000)
    public void renewLocks() {
        for (Map.Entry<String, Long> e : activeLocks.entrySet()) {
            String taskId = e.getKey();
            Long deviceId = e.getValue();
            try {
                String key = LOCK_KEY + deviceId;
                if (taskId.equals(redis.opsForValue().get(key))) {
                    redis.expire(key, Duration.ofSeconds(LOCK_TTL_SECONDS));
                } else {
                    activeLocks.remove(taskId);
                }
            } catch (Exception ex) {
                log.warn("renew ota lock failed taskId={}: {}", taskId, ex.getMessage());
            }
        }
    }

    private void releaseLock(String taskId, Long deviceId) {
        activeLocks.remove(taskId);
        try {
            if (taskId.equals(redis.opsForValue().get(LOCK_KEY + deviceId))) {
                redis.delete(LOCK_KEY + deviceId);
            }
        } catch (Exception ignore) {
        }
    }

    private void setProgress(String taskId, int confirmed, int total, String status, String errorMsg) {
        try {
            String key = PROGRESS_KEY + taskId;
            Map<String, String> m = new LinkedHashMap<>();
            m.put("confirmed", String.valueOf(confirmed));
            m.put("total", String.valueOf(total));
            m.put("status", status);
            if (errorMsg != null) {
                m.put("errorMsg", errorMsg);
            }
            redis.opsForHash().putAll(key, m);
            redis.expire(key, Duration.ofHours(1));
        } catch (Exception e) {
            log.warn("set ota progress failed: {}", e.getMessage());
        }
    }

    private void pushProgress(OtaTask t, String openid, int total, String status, int confirmed, String sn) {
        if (t == null) {
            return;
        }
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("taskId", t.taskId);
        data.put("sn", sn);
        data.put("status", status);
        data.put("confirmed", confirmed);
        data.put("total", total);
        data.put("percent", total <= 0 ? 0 : Math.min(100, (int) Math.round(confirmed * 100.0 / total)));
        if (t.errorMsg != null) {
            data.put("errorMsg", t.errorMsg);
        }
        Map<String, Object> frame = new LinkedHashMap<>();
        frame.put("type", "ota_progress");
        frame.put("data", data);
        wsProvider.getObject().pushToOpenid(openid, frame);
    }

    private Map<String, Object> taskView(OtaTask t, String sn) {
        OtaVersion v = versionMapper.selectById(t.versionId);
        int total = v == null ? 0 : v.chunkTotal;
        int confirmed = t.confirmedChunk == null ? 0 : t.confirmedChunk;
        try {
            Map<Object, Object> p = redis.opsForHash().entries(PROGRESS_KEY + t.taskId);
            if (!p.isEmpty() && "running".equals(t.status)) {
                confirmed = toIntSafe(p.get("confirmed"), confirmed);
            }
        } catch (Exception ignore) {
        }
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("taskId", t.taskId);
        m.put("sn", sn);
        m.put("deviceId", t.deviceId);
        m.put("ver", v == null ? null : v.ver);
        m.put("fromVer", t.fromVer);
        m.put("status", t.status);
        m.put("confirmedChunk", confirmed);
        m.put("totalChunk", total);
        m.put("percent", total <= 0 ? 0 : Math.min(100, (int) Math.round(confirmed * 100.0 / total)));
        m.put("errorMsg", t.errorMsg);
        m.put("createdAt", t.createdAt);
        m.put("updatedAt", t.updatedAt);
        return m;
    }

    private Map<String, Object> versionView(OtaVersion v, int packageSize) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", v.id);
        m.put("ver", v.ver);
        m.put("sha256", v.sha256);
        m.put("packageSize", packageSize);
        m.put("chunkSize", v.chunkSize);
        m.put("chunkTotal", v.chunkTotal);
        m.put("grayList", parseJsonOrNull(v.grayList));
        m.put("releaseNote", v.releaseNote);
        m.put("status", v.status);
        m.put("createdAt", v.createdAt);
        return m;
    }

    private OtaTask findByTaskId(String taskId) {
        if (taskId == null) {
            return null;
        }
        return taskMapper.selectOne(new QueryWrapper<OtaTask>().eq("task_id", taskId).last("limit 1"));
    }

    private long fileSize(String relPath) {
        try {
            String name = relPath.substring(relPath.lastIndexOf('/') + 1);
            Path p = firmwareDir.resolve(name);
            return Files.exists(p) ? Files.size(p) : 0;
        } catch (Exception e) {
            return 0;
        }
    }

    private static String normalizeGrayList(String grayList) {
        if (grayList == null || grayList.isBlank()) {
            return null;
        }
        String s = grayList.trim();
        if (s.startsWith("[")) {
            try {
                List<?> l = new tools.jackson.databind.ObjectMapper().readValue(s, List.class);
                return l.isEmpty() ? null : s;
            } catch (Exception e) {
                throw new BizException(ErrorCode.INVALID_PARAM, "grayList 需为 JSON 数组或英文逗号分隔的 sn");
            }
        }
        StringBuilder sb = new StringBuilder("[");
        for (String p : s.split(",")) {
            String sn = p.trim();
            if (!sn.isEmpty()) {
                if (!sn.matches("^[A-Za-z0-9_-]{1,32}$")) {
                    throw new BizException(ErrorCode.INVALID_PARAM, "grayList 含非法 sn：" + sn);
                }
                if (sb.length() > 1) {
                    sb.append(',');
                }
                sb.append('"').append(sn).append('"');
            }
        }
        sb.append(']');
        return sb.length() <= 2 ? null : sb.toString();
    }

    private boolean grayContains(String grayJson, String sn) {
        List<?> l = (List<?>) parseJsonOrNull(grayJson);
        if (l == null || l.isEmpty()) {
            return true; // 灰度名单为空 = 全量
        }
        return l.contains(sn);
    }

    private int grayCount(String grayJson) {
        Object o = parseJsonOrNull(grayJson);
        return o instanceof List<?> l ? l.size() : 0;
    }

    private Object parseJsonOrNull(String json) {
        if (json == null || json.isBlank()) {
            return null;
        }
        try {
            return om.readValue(json, new TypeReference<Object>() {
            });
        } catch (Exception e) {
            return json;
        }
    }

    private String toJson(Object o) {
        try {
            return om.writeValueAsString(o);
        } catch (Exception e) {
            return "{}";
        }
    }

    private static String waiterKey(String taskId, int index) {
        return taskId + "#" + index;
    }

    private static int toIntSafe(Object o, int def) {
        if (o instanceof Number n) {
            return n.intValue();
        }
        try {
            return Integer.parseInt(String.valueOf(o).trim());
        } catch (Exception e) {
            return def;
        }
    }
}