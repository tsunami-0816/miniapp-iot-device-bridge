package com.iot.devicebridge.ws;

import com.iot.devicebridge.service.AuthService;
import org.springframework.http.server.ServerHttpRequest;
import org.springframework.http.server.ServerHttpResponse;
import org.springframework.http.server.ServletServerHttpRequest;
import org.springframework.stereotype.Component;
import org.springframework.web.socket.WebSocketHandler;
import org.springframework.web.socket.server.HandshakeInterceptor;

import java.util.Map;

/** WS 握手鉴权：从 query 参数 token 解析 openid，失败则拒绝握手。 */
@Component
public class DeviceWebSocketHandshakeInterceptor implements HandshakeInterceptor {
    public static final String ATTR_OPENID = "openid";

    private final AuthService authService;

    public DeviceWebSocketHandshakeInterceptor(AuthService authService) {
        this.authService = authService;
    }

    @Override
    public boolean beforeHandshake(ServerHttpRequest request, ServerHttpResponse response, WebSocketHandler wsHandler,
                                   Map<String, Object> attributes) {
        if (request instanceof ServletServerHttpRequest) {
            String token = ((ServletServerHttpRequest) request).getServletRequest().getParameter("token");
            String openid = authService.resolveOpenid(token);
            if (openid != null) {
                attributes.put(ATTR_OPENID, openid);
                return true;
            }
        }
        return false;
    }

    @Override
    public void afterHandshake(ServerHttpRequest request, ServerHttpResponse response, WebSocketHandler wsHandler,
                               Exception exception) {
    }
}