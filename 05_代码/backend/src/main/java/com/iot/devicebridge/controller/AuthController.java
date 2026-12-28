package com.iot.devicebridge.controller;

import com.iot.devicebridge.common.Result;
import com.iot.devicebridge.service.AuthService;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/api/auth")
@Tag(name = "登录")
public class AuthController {
    private final AuthService authService;

    public AuthController(AuthService authService) {
        this.authService = authService;
    }

    @PostMapping("/login")
    @Operation(summary = "小程序登录（mock code2session，返回 token 与 openid）")
    public Result<Map<String, Object>> login(@RequestBody Map<String, Object> body) {
        String code = body == null || body.get("code") == null ? null : String.valueOf(body.get("code"));
        return Result.ok(authService.login(code));
    }
}