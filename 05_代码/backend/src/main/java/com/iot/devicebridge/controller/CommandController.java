package com.iot.devicebridge.controller;

import com.iot.devicebridge.common.Result;
import com.iot.devicebridge.config.AuthInterceptor;
import com.iot.devicebridge.service.CommandService;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/api")
@Tag(name = "指令")
public class CommandController {
    private final CommandService commandService;

    public CommandController(CommandService commandService) {
        this.commandService = commandService;
    }

    private static String openid(HttpServletRequest req) {
        return (String) req.getAttribute(AuthInterceptor.ATTR_OPENID);
    }

    @PostMapping("/devices/{sn}/commands")
    @Operation(summary = "下发指令（type=param/asset/ota；messageId 幂等）")
    public Result<Map<String, Object>> send(@PathVariable String sn, @RequestBody Map<String, Object> body,
                                            HttpServletRequest req) {
        return Result.ok(commandService.send(sn, openid(req), body));
    }

    @GetMapping("/commands/{messageId}")
    @Operation(summary = "按 messageId 查指令状态")
    public Result<Map<String, Object>> get(@PathVariable String messageId, HttpServletRequest req) {
        return Result.ok(commandService.getByMessageId(messageId, openid(req)));
    }

    @GetMapping("/devices/{sn}/commands")
    @Operation(summary = "设备指令记录（分页）")
    public Result<Map<String, Object>> list(@PathVariable String sn,
                                            @RequestParam(defaultValue = "1") int page,
                                            @RequestParam(defaultValue = "10") int size,
                                            HttpServletRequest req) {
        return Result.ok(commandService.listByDevice(sn, openid(req), page, size));
    }
}