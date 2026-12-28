package com.iot.devicebridge.mqtt;

import org.eclipse.paho.client.mqttv3.IMqttToken;
import org.eclipse.paho.client.mqttv3.MqttAsyncClient;
import org.eclipse.paho.client.mqttv3.MqttConnectOptions;
import org.eclipse.paho.client.mqttv3.MqttMessage;
import org.eclipse.paho.client.mqttv3.persist.MemoryPersistence;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.SmartLifecycle;
import org.springframework.stereotype.Component;

import java.nio.charset.StandardCharsets;

/**
 * MQTT 网关（Eclipse Paho，MQTT 3.1.1）：启动即连 broker，自动重连 + 重连后重订阅。
 * 上行订阅：iot/dev/+/up/+；下行发布：iot/dev/{sn}/down/{provision|cmd|ota_chunk|ota_verify|ota_rollback}（QoS1）。
 */
@Component
public class MqttGateway implements SmartLifecycle {
    private static final Logger log = LoggerFactory.getLogger(MqttGateway.class);
    public static final String TOPIC_UP_WILDCARD = "iot/dev/+/up/+";

    private final MqttInboundRouter router;
    private final String broker;
    private final String clientId;
    private volatile MqttAsyncClient client;
    private volatile boolean running;
    private volatile long lastConnectAttempt = 0;

    public MqttGateway(MqttInboundRouter router,
                       @Value("${app.mqtt.broker:tcp://127.0.0.1:1883}") String broker,
                       @Value("${app.mqtt.client-id:iot-bridge-api}") String clientId) {
        this.router = router;
        this.broker = broker;
        this.clientId = clientId;
    }

    @Override
    public void start() {
        running = true;
        tryConnect();
    }

    private synchronized void tryConnect() {
        if (!running) {
            return;
        }
        if (System.currentTimeMillis() - lastConnectAttempt < 3000) {
            return;
        }
        lastConnectAttempt = System.currentTimeMillis();
        try {
            if (client == null) {
                client = new MqttAsyncClient(broker, clientId, new MemoryPersistence());
                // 背景线程负责断线自动重连；I-03 返工（D-19）：必须用 MqttCallbackExtended，
                // 在 connectComplete（含自动重连）里重新 subscribe，否则 cleanSession=true 下 broker 重启/闪断后上行永久断收。
                client.setCallback(new org.eclipse.paho.client.mqttv3.MqttCallbackExtended() {
                    @Override
                    public void connectComplete(boolean reconnect, String serverURI) {
                        subscribeUp(reconnect);
                    }

                    @Override
                    public void connectionLost(Throwable cause) {
                        log.warn("MQTT connection lost: {}", cause == null ? "" : cause.getMessage());
                    }

                    @Override
                    public void messageArrived(String topic, MqttMessage message) {
                        try {
                            router.route(topic, new String(message.getPayload(), StandardCharsets.UTF_8));
                        } catch (Exception e) {
                            log.warn("MQTT dispatch failed topic={}: {}", topic, e.getMessage());
                        }
                    }

                    @Override
                    public void deliveryComplete(org.eclipse.paho.client.mqttv3.IMqttDeliveryToken token) {
                    }
                });
            }
            if (client.isConnected()) {
                return;
            }
            MqttConnectOptions opts = new MqttConnectOptions();
            opts.setCleanSession(true);
            opts.setAutomaticReconnect(true);
            opts.setConnectionTimeout(3);
            opts.setKeepAliveInterval(30);
            opts.setMaxReconnectDelay(5000);
            IMqttToken token = client.connect(opts);
            token.waitForCompletion(3000);
            // 订阅统一由 connectComplete(reconnect=false/true) 触发（首连与自动重连都会回调），此处不再重复 subscribe
            log.info("MQTT connect requested broker={} clientId={}", broker, clientId);
        } catch (Exception e) {
            log.warn("MQTT connect failed broker={} (will retry): {}", broker, e.getMessage());
        }
    }

    /** 首连与每次自动重连成功后订阅上行通配主题（cleanSession=true 时重连必须重订阅）。 */
    private void subscribeUp(boolean reconnect) {
        try {
            MqttAsyncClient c = client;
            if (c == null || !c.isConnected()) {
                return;
            }
            c.subscribe(TOPIC_UP_WILDCARD, 1);
            log.info("MQTT {} broker={} clientId={} subscribed={}", reconnect ? "reconnected" : "connected", broker, clientId, TOPIC_UP_WILDCARD);
        } catch (Exception e) {
            log.warn("MQTT subscribe failed after {}: {}", reconnect ? "reconnect" : "connect", e.getMessage());
        }
    }

    /** SmartLifecycle.stop 不打断已注册的重连回调；外部可调 ensureConnected()。 */
    public void ensureConnected() {
        if (client == null || !client.isConnected()) {
            tryConnect();
        }
    }

    public boolean isConnected() {
        return client != null && client.isConnected();
    }

    /** 发布 QoS1 消息；未连接先尝试重连一次，再失败返回 false。 */
    public boolean publish(String topic, String payload) {
        ensureConnected();
        try {
            MqttAsyncClient c = client;
            if (c == null || !c.isConnected()) {
                return false;
            }
            MqttMessage msg = new MqttMessage(payload.getBytes(StandardCharsets.UTF_8));
            msg.setQos(1);
            msg.setRetained(false);
            c.publish(topic, msg);
            return true;
        } catch (Exception e) {
            log.warn("MQTT publish failed topic={}: {}", topic, e.getMessage());
            return false;
        }
    }

    @Override
    public void stop() {
        running = false;
        try {
            if (client != null && client.isConnected()) {
                client.disconnect(1000);
            }
        } catch (Exception ignore) {
        }
    }

    @Override
    public boolean isRunning() {
        return running;
    }
}