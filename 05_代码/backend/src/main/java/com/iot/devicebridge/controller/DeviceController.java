package com.iot.devicebridge.controller;

import com.iot.devicebridge.common.Result;
import com.iot.devicebridge.config.AuthInterceptor;
import com.iot.devicebridge.service.DeviceService;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.http.HttpHeaders;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.HashMap;
import java.util.Map;

@RestController
@RequestMapping("/api/devices")
@Tag(name = "设备")
public class DeviceController {
    private final DeviceService deviceService;

    public DeviceController(DeviceService deviceService) {
        this.deviceService = deviceService;
    }

    private static String openid(HttpServletRequest req) {
        return (String) req.getAttribute(AuthInterceptor.ATTR_OPENID);
    }

    @PostMapping("/{sn}/credential/issue")
    @Operation(summary = "为设备签发凭证（secret 仅本次响应返回明文，DB 只存 SHA-256）")
    public Result<Map<String, Object>> issueCredential(@PathVariable String sn, HttpServletRequest req) {
        return Result.ok(deviceService.issueCredential(sn, openid(req)));
    }

    @PostMapping("/provision")
    @Operation(summary = "设备配网（设备签名头校验，白名单免登录；校验通过后 MQTT 下发 down/provision，30s 会话）")
    public Result<Map<String, Object>> provision(@RequestHeader HttpHeaders headers,
                                                 @RequestBody(required = false) Map<String, Object> body) {
        Map<String, String> lower = new HashMap<>();
        headers.forEach((k, v) -> {
            if (v != null && !v.isEmpty()) {
                lower.put(k.toLowerCase(), v.get(0));
            }
        });
        String sn = body == null || body.get("sn") == null ? null : String.valueOf(body.get("sn"));
        return Result.ok(deviceService.provision(lower, sn));
    }

    @GetMapping
    @Operation(summary = "设备列表（当前用户归属）")
    public Result<Map<String, Object>> list(@RequestParam(required = false) Boolean online,
                                            @RequestParam(defaultValue = "1") int page,
                                            @RequestParam(defaultValue = "10") int size,
                                            HttpServletRequest req) {
        return Result.ok(deviceService.list(openid(req), online, page, size));
    }

    @GetMapping("/{sn}")
    @Operation(summary = "设备详情（含最新状态）")
    public Result<Map<String, Object>> detail(@PathVariable String sn, HttpServletRequest req) {
        return Result.ok(deviceService.detail(sn, openid(req)));
    }

    @GetMapping("/{sn}/snapshot")
    @Operation(summary = "设备状态快照（seq 用于推送补漏）")
    public Result<Map<String, Object>> snapshot(@PathVariable String sn, HttpServletRequest req) {
        return Result.ok(deviceService.snapshot(sn, openid(req)));
    }

    @GetMapping("/{sn}/logs")
    @Operation(summary = "设备日志（分页，可按 level 过滤）")
    public Result<Map<String, Object>> logs(@PathVariable String sn,
                                            @RequestParam(required = false) String level,
                                            @RequestParam(defaultValue = "1") int page,
                                            @RequestParam(defaultValue = "20") int size,
                                            HttpServletRequest req) {
        return Result.ok(deviceService.logs(sn, openid(req), level, page, size));
    }
}