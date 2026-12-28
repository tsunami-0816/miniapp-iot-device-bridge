package com.iot.devicebridge.service;

import com.iot.devicebridge.common.BizException;
import com.iot.devicebridge.common.ErrorCode;
import com.iot.devicebridge.util.CryptoUtil;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;

/**
 * 登录与会话：POST /api/auth/login。
 * MOCK: 微信 code2session 属外部依赖，AUTH_MOCK_LOGIN=true 时用确定性 openid = "mock_openid_" + sha256(code)[:8]；
 *       生产需改为真实微信接口（已登记《Mock清单》）。
 * 会话键：iot:auth:token:{token} → openid，TTL 7 天。
 * 管理员白名单：app.auth.admin-openids（逗号分隔；演示默认仅 mock_openid_38811c92 = dev001），用于 OTA 固件上传等管理操作。
 */
@Service
public class AuthService {
    public static final String TOKEN_PREFIX = "iot:auth:token:";
    public static final String DEFAULT_ADMIN_OPENIDS = "mock_openid_38811c92";

    private final StringRedisTemplate redis;
    private final boolean mockLogin;
    private final int tokenTtlDays;
    private final Set<String> adminOpenids;

    public AuthService(StringRedisTemplate redis,
                       @Value("${app.auth.mock-login:true}") boolean mockLogin,
                       @Value("${app.auth.token-ttl-days:7}") int tokenTtlDays,
                       @Value("${app.auth.admin-openids:" + DEFAULT_ADMIN_OPENIDS + "}") String adminOpenids) {
        this.redis = redis;
        this.mockLogin = mockLogin;
        this.tokenTtlDays = tokenTtlDays;
        this.adminOpenids = adminOpenids == null ? Set.of() : Arrays.stream(adminOpenids.split(","))
                .map(String::trim).filter(s -> !s.isEmpty()).collect(Collectors.toUnmodifiableSet());
    }

    /** 管理员判定（演示：配置白名单中的 openid；非白名单默认只有普通用户权限）。 */
    public boolean isAdmin(String openid) {
        return openid != null && adminOpenids.contains(openid);
    }

    public Map<String, Object> login(String code) {
        if (code == null || code.isBlank() || code.length() > 128) {
            throw new BizException(ErrorCode.INVALID_PARAM, "code 不能为空且长度不超过 128");
        }
        if (!mockLogin) {
            // MOCK 红线：只 mock 外部依赖；真实微信 code2session 需配置 WX_APPID/WX_SECRET 后接入
            throw new BizException(ErrorCode.INTERNAL_ERROR, "AUTH_MOCK_LOGIN=false 时需接入真实微信 code2session");
        }
        String openid = mockOpenid(code);
        String token = CryptoUtil.randomHex(24);
        redis.opsForValue().set(TOKEN_PREFIX + token, openid, Duration.ofDays(tokenTtlDays));
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("token", token);
        data.put("openid", openid);
        data.put("expiresIn", tokenTtlDays * 24L * 3600L);
        return data;
    }

    /** mock code2session：确定性映射，便于 seed 设备归属与联调复现。 */
    public static String mockOpenid(String code) {
        return "mock_openid_" + CryptoUtil.sha256Hex(code).substring(0, 8);
    }

    public String resolveOpenid(String token) {
        if (token == null || token.isBlank()) {
            return null;
        }
        return redis.opsForValue().get(TOKEN_PREFIX + token);
    }

    public void logout(String token) {
        if (token != null) {
            redis.delete(TOKEN_PREFIX + token);
        }
    }
}