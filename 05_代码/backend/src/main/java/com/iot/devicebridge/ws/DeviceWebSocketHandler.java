package com.iot.devicebridge.ws;

import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.cfg.DateTimeFeature;
import tools.jackson.databind.json.JsonMapper;
import com.iot.devicebridge.common.TraceContext;
import com.iot.devicebridge.service.DeviceService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.web.socket.CloseStatus;
import org.springframework.web.socket.PingMessage;
import org.springframework.web.socket.TextMessage;
import org.springframework.web.socket.WebSocketSession;
import org.springframework.web.socket.handler.TextWebSocketHandler;

import java.util.ArrayDeque;
import java.util.Deque;
import java.util.HashMap;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArraySet;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * 设备状态推送：ws://127.0.0.1:8098/ws/device?token={token}
 * 帧：{type: state|cmd_result|ota_progress, data:{...}, ts}
 * P1-2：每连接发送队列上限 100 帧；超限直接断开（1013），重连时由快照补齐；
 *       state 帧合并——队列中已有 state 帧时替换为最新 seq，不堆积旧状态。
 * 心跳：服务端每 25s 发 ping；客户端回 pong 或任意文本。
 */
@Component
public class DeviceWebSocketHandler extends TextWebSocketHandler {
    private static final Logger log = LoggerFactory.getLogger(DeviceWebSocketHandler.class);
    public static final int MAX_QUEUE = 100;

    private final ObjectMapper om = JsonMapper.builder()
            .disable(DateTimeFeature.WRITE_DATES_AS_TIMESTAMPS)
            .build();
    private final ObjectProvider<DeviceService> deviceServiceProvider;
    private final Map<String, Set<WebSocketSession>> sessionsByOpenid = new ConcurrentHashMap<>();
    private final Map<String, Deque<String>> sendQueues = new ConcurrentHashMap<>();
    private final Map<String, String> openidBySession = new ConcurrentHashMap<>();
    private final ExecutorService sender = Executors.newSingleThreadExecutor(r -> {
        Thread t = new Thread(r, "ws-sender");
        t.setDaemon(true);
        return t;
    });

    public DeviceWebSocketHandler(ObjectProvider<DeviceService> deviceServiceProvider) {
        this.deviceServiceProvider = deviceServiceProvider;
    }

    @Override
    public void afterConnectionEstablished(WebSocketSession session) {
        String openid = (String) session.getAttributes().get(DeviceWebSocketHandshakeInterceptor.ATTR_OPENID);
        if (openid == null) {
            try {
                session.close(CloseStatus.POLICY_VIOLATION);
            } catch (Exception ignore) {
            }
            return;
        }
        sessionsByOpenid.computeIfAbsent(openid, k -> new CopyOnWriteArraySet<>()).add(session);
        openidBySession.put(session.getId(), openid);
        sendQueues.put(session.getId(), new ArrayDeque<>());
        // 重连/首次连接：推一份最新快照（seq 补齐）
        try {
            Map<String, Object> snapshot = deviceServiceProvider.getObject().buildSnapshotFrame(openid);
            enqueue(session, om.writeValueAsString(snapshot));
            log.info("ws connected session={} openid={} traceId={}", session.getId(), openid, TraceContext.get());
        } catch (Exception e) {
            log.warn("ws snapshot failed: {}", e.getMessage());
        }
    }

    @Override
    protected void handleTextMessage(WebSocketSession session, TextMessage message) {
        String p = message.getPayload();
        if (p != null && p.toLowerCase().contains("ping")) {
            enqueue(session, "{\"type\":\"pong\",\"ts\":" + System.currentTimeMillis() + "}");
            try {
                enqueue(session, om.writeValueAsString(deviceServiceProvider.getObject()
                        .buildSnapshotFrame(openidBySession.get(session.getId()))));
            } catch (Exception ignore) {
            }
        } else if (p != null && p.toLowerCase().contains("snapshot")) {
            try {
                enqueue(session, om.writeValueAsString(deviceServiceProvider.getObject()
                        .buildSnapshotFrame(openidBySession.get(session.getId()))));
            } catch (Exception ignore) {
            }
        }
    }

    @Override
    public void afterConnectionClosed(WebSocketSession session, CloseStatus status) {
        String openid = openidBySession.remove(session.getId());
        if (openid != null) {
            Set<WebSocketSession> set = sessionsByOpenid.get(openid);
            if (set != null) {
                set.remove(session);
                if (set.isEmpty()) {
                    sessionsByOpenid.remove(openid);
                }
            }
        }
        sendQueues.remove(session.getId());
    }

    /** 给某用户所有连接推一帧（线程安全、非阻塞）。 */
    public void pushToOpenid(String openid, Map<String, Object> frame) {
        if (openid == null) {
            return;
        }
        Set<WebSocketSession> set = sessionsByOpenid.get(openid);
        if (set == null || set.isEmpty()) {
            return;
        }
        String text;
        try {
            Map<String, Object> withTs = new HashMap<>(frame);
            withTs.putIfAbsent("ts", System.currentTimeMillis());
            text = om.writeValueAsString(withTs);
        } catch (Exception e) {
            return;
        }
        for (WebSocketSession s : set) {
            enqueue(s, text);
        }
    }

    private void enqueue(WebSocketSession session, String text) {
        Deque<String> q = sendQueues.get(session.getId());
        if (q == null || !session.isOpen()) {
            return;
        }
        boolean overflow = false;
        synchronized (q) {
            boolean isState = text.contains("\"type\":\"state\"");
            if (isState) {
                // 只留最新 seq：移除队列里尚未发出的旧 state 帧
                q.removeIf(f -> f.contains("\"type\":\"state\""));
            }
            if (q.size() >= MAX_QUEUE) {
                overflow = true;
            } else {
                q.offerLast(text);
            }
        }
        if (overflow) {
            // 慢消费超限：直接断开，重连时快照补齐
            try {
                log.warn("ws slow consumer, close session={} code=1013", session.getId());
                session.close(new CloseStatus(1013, "slow consumer, queue full"));
            } catch (Exception ignore) {
            }
            return;
        }
        sender.execute(() -> drain(session));
    }

    private void drain(WebSocketSession session) {
        Deque<String> q = sendQueues.get(session.getId());
        if (q == null) {
            return;
        }
        while (true) {
            String next;
            synchronized (q) {
                next = q.pollFirst();
            }
            if (next == null) {
                return;
            }
            try {
                synchronized (session) {
                    if (session.isOpen()) {
                        session.sendMessage(new TextMessage(next));
                    }
                }
            } catch (Exception e) {
                log.debug("ws send failed session={}: {}", session.getId(), e.getMessage());
                return;
            }
        }
    }

    @Scheduled(fixedDelay = 25000, initialDelay = 20000)
    public void pingAll() {
        for (Set<WebSocketSession> set : sessionsByOpenid.values()) {
            for (WebSocketSession s : set) {
                try {
                    synchronized (s) {
                        if (s.isOpen()) {
                            s.sendMessage(new PingMessage());
                        }
                    }
                } catch (Exception e) {
                    try {
                        s.close();
                    } catch (Exception ignore) {
                    }
                }
            }
        }
    }

    public int onlineSessionCount() {
        return openidBySession.size();
    }
}