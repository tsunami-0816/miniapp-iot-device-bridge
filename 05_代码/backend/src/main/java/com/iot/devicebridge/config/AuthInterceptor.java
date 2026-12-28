package com.iot.devicebridge.config;

import com.iot.devicebridge.common.BizException;
import com.iot.devicebridge.common.ErrorCode;
import com.iot.devicebridge.service.AuthService;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.stereotype.Component;
import org.springframework.web.servlet.HandlerInterceptor;

/**
 * 登录态拦截器：校验 Authorization: Bearer {token}，并把 openid 写入 request attribute "openid"。
 * 白名单在 {@link WebConfig} 中配置：/api/health、/api/auth/login、/api/devices/provision（设备签名在 DeviceSignFilter 校验）、springdoc。
 */
@Component
public class AuthInterceptor implements HandlerInterceptor {
    public static final String ATTR_OPENID = "openid";

    private final AuthService authService;

    public AuthInterceptor(AuthService authService) {
        this.authService = authService;
    }

    @Override
    public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler) {
        if ("OPTIONS".equalsIgnoreCase(request.getMethod())) {
            return true;
        }
        String auth = request.getHeader("Authorization");
        if (auth == null || !auth.startsWith("Bearer ") || auth.length() <= 7) {
            throw new BizException(ErrorCode.UNAUTHORIZED, "缺少 Authorization: Bearer <token>");
        }
        String token = auth.substring(7).trim();
        String openid = authService.resolveOpenid(token);
        if (openid == null) {
            throw new BizException(ErrorCode.UNAUTHORIZED, "token 无效或已过期");
        }
        request.setAttribute(ATTR_OPENID, openid);
        return true;
    }
}