package com.iot.devicebridge.config;

import com.iot.devicebridge.ws.DeviceWebSocketHandler;
import com.iot.devicebridge.ws.DeviceWebSocketHandshakeInterceptor;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.socket.config.annotation.EnableWebSocket;
import org.springframework.web.socket.config.annotation.WebSocketConfigurer;
import org.springframework.web.socket.config.annotation.WebSocketHandlerRegistry;

/** WS 端点：/ws/device?token=，握手由 AuthService 校验 token。 */
@Configuration
@EnableWebSocket
public class WebSocketConfig implements WebSocketConfigurer {
    private final DeviceWebSocketHandler handler;
    private final DeviceWebSocketHandshakeInterceptor interceptor;

    public WebSocketConfig(DeviceWebSocketHandler handler, DeviceWebSocketHandshakeInterceptor interceptor) {
        this.handler = handler;
        this.interceptor = interceptor;
    }

    @Override
    public void registerWebSocketHandlers(WebSocketHandlerRegistry registry) {
        registry.addHandler(handler, "/ws/device")
                .addInterceptors(interceptor)
                .setAllowedOriginPatterns("*");
    }
}