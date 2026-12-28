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
import com.iot.devicebridge.entity.DeviceCredential;
import com.iot.devicebridge.entity.DeviceLog;
import com.iot.devicebridge.entity.StateEvent;
import com.iot.devicebridge.mapper.DeviceCredentialMapper;
import com.iot.devicebridge.mapper.DeviceLogMapper;
import com.iot.devicebridge.mapper.DeviceMapper;
import com.iot.devicebridge.mapper.StateEventMapper;
import com.iot.devicebridge.mqtt.MqttGateway;
import com.iot.devicebridge.util.CryptoUtil;
import com.iot.devicebridge.ws.DeviceWebSocketHandler;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Duration;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

/**
 * 设备域服务：登录后设备列表/详情/快照/日志、凭证签发、配网、MQTT 上行事件入库与 WS 状态推送。
 * Redis 键：iot:device:online:{sn}(30s)、iot:device:seq:{sn}、iot:provision:{sn}(30s Hash)、
 * iot:device:nonce:{sn}:{nonce}(10min 重放去重)、iot:provision:await:{sn}(60s 等待上线标记，用于 30s 超时判 2003)。
 */
@Service
public class DeviceService {
    private static final Logger log = LoggerFactory.getLogger(DeviceService.class);
    public static final String ONLINE_KEY = "iot:device:online:";
    public static final String SEQ_KEY = "iot:device:seq:";
    public static final String PROVISION_KEY = "iot:provision:";
    public static final long ONLINE_TTL_SECONDS = 30;
    public static final long PROVISION_TTL_SECONDS = 30;
    public static final String NONCE_KEY = "iot:device:nonce:";
    public static final long NONCE_TTL_SECONDS = 600;
    public static final String PROVISION_AWAIT_KEY = "iot:provision:await:";
    public static final long PROVISION_AWAIT_TTL_SECONDS = 60;

    private final ScheduledExecutorService provisionTimer = Executors.newSingleThreadScheduledExecutor(r -> {
        Thread t = new Thread(r, "provision-timeout");
        t.setDaemon(true);
        return t;
    });
    private final DeviceMapper deviceMapper;
    private final DeviceCredentialMapper credentialMapper;
    private final StateEventMapper stateEventMapper;
    private final DeviceLogMapper deviceLogMapper;
    private final StringRedisTemplate redis;
    private final ObjectProvider<DeviceWebSocketHandler> wsProvider;
    private final ObjectProvider<MqttGateway> mqttProvider;
    private final ObjectMapper om = new ObjectMapper();

    public DeviceService(DeviceMapper deviceMapper, DeviceCredentialMapper credentialMapper,
                         StateEventMapper stateEventMapper, DeviceLogMapper deviceLogMapper,
                         StringRedisTemplate redis, ObjectProvider<DeviceWebSocketHandler> wsProvider,
                         ObjectProvider<MqttGateway> mqttProvider) {
        this.deviceMapper = deviceMapper;
        this.credentialMapper = credentialMapper;
        this.stateEventMapper = stateEventMapper;
        this.deviceLogMapper = deviceLogMapper;
        this.redis = redis;
        this.wsProvider = wsProvider;
        this.mqttProvider = mqttProvider;
    }

    // ------------------------------------------------------------------ 查询

    public Device getBySn(String sn) {
        if (sn == null || sn.isBlank()) {
            return null;
        }
        return deviceMapper.selectOne(new QueryWrapper<Device>().eq("sn", sn).last("limit 1"));
    }

    public Device requireOwned(String sn, String openid) {
        Device d = getBySn(sn);
        if (d == null) {
            throw new BizException(ErrorCode.NOT_FOUND, "设备不存在");
        }
        if (openid == null || !openid.equals(d.ownerOpenid)) {
            throw new BizException(ErrorCode.FORBIDDEN, "无权访问该设备");
        }
        return d;
    }

    public Device requireById(Long deviceId, String openid) {
        return requireById(deviceId, openid, false);
    }

    /** system=true 表示内部任务（指令超时/死信处理）调用，不做归属校验。 */
    public Device requireById(Long deviceId, String openid, boolean system) {
        Device d = deviceMapper.selectById(deviceId);
        if (d == null) {
            throw new BizException(ErrorCode.NOT_FOUND, "设备不存在");
        }
        if (!system && (openid == null || !openid.equals(d.ownerOpenid))) {
            throw new BizException(ErrorCode.FORBIDDEN, "无权访问该设备");
        }
        return d;
    }

    public boolean isOnline(String sn) {
        return Boolean.TRUE.equals(redis.hasKey(ONLINE_KEY + sn));
    }

    public Map<String, Object> list(String openid, Boolean onlineFilter, int page, int size) {
        PageData.checkPage(page, size);
        // I-01 返工：online 是 Redis 实时态，无法在 SQL 分页里过滤；改为先按归属全量取、按 online 过滤后再内存切页，
        // 保证 total 是「过滤后的总数」且 items 不会少于 size（设备量为单用户个位数，全量取无性能压力）。
        List<Device> all = deviceMapper.selectList(new QueryWrapper<Device>().eq("owner_openid", openid).orderByDesc("id"));
        List<Map<String, Object>> filtered = new ArrayList<>();
        for (Device d : all) {
            Map<String, Object> v = deviceView(d);
            if (onlineFilter != null && onlineFilter != Boolean.TRUE.equals(v.get("online"))) {
                continue;
            }
            filtered.add(v);
        }
        int total = filtered.size();
        int from = (page - 1) * size;
        List<Map<String, Object>> items = from >= total ? new ArrayList<>() : new ArrayList<>(filtered.subList(from, Math.min(total, from + size)));
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("items", items);
        out.put("total", total);
        out.put("page", page);
        out.put("size", size);
        return out;
    }

    public Map<String, Object> detail(String sn, String openid) {
        Device d = requireOwned(sn, openid);
        Map<String, Object> v = deviceView(d);
        StateEvent latest = latestState(d.id);
        if (latest != null) {
            v.put("state", parseJson(latest.payload));
            v.put("stateSeq", latest.seq);
            v.put("stateTime", latest.ts);
        } else {
            v.put("state", null);
            v.put("stateSeq", 0);
        }
        return v;
    }

    public Map<String, Object> snapshot(String sn, String openid) {
        Device d = requireOwned(sn, openid);
        Map<String, Object> v = deviceView(d);
        StateEvent latest = latestState(d.id);
        v.put("seq", latest == null ? 0 : latest.seq);
        v.put("state", latest == null ? null : parseJson(latest.payload));
        v.put("stateTime", latest == null ? null : latest.ts);
        long maxSeq = maxSeq(d.id);
        v.put("serverSeq", maxSeq);
        return v;
    }

    public Map<String, Object> logs(String sn, String openid, String level, int page, int size) {
        PageData.checkPage(page, size);
        Device d = requireOwned(sn, openid);
        QueryWrapper<DeviceLog> qw = new QueryWrapper<DeviceLog>().eq("device_id", d.id).orderByDesc("id");
        if (level != null && !level.isBlank()) {
            qw.eq("level", level.toUpperCase());
        }
        Page<DeviceLog> p = deviceLogMapper.selectPage(new Page<>(page, size), qw);
        return new LinkedHashMap<>(Map.of("items", (Object) p.getRecords(), "total", p.getTotal(), "page", page, "size", size));
    }

    // ------------------------------------------------------------------ 凭证与配网

    public Map<String, Object> issueCredential(String sn, String openid) {
        Device d = requireOwned(sn, openid);
        String secret = CryptoUtil.randomHex(24);
        DeviceCredential c = new DeviceCredential();
        c.deviceId = d.id;
        c.secretHash = CryptoUtil.sha256Hex(secret);
        c.issuedAt = LocalDateTime.now();
        c.status = "active";
        c.createdAt = LocalDateTime.now();
        c.updatedAt = LocalDateTime.now();
        credentialMapper.insert(c);
        // 新凭证生效，旧凭证置为 revoked（一设备同一时刻仅一把有效凭据）
        credentialMapper.update(null, new UpdateWrapper<DeviceCredential>()
                .eq("device_id", d.id).ne("id", c.id).eq("status", "active").set("status", "revoked"));
        insertLog(d.id, "INFO", "CRED_ISSUE", "credentialId=" + c.id);
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("credentialId", c.id);
        data.put("deviceId", sn);
        data.put("secret", secret);
        data.put("algorithm", "HMAC-SHA256");
        data.put("signRule", "X-Sign = HMAC-SHA256(key, X-Device-Id + X-Timestamp + X-Nonce)，key = SHA-256_HEX(secret)");
        data.put("issuedAt", c.issuedAt);
        data.put("expireAt", null);
        return data;
    }

    /**
     * 设备配网：校验设备签名（X-Device-Id/X-Timestamp/X-Nonce/X-Sign，时间窗 ±5 分钟）→ 置配网会话 30s → 下发 down/provision。
     * 说明：DB 只存 secret_hash；HMAC 校验 key 取 secret_hash（设备端用 SHA-256_HEX(secret) 同法计算），不落明文。
     */
    public Map<String, Object> provision(Map<String, String> headers, String bodySn) {
        String deviceId = headers.get("x-device-id");
        String ts = headers.get("x-timestamp");
        String nonce = headers.get("x-nonce");
        String sign = headers.get("x-sign");
        if (isBlank(deviceId) || isBlank(ts) || isBlank(nonce) || isBlank(sign)) {
            throw new BizException(ErrorCode.DEVICE_CRED_INVALID, "缺少设备签名头 X-Device-Id/X-Timestamp/X-Nonce/X-Sign");
        }
        if (deviceId.length() > 64 || nonce.length() > 64) {
            throw new BizException(ErrorCode.DEVICE_CRED_INVALID, "签名头过长");
        }
        long tsVal;
        try {
            tsVal = Long.parseLong(ts.trim());
        } catch (NumberFormatException e) {
            throw new BizException(ErrorCode.DEVICE_CRED_INVALID, "X-Timestamp 非法");
        }
        if (Math.abs(System.currentTimeMillis() - tsVal) > 5 * 60 * 1000L) {
            throw new BizException(ErrorCode.DEVICE_CRED_INVALID, "签名时间戳超出 ±5 分钟窗口");
        }
        Device d = getBySn(deviceId);
        if (d == null || (bodySn != null && !bodySn.isBlank() && !bodySn.equals(deviceId))) {
            throw new BizException(ErrorCode.NOT_FOUND, "设备不存在");
        }
        DeviceCredential cred = credentialMapper.selectOne(new QueryWrapper<DeviceCredential>()
                .eq("device_id", d.id).eq("status", "active").orderByDesc("id").last("limit 1"));
        if (cred == null) {
            throw new BizException(ErrorCode.DEVICE_CRED_INVALID, "设备凭证不存在或已吊销");
        }
        String expected = CryptoUtil.hmacSha256Hex(cred.secretHash, deviceId + ts.trim() + nonce);
        if (!MessageDigest.isEqual(expected.getBytes(StandardCharsets.UTF_8), sign.trim().toLowerCase().getBytes(StandardCharsets.UTF_8))) {
            throw new BizException(ErrorCode.DEVICE_CRED_INVALID, "设备签名校验失败");
        }
        // I-05 返工（D-45）：nonce 重放保护——验签通过后再登记，同一 (sn, nonce) 10 分钟内只放行一次，重放拒绝并 WARN。
        String nonceKey = NONCE_KEY + deviceId + ":" + nonce;
        Boolean firstUse;
        try {
            firstUse = redis.opsForValue().setIfAbsent(nonceKey, "1", Duration.ofSeconds(NONCE_TTL_SECONDS));
        } catch (Exception e) {
            log.warn("nonce replay check unavailable (redis): {}", e.getMessage());
            firstUse = Boolean.TRUE;
        }
        if (Boolean.FALSE.equals(firstUse)) {
            log.warn("PROVISION_REPLAY rejected sn={} nonce={} code=2002", deviceId, nonce);
            insertLog(d.id, "WARN", "PROVISION_REPLAY", "nonce 重放被拒 code=2002 nonce=" + nonce);
            throw new BizException(ErrorCode.DEVICE_CRED_INVALID, "nonce 已使用，疑似重放请求，已拒绝");
        }
        long now = System.currentTimeMillis();
        long expireAt = now + PROVISION_TTL_SECONDS * 1000L;
        String key = PROVISION_KEY + deviceId;
        // I-05 返工（D-17）：同一设备 30s 会话窗内重复提交（新 nonce）→ 复用 PENDING 会话，不重复下发 down/provision。
        Map<Object, Object> existing = redis.opsForHash().entries(key);
        if (!existing.isEmpty() && "PENDING".equals(String.valueOf(existing.get("state")))) {
            long exp = 0L;
            try {
                exp = Long.parseLong(String.valueOf(existing.get("expireAt")));
            } catch (Exception ignore) {
            }
            if (exp > now) {
                int retry = 0;
                try {
                    retry = Integer.parseInt(String.valueOf(existing.get("retry")));
                } catch (Exception ignore) {
                }
                retry += 1;
                redis.opsForHash().put(key, "retry", String.valueOf(retry));
                redis.opsForHash().put(key, "nonce", nonce);
                redis.expire(key, Duration.ofSeconds(Math.max(1L, (exp - now + 999L) / 1000L)));
                insertLog(d.id, "INFO", "PROVISION", "重复提交复用会话 retry=" + retry + " nonce=" + nonce);
                Map<String, Object> data = new LinkedHashMap<>();
                data.put("sn", deviceId);
                data.put("state", "PENDING");
                data.put("reused", true);
                data.put("retry", retry);
                data.put("expireSeconds", PROVISION_TTL_SECONDS);
                data.put("expireAt", exp);
                data.put("mqttSent", false);
                return data;
            }
        }
        Map<String, String> session = new HashMap<>();
        session.put("state", "PENDING");
        session.put("nonce", nonce);
        session.put("retry", "0");
        session.put("expireAt", String.valueOf(expireAt));
        redis.opsForHash().putAll(key, session);
        redis.expire(key, Duration.ofSeconds(PROVISION_TTL_SECONDS));
        // I-05 返工（D-17/D-18）：等待上线标记 + 30s 定时检查；30s 未收到 up/online → 会话置 TIMEOUT 并写 PROVISION_TIMEOUT(code=2003) 日志。
        try {
            redis.opsForValue().set(PROVISION_AWAIT_KEY + deviceId, nonce, Duration.ofSeconds(PROVISION_AWAIT_TTL_SECONDS));
        } catch (Exception e) {
            log.warn("set provision await mark failed: {}", e.getMessage());
        }
        scheduleProvisionTimeout(deviceId);
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("sn", deviceId);
        payload.put("nonce", nonce);
        payload.put("ts", System.currentTimeMillis());
        boolean sent = mqttProvider.getObject().publish("iot/dev/" + deviceId + "/down/provision", toJson(payload));
        insertLog(d.id, sent ? "INFO" : "WARN", "PROVISION", "nonce=" + nonce + " mqttSent=" + sent);
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("sn", deviceId);
        data.put("state", "PENDING");
        data.put("expireSeconds", PROVISION_TTL_SECONDS);
        data.put("expireAt", expireAt);
        data.put("mqttSent", sent);
        return data;
    }

    /** I-05 返工（D-17/D-18）：30s 后仍未收到 up/online → 判定配网超时 2003（会话置 TIMEOUT + WARN 日志）。 */
    private void scheduleProvisionTimeout(String sn) {
        try {
            provisionTimer.schedule(() -> markProvisionTimeout(sn), PROVISION_TTL_SECONDS, TimeUnit.SECONDS);
        } catch (Exception e) {
            log.warn("schedule provision timeout failed sn={}: {}", sn, e.getMessage());
        }
    }

    private void markProvisionTimeout(String sn) {
        try {
            String awaitKey = PROVISION_AWAIT_KEY + sn;
            if (!Boolean.TRUE.equals(redis.hasKey(awaitKey))) {
                return; // 已上线（SUCCESS 时已删标记）或已被超时检查处理
            }
            redis.delete(awaitKey);
            String key = PROVISION_KEY + sn;
            Map<Object, Object> h = redis.opsForHash().entries(key);
            String state = String.valueOf(h.get("state"));
            if ("SUCCESS".equals(state)) {
                return;
            }
            if (!h.isEmpty() && "PENDING".equals(state)) {
                redis.opsForHash().put(key, "state", "TIMEOUT");
                redis.expire(key, Duration.ofSeconds(300));
            }
            Device d = getBySn(sn);
            if (d != null) {
                insertLog(d.id, "WARN", "PROVISION_TIMEOUT", "code=2003 30s 内未收到 up/online");
            }
            log.warn("PROVISION_TIMEOUT code=2003 sn={} 30s 内未收到 up/online", sn);
        } catch (Exception e) {
            log.warn("provision timeout check failed sn={}: {}", sn, e.getMessage());
        }
    }

    public Map<String, Object> provisionStatus(String sn, String openid) {
        requireOwned(sn, openid);
        Map<Object, Object> h = redis.opsForHash().entries(PROVISION_KEY + sn);
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("sn", sn);
        data.put("state", h.getOrDefault("state", "NONE"));
        data.put("expireAt", h.get("expireAt"));
        return data;
    }

    // ------------------------------------------------------------------ MQTT 上行

    public void onOnline(String sn, Map<String, Object> body) {
        Device d = getBySn(sn);
        if (d == null) {
            log.warn("online from unknown device sn={}", sn);
            return;
        }
        redis.opsForValue().set(ONLINE_KEY + sn, "1", Duration.ofSeconds(ONLINE_TTL_SECONDS));
        LocalDateTime now = LocalDateTime.now();
        UpdateWrapper<Device> uw = new UpdateWrapper<Device>().eq("id", d.id).set("online", 1).set("last_seen", now).set("updated_at", now);
        applyTelemetry(uw, body);
        deviceMapper.update(null, uw);
        long seq = nextSeq(sn, d.id);
        String payload = toJson(body);
        saveStateEvent(d.id, "ONLINE", payload, seq, now);
        insertLog(d.id, "INFO", "ONLINE", "seq=" + seq);
        String pKey = PROVISION_KEY + sn;
        Map<Object, Object> prov = redis.opsForHash().entries(pKey);
        if (!prov.isEmpty()) {
            redis.opsForHash().put(pKey, "state", "SUCCESS");
            insertLog(d.id, "INFO", "PROVISION", "state=SUCCESS");
        }
        // 设备已上线：撤掉「等待上线」标记，30s 超时检查不再判 2003（I-05 返工）
        try {
            redis.delete(PROVISION_AWAIT_KEY + sn);
        } catch (Exception ignore) {
        }
        pushState(d.ownerOpenid, sn, true, "ONLINE", seq, parseJson(payload), now);
    }

    /** I-02 返工（D-33）：素材指令 ACK 成功后才更新设备当前素材（由 CommandService.onCmdAck 调用）。 */
    public void updateCurrentAsset(Long deviceId, Long assetId) {
        deviceMapper.update(null, new UpdateWrapper<Device>().eq("id", deviceId)
                .set("current_asset_id", assetId).set("updated_at", LocalDateTime.now()));
    }

    public void onHeartbeat(String sn, Map<String, Object> body) {
        Device d = getBySn(sn);
        if (d == null) {
            return;
        }
        redis.opsForValue().set(ONLINE_KEY + sn, "1", Duration.ofSeconds(ONLINE_TTL_SECONDS));
        LocalDateTime now = LocalDateTime.now();
        UpdateWrapper<Device> uw = new UpdateWrapper<Device>().eq("id", d.id).set("last_seen", now);
        if (!Integer.valueOf(1).equals(d.online)) {
            uw.set("online", 1);
        }
        applyTelemetry(uw, body);
        deviceMapper.update(null, uw);
        if (!Integer.valueOf(1).equals(d.online)) {
            long seq = nextSeq(sn, d.id);
            saveStateEvent(d.id, "ONLINE", toJson(body), seq, now);
            pushState(d.ownerOpenid, sn, true, "ONLINE", seq, body, now);
            insertLog(d.id, "INFO", "ONLINE", "由心跳恢复在线 seq=" + seq);
        }
    }

    public void onState(String sn, Map<String, Object> body) {
        Device d = getBySn(sn);
        if (d == null) {
            return;
        }
        LocalDateTime now = LocalDateTime.now();
        long seq = nextSeq(sn, d.id);
        String payload = toJson(body);
        saveStateEvent(d.id, "STATE", payload, seq, now);
        redis.opsForValue().set(ONLINE_KEY + sn, "1", Duration.ofSeconds(ONLINE_TTL_SECONDS));
        pushState(d.ownerOpenid, sn, true, "STATE", seq, body, now);
        insertLog(d.id, "INFO", "STATE", "seq=" + seq);
    }

    // ------------------------------------------------------------------ 定时清理离线

    @Scheduled(fixedDelay = 5000, initialDelay = 10000)
    public void sweepOffline() {
        List<Device> onlineList = deviceMapper.selectList(new QueryWrapper<Device>().eq("online", 1));
        for (Device d : onlineList) {
            if (!isOnline(d.sn)) {
                LocalDateTime now = LocalDateTime.now();
                deviceMapper.update(null, new UpdateWrapper<Device>().eq("id", d.id).set("online", 0).set("updated_at", now));
                long seq = nextSeq(d.sn, d.id);
                saveStateEvent(d.id, "OFFLINE", "{}", seq, now);
                insertLog(d.id, "WARN", "OFFLINE", "30s 无心跳，置为离线 seq=" + seq);
                pushState(d.ownerOpenid, d.sn, false, "OFFLINE", seq, Map.of(), now);
            }
        }
    }

    // ------------------------------------------------------------------ WS 快照

    public Map<String, Object> buildSnapshotFrame(String openid) {
        Map<String, Object> frame = new LinkedHashMap<>();
        frame.put("type", "state");
        if (openid == null) {
            frame.put("data", Map.of("snapshot", true, "devices", List.of()));
            return frame;
        }
        List<Device> list = deviceMapper.selectList(new QueryWrapper<Device>().eq("owner_openid", openid).orderByAsc("id"));
        List<Map<String, Object>> devices = new ArrayList<>();
        for (Device d : list) {
            Map<String, Object> v = deviceView(d);
            StateEvent latest = latestState(d.id);
            v.put("seq", latest == null ? 0 : latest.seq);
            v.put("state", latest == null ? null : parseJson(latest.payload));
            devices.add(v);
        }
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("snapshot", true);
        data.put("devices", devices);
        frame.put("data", data);
        return frame;
    }

    // ------------------------------------------------------------------ 内部工具

    private void pushState(String openid, String sn, boolean online, String event, long seq, Object payload, LocalDateTime ts) {
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("sn", sn);
        data.put("online", online);
        data.put("event", event);
        data.put("seq", seq);
        data.put("state", payload);
        data.put("time", ts.toString());
        Map<String, Object> frame = new LinkedHashMap<>();
        frame.put("type", "state");
        frame.put("data", data);
        wsProvider.getObject().pushToOpenid(openid, frame);
    }

    private Map<String, Object> deviceView(Device d) {
        Map<String, Object> v = new LinkedHashMap<>();
        v.put("sn", d.sn);
        v.put("model", d.model);
        v.put("firmwareVer", d.firmwareVer);
        v.put("online", isOnline(d.sn));
        v.put("signal", d.signalStrength);
        v.put("battery", d.battery);
        v.put("currentAssetId", d.currentAssetId);
        v.put("lastSeen", d.lastSeen);
        v.put("updatedAt", d.updatedAt);
        return v;
    }

    private void applyTelemetry(UpdateWrapper<Device> uw, Map<String, Object> body) {
        if (body == null) {
            return;
        }
        Integer signal = asInt(body.get("signal"));
        if (signal != null && signal >= 0 && signal <= 100) {
            uw.set("signal_strength", signal);
        }
        Integer battery = asInt(body.get("battery"));
        if (battery != null && battery >= 0 && battery <= 100) {
            uw.set("battery", battery);
        }
    }

    private static Integer asInt(Object o) {
        if (o instanceof Number n) {
            return n.intValue();
        }
        if (o instanceof String s) {
            try {
                return Integer.parseInt(s.trim());
            } catch (NumberFormatException ignore) {
            }
        }
        return null;
    }

    private StateEvent latestState(Long deviceId) {
        return stateEventMapper.selectOne(new QueryWrapper<StateEvent>().eq("device_id", deviceId).orderByDesc("id").last("limit 1"));
    }

    private long maxSeq(Long deviceId) {
        StateEvent last = latestState(deviceId);
        return last == null ? 0 : last.seq;
    }

    private long nextSeq(String sn, Long deviceId) {
        try {
            Long v = redis.opsForValue().increment(SEQ_KEY + sn);
            if (v != null && v > 0) {
                return v;
            }
        } catch (Exception e) {
            log.warn("redis incr seq failed: {}", e.getMessage());
        }
        return maxSeq(deviceId) + 1;
    }

    public void saveStateEvent(Long deviceId, String event, String payload, long seq, LocalDateTime ts) {
        StateEvent e = new StateEvent();
        e.deviceId = deviceId;
        e.event = event;
        e.payload = payload;
        e.seq = seq;
        e.ts = ts;
        e.createdAt = ts;
        try {
            stateEventMapper.insert(e);
        } catch (Exception ex) {
            // 唯一键 uk_state_dev_seq 冲突（并发/重启后 Redis 序号落后）时按 DB 最大值重试一次
            long retry = maxSeq(deviceId) + 1;
            e.seq = retry;
            stateEventMapper.insert(e);
            redis.opsForValue().set(SEQ_KEY + deviceId, String.valueOf(retry));
        }
    }

    public void insertLog(Long deviceId, String level, String event, String detail) {
        try {
            DeviceLog l = new DeviceLog();
            l.deviceId = deviceId;
            l.level = level;
            l.event = event;
            l.detail = detail == null ? null : (detail.length() > 500 ? detail.substring(0, 500) : detail);
            l.createdAt = LocalDateTime.now();
            deviceLogMapper.insert(l);
        } catch (Exception e) {
            log.warn("insert device_log failed: {}", e.getMessage());
        }
    }

    public String toJson(Object o) {
        try {
            return om.writeValueAsString(o);
        } catch (Exception e) {
            return "{}";
        }
    }

    public Object parseJson(String json) {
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

    private static boolean isBlank(String s) {
        return s == null || s.isBlank();
    }
}