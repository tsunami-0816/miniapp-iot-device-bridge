package com.iot.devicebridge.controller;

import com.iot.devicebridge.common.Result;
import com.iot.devicebridge.mqtt.MqttGateway;
import com.iot.devicebridge.ws.DeviceWebSocketHandler;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.data.redis.connection.RedisConnection;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import java.time.OffsetDateTime;
import java.util.LinkedHashMap;
import java.util.Map;

/** 健康检查：GET /api/health（白名单，无需登录）；各依赖状态 + ws 连接数。 */
@RestController
@Tag(name = "健康检查")
public class HealthController {
    private final JdbcTemplate jdbcTemplate;
    private final StringRedisTemplate redis;
    private final RabbitTemplate rabbitTemplate;
    private final MqttGateway mqttGateway;
    private final DeviceWebSocketHandler wsHandler;

    public HealthController(JdbcTemplate jdbcTemplate, StringRedisTemplate redis, RabbitTemplate rabbitTemplate,
                            MqttGateway mqttGateway, DeviceWebSocketHandler wsHandler) {
        this.jdbcTemplate = jdbcTemplate;
        this.redis = redis;
        this.rabbitTemplate = rabbitTemplate;
        this.mqttGateway = mqttGateway;
        this.wsHandler = wsHandler;
    }

    @GetMapping("/api/health")
    @Operation(summary = "健康检查")
    public Result<Map<String, Object>> health() {
        Map<String, Object> comp = new LinkedHashMap<>();
        comp.put("db", probeDb());
        comp.put("redis", probeRedis());
        comp.put("mqtt", mqttGateway.isConnected() ? "UP" : "DOWN");
        comp.put("rabbitmq", probeRabbit());
        boolean up = "UP".equals(comp.get("db")) && "UP".equals(comp.get("redis"));
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("status", up ? "UP" : "DEGRADED");
        data.put("service", "miniapp-iot-device-bridge");
        data.put("version", "1.0.0");
        data.put("components", comp);
        data.put("wsSessions", wsHandler.onlineSessionCount());
        data.put("time", OffsetDateTime.now().toString());
        return Result.ok(data);
    }

    private String probeDb() {
        try {
            Integer v = jdbcTemplate.queryForObject("SELECT 1", Integer.class);
            return v != null && v == 1 ? "UP" : "DOWN";
        } catch (Exception e) {
            return "DOWN";
        }
    }

    private String probeRedis() {
        try (RedisConnection conn = redis.getConnectionFactory().getConnection()) {
            String pong = conn.ping();
            return "PONG".equalsIgnoreCase(pong) ? "UP" : "DOWN";
        } catch (Exception e) {
            return "DOWN";
        }
    }

    private String probeRabbit() {
        try {
            Boolean ok = rabbitTemplate.execute(channel -> channel.isOpen());
            return Boolean.TRUE.equals(ok) ? "UP" : "DOWN";
        } catch (Exception e) {
            return "DOWN";
        }
    }
}