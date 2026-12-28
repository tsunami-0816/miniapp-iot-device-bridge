package com.iot.devicebridge.mqtt;

import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.ObjectMapper;
import com.iot.devicebridge.service.CommandService;
import com.iot.devicebridge.service.DeviceService;
import com.iot.devicebridge.service.OtaService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.context.ApplicationContext;
import org.springframework.stereotype.Component;

import java.util.Map;

/**
 * 上行 MQTT 消息路由：iot/dev/{sn}/up/{online|heartbeat|state|cmd_ack|ota_ack}
 * 各服务通过 ApplicationContext 懒取，避免 Gateway ↔ Service 循环依赖。
 */
@Component
public class MqttInboundRouter {
    private static final Logger log = LoggerFactory.getLogger(MqttInboundRouter.class);
    private final ApplicationContext ctx;
    private final ObjectMapper om = new ObjectMapper();

    public MqttInboundRouter(ApplicationContext ctx) {
        this.ctx = ctx;
    }

    public void route(String topic, String payload) {
        String[] p = topic.split("/");
        if (p.length != 5 || !"iot".equals(p[0]) || !"dev".equals(p[1]) || !"up".equals(p[3])) {
            log.warn("unknown MQTT topic ignored: {}", topic);
            return;
        }
        String sn = p[2];
        String event = p[4];
        Map<String, Object> body;
        try {
            body = payload == null || payload.isBlank() ? Map.of()
                    : om.readValue(payload, new TypeReference<Map<String, Object>>() {
            });
        } catch (Exception e) {
            log.warn("bad MQTT json topic={} payload={}", topic, payload);
            body = Map.of("raw", String.valueOf(payload));
        }
        switch (event) {
            case "online" -> ctx.getBean(DeviceService.class).onOnline(sn, body);
            case "heartbeat" -> ctx.getBean(DeviceService.class).onHeartbeat(sn, body);
            case "state" -> ctx.getBean(DeviceService.class).onState(sn, body);
            case "cmd_ack" -> ctx.getBean(CommandService.class).onCmdAck(sn, body);
            case "ota_ack" -> ctx.getBean(OtaService.class).onOtaAck(sn, body);
            default -> log.warn("unknown MQTT event ignored topic={}", topic);
        }
    }
}