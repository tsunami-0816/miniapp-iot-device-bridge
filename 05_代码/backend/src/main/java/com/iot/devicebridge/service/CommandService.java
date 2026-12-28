package com.iot.devicebridge.service;

import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.UpdateWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.ObjectMapper;
import com.iot.devicebridge.common.BizException;
import com.iot.devicebridge.common.ErrorCode;
import com.iot.devicebridge.common.PageData;
import com.iot.devicebridge.entity.CmdLog;
import com.iot.devicebridge.entity.Device;
import com.iot.devicebridge.mapper.CmdLogMapper;
import com.iot.devicebridge.mqtt.MqttGateway;
import com.iot.devicebridge.ws.DeviceWebSocketHandler;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

/**
 * 指令域服务：参数/素材/OTA 指令下发（messageId 幂等）、MQTT 下发、ACK 5s 超时重发 ≤3 次→timeout→RabbitMQ 重试队列。
 * Redis 键：iot:cmd:idem:{messageId}（24h，DB 为最终幂等依据，Redis 仅加速）。
 */
@Service
public class CommandService {
    private static final Logger log = LoggerFactory.getLogger(CommandService.class);
    public static final String IDEM_KEY = "iot:cmd:idem:";
    private static final long ACK_TIMEOUT_MS = 5000;
    private static final int MAX_RETRY = 3;

    private final CmdLogMapper cmdLogMapper;
    private final DeviceService deviceService;
    private final StringRedisTemplate redis;
    private final RabbitTemplate rabbitTemplate;
    private final ObjectProvider<MqttGateway> mqttProvider;
    private final ObjectProvider<DeviceWebSocketHandler> wsProvider;
    private final ObjectMapper om = new ObjectMapper();
    private final ScheduledExecutorService scheduler = Executors.newScheduledThreadPool(2, r -> {
        Thread t = new Thread(r, "cmd-ack-timer");
        t.setDaemon(true);
        return t;
    });

    public CommandService(CmdLogMapper cmdLogMapper, DeviceService deviceService, StringRedisTemplate redis,
                          RabbitTemplate rabbitTemplate, ObjectProvider<MqttGateway> mqttProvider,
                          ObjectProvider<DeviceWebSocketHandler> wsProvider) {
        this.cmdLogMapper = cmdLogMapper;
        this.deviceService = deviceService;
        this.redis = redis;
        this.rabbitTemplate = rabbitTemplate;
        this.mqttProvider = mqttProvider;
        this.wsProvider = wsProvider;
    }

    // ------------------------------------------------------------------ 对外：下发指令

    public Map<String, Object> send(String sn, String openid, Map<String, Object> body) {
        Device d = deviceService.requireOwned(sn, openid);
        if (body == null) {
            throw new BizException(ErrorCode.INVALID_PARAM, "请求体不能为空");
        }
        String type = str(body.get("type"));
        if (type == null || !List.of("param", "asset", "ota").contains(type)) {
            throw new BizException(ErrorCode.INVALID_PARAM, "type 仅支持 param/asset/ota");
        }
        // I-04 返工：asset/ota 指令必须走专用业务接口（AssetService.deploy / OtaService.createTask），禁止经指令通道直发绕过校验
        if (!"param".equals(type)) {
            throw new BizException(ErrorCode.INVALID_PARAM, "asset/ota 指令请走专用业务接口（POST /api/assets/{id}/deploy 或 POST /api/ota/tasks）");
        }
        Object payloadObj = body.get("payload");
        if (!(payloadObj instanceof Map<?, ?> rawPayload)) {
            throw new BizException(ErrorCode.INVALID_PARAM, "payload 必须为对象");
        }
        @SuppressWarnings("unchecked") Map<String, Object> payload = (Map<String, Object>) rawPayload;
        if ("param".equals(type)) {
            validateParam(payload);
        }
        String messageId = str(body.get("messageId"));
        if (messageId != null && (messageId.length() > 36 || messageId.isBlank())) {
            throw new BizException(ErrorCode.INVALID_PARAM, "messageId 长度需 1..36");
        }
        return dispatch(d, type, payload, messageId);
    }

    /** 素材下发等内部调用入口（payload 已校验）。 */
    public Map<String, Object> dispatch(Device d, String type, Map<String, Object> payload, String messageIdIn) {
        // 幂等：已存在同 messageId 直接返回原记录（200/code=0）
        if (messageIdIn != null) {
            CmdLog existed = findByMessageId(messageIdIn);
            if (existed != null) {
                if (!existed.deviceId.equals(d.id)) {
                    throw new BizException(ErrorCode.CONFLICT, "messageId 已被其它设备使用");
                }
                return view(existed, d.sn, true);
            }
        }
        if (!deviceService.isOnline(d.sn)) {
            throw new BizException(ErrorCode.DEVICE_OFFLINE, "设备离线，无法下发指令");
        }
        String messageId = messageIdIn == null ? UUID.randomUUID().toString() : messageIdIn;
        CmdLog c = new CmdLog();
        c.messageId = messageId;
        c.deviceId = d.id;
        c.cmdType = type;
        c.payload = toJson(payload);
        c.status = "pending";
        c.retry = 0;
        c.createdAt = LocalDateTime.now();
        c.updatedAt = LocalDateTime.now();
        try {
            cmdLogMapper.insert(c);
        } catch (org.springframework.dao.DuplicateKeyException e) {
            CmdLog existed = findByMessageId(messageId);
            if (existed != null && existed.deviceId.equals(d.id)) {
                return view(existed, d.sn, true);
            }
            throw new BizException(ErrorCode.CONFLICT, "messageId 冲突");
        }
        try {
            redis.opsForValue().set(IDEM_KEY + messageId, messageId, Duration.ofHours(24));
        } catch (Exception ignore) {
        }
        boolean sent = publishCommand(d.sn, c);
        deviceService.insertLog(d.id, sent ? "INFO" : "WARN", "CMD_SEND", "type=" + type + " messageId=" + messageId + " sent=" + sent);
        scheduleCheck(messageId, 0);
        return view(c, d.sn, false);
    }

    private void validateParam(Map<String, Object> payload) {
        boolean any = false;
        if (payload.containsKey("brightness")) {
            any = true;
            Integer b = toInt(payload.get("brightness"));
            if (b == null || b < 0 || b > 100) {
                throw new BizException(ErrorCode.INVALID_PARAM, "brightness 需为 0-100 的整数");
            }
        }
        if (payload.containsKey("refreshInterval")) {
            any = true;
            Integer r = toInt(payload.get("refreshInterval"));
            if (r == null || r < 10 || r > 3600) {
                throw new BizException(ErrorCode.INVALID_PARAM, "refreshInterval 需为 10-3600 的整数（秒）");
            }
        }
        if (payload.containsKey("carousel")) {
            any = true;
            Object v = payload.get("carousel");
            if (!(v instanceof Boolean)) {
                throw new BizException(ErrorCode.INVALID_PARAM, "carousel 需为布尔值");
            }
        }
        if (!any) {
            throw new BizException(ErrorCode.INVALID_PARAM, "payload 至少包含 brightness/refreshInterval/carousel 之一");
        }
    }

    private boolean publishCommand(String sn, CmdLog c) {
        Map<String, Object> msg = new LinkedHashMap<>();
        msg.put("messageId", c.messageId);
        msg.put("type", c.cmdType);
        msg.put("payload", parseJson(c.payload));
        msg.put("ts", System.currentTimeMillis());
        return mqttProvider.getObject().publish("iot/dev/" + sn + "/down/cmd", toJson(msg));
    }

    private void scheduleCheck(String messageId, int attempt) {
        scheduler.schedule(() -> checkAck(messageId, attempt), ACK_TIMEOUT_MS, TimeUnit.MILLISECONDS);
    }

    private void checkAck(String messageId, int attempt) {
        try {
            CmdLog c = findByMessageId(messageId);
            if (c == null || !"pending".equals(c.status)) {
                return;
            }
            Device d = deviceService.requireById(c.deviceId, null, true);
            if (attempt >= MAX_RETRY) {
                int rows = cmdLogMapper.update(null, new UpdateWrapper<CmdLog>().eq("id", c.id).eq("status", "pending")
                        .set("status", "timeout").set("updated_at", LocalDateTime.now()));
                if (rows > 0) {
                    deviceService.insertLog(d.id, "WARN", "CMD_TIMEOUT", "messageId=" + messageId + " retry=" + attempt);
                    pushCmdResult(d.ownerOpenid, d.sn, messageId, "timeout", Map.of("code", 3001));
                    try {
                        rabbitTemplate.convertAndSend("", "iot.cmd.retry", messageId);
                    } catch (Exception e) {
                        log.warn("enqueue retry queue failed: {}", e.getMessage());
                    }
                }
                return;
            }
            int next = attempt + 1;
            cmdLogMapper.update(null, new UpdateWrapper<CmdLog>().eq("id", c.id).eq("status", "pending")
                    .set("retry", next).set("updated_at", LocalDateTime.now()));
            CmdLog fresh = findByMessageId(messageId);
            if (fresh != null && "pending".equals(fresh.status)) {
                boolean sent = publishCommand(d.sn, fresh);
                deviceService.insertLog(d.id, "INFO", "CMD_RETRY", "messageId=" + messageId + " retry=" + next + " sent=" + sent);
                scheduleCheck(messageId, next);
            }
        } catch (Exception e) {
            log.error("ack check failed messageId={}: {}", messageId, e.getMessage());
        }
    }

    // ------------------------------------------------------------------ 上行 cmd_ack

    public void onCmdAck(String sn, Map<String, Object> body) {
        String messageId = str(body.get("messageId"));
        if (messageId == null) {
            return;
        }
        CmdLog c = findByMessageId(messageId);
        if (c == null) {
            log.warn("cmd_ack for unknown messageId={}", messageId);
            return;
        }
        Device d = deviceService.getBySn(sn);
        if (d == null || !d.id.equals(c.deviceId)) {
            log.warn("cmd_ack device mismatch sn={} messageId={}", sn, messageId);
            return;
        }
        Object okObj = body.get("ok");
        boolean ok = !(Boolean.FALSE.equals(okObj) || "false".equalsIgnoreCase(String.valueOf(okObj)));
        Object result = body.get("result");
        LocalDateTime now = LocalDateTime.now();
        // I-02 返工（D-33）：素材指令 ACK 成功才把设备 current_asset_id 切到新素材；先落素材再落 ACK 状态，避免前端看到 acked 时读到旧值。
        if (ok && "asset".equals(c.cmdType)) {
            applyAssetAck(d, messageId, c.payload);
        }
        int rows = cmdLogMapper.update(null, new UpdateWrapper<CmdLog>().eq("id", c.id).eq("status", "pending")
                .set("status", ok ? "acked" : "failed").set("ack_at", now).set("updated_at", now));
        if (rows == 0) {
            return; // 重复 ACK 或已超时，忽略
        }
        deviceService.insertLog(d.id, ok ? "INFO" : "WARN", "CMD_ACK", "messageId=" + messageId + " ok=" + ok);
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("sn", sn);
        data.put("messageId", messageId);
        data.put("status", ok ? "acked" : "failed");
        data.put("result", result);
        if (!ok) {
            data.put("code", 3001);
        }
        Map<String, Object> frame = new LinkedHashMap<>();
        frame.put("type", "cmd_result");
        frame.put("data", data);
        wsProvider.getObject().pushToOpenid(d.ownerOpenid, frame);
    }

    /** I-02 返工（D-33）：从指令 payload 取 assetId，写入 device.current_asset_id（仅 ok=true 的 ACK 调用）。 */
    private void applyAssetAck(Device d, String messageId, String payloadJson) {
        try {
            Object p = parseJson(payloadJson);
            if (p instanceof Map<?, ?> m && m.get("assetId") != null) {
                Long assetId = Long.valueOf(String.valueOf(m.get("assetId")).trim());
                deviceService.updateCurrentAsset(d.id, assetId);
                deviceService.insertLog(d.id, "INFO", "ASSET_APPLIED", "messageId=" + messageId + " assetId=" + assetId);
            }
        } catch (Exception e) {
            log.warn("apply asset ack failed messageId={}: {}", messageId, e.getMessage());
        }
    }

    @RabbitListener(queues = "${app.rabbit.cmd-dlq:iot.cmd.dlq}")
    public void onDeadLetter(String messageId) {
        try {
            CmdLog c = findByMessageId(messageId);
            if (c == null) {
                return;
            }
            int rows = cmdLogMapper.update(null, new UpdateWrapper<CmdLog>().eq("id", c.id).eq("status", "timeout")
                    .set("status", "failed").set("updated_at", LocalDateTime.now()));
            if (rows > 0) {
                Device d = deviceService.requireById(c.deviceId, null, true);
                deviceService.insertLog(d.id, "ERROR", "CMD_DEADLETTER", "messageId=" + messageId + " 30s 重试窗口仍失败，转 failed");
            }
        } catch (Exception e) {
            log.error("dlq handle failed messageId={}: {}", messageId, e.getMessage());
        }
    }

    // ------------------------------------------------------------------ 查询

    public Map<String, Object> getByMessageId(String messageId, String openid) {
        CmdLog c = findByMessageId(messageId);
        if (c == null) {
            throw new BizException(ErrorCode.NOT_FOUND, "指令不存在");
        }
        Device d = deviceService.requireById(c.deviceId, openid);
        return view(c, d.sn, false);
    }

    public Map<String, Object> listByDevice(String sn, String openid, int page, int size) {
        PageData.checkPage(page, size);
        Device d = deviceService.requireOwned(sn, openid);
        Page<CmdLog> p = cmdLogMapper.selectPage(new Page<>(page, size),
                new QueryWrapper<CmdLog>().eq("device_id", d.id).orderByDesc("id"));
        List<Map<String, Object>> items = new ArrayList<>();
        for (CmdLog c : p.getRecords()) {
            items.add(view(c, d.sn, false));
        }
        return new LinkedHashMap<>(Map.of("items", (Object) items, "total", p.getTotal(), "page", page, "size", size));
    }

    public CmdLog findByMessageId(String messageId) {
        return cmdLogMapper.selectOne(new QueryWrapper<CmdLog>().eq("message_id", messageId).last("limit 1"));
    }

    private void pushCmdResult(String openid, String sn, String messageId, String status, Map<String, Object> extra) {
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("sn", sn);
        data.put("messageId", messageId);
        data.put("status", status);
        data.putAll(extra);
        Map<String, Object> frame = new LinkedHashMap<>();
        frame.put("type", "cmd_result");
        frame.put("data", data);
        wsProvider.getObject().pushToOpenid(openid, frame);
    }

    private Map<String, Object> view(CmdLog c, String sn, boolean idempotentHit) {
        Map<String, Object> v = new LinkedHashMap<>();
        v.put("messageId", c.messageId);
        v.put("sn", sn);
        v.put("type", c.cmdType);
        v.put("payload", parseJson(c.payload));
        v.put("status", c.status);
        v.put("retry", c.retry);
        v.put("ackAt", c.ackAt);
        v.put("createdAt", c.createdAt);
        v.put("updatedAt", c.updatedAt);
        if (idempotentHit) {
            v.put("idempotentHit", true);
        }
        return v;
    }

    private Object parseJson(String json) {
        if (json == null) {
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

    private static String str(Object o) {
        if (o == null) {
            return null;
        }
        String s = String.valueOf(o).trim();
        return s.isEmpty() ? null : s;
    }

    private static Integer toInt(Object o) {
        if (o instanceof Integer i) {
            return i;
        }
        if (o instanceof Number n) {
            double d = n.doubleValue();
            return d == Math.floor(d) ? (int) d : null;
        }
        if (o instanceof String s) {
            try {
                return Integer.parseInt(s.trim());
            } catch (NumberFormatException e) {
                return null;
            }
        }
        return null;
    }
}