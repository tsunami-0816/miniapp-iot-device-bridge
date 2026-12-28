package com.iot.devicebridge.controller;

import com.iot.devicebridge.common.Result;
import com.iot.devicebridge.config.AuthInterceptor;
import com.iot.devicebridge.service.OtaService;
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
import org.springframework.web.multipart.MultipartFile;

import java.util.Map;

@RestController
@RequestMapping("/api/ota")
@Tag(name = "OTA")
public class OtaController {
    private final OtaService otaService;

    public OtaController(OtaService otaService) {
        this.otaService = otaService;
    }

    private static String openid(HttpServletRequest req) {
        return (String) req.getAttribute(AuthInterceptor.ATTR_OPENID);
    }

    @PostMapping("/versions")
    @Operation(summary = "上传固件版本（multipart：file + ver + releaseNote + grayList + chunkSize；仅管理员 openid 白名单可传，否则 403/1003）")
    public Result<Map<String, Object>> uploadVersion(@RequestParam("file") MultipartFile file,
                                                     @RequestParam String ver,
                                                     @RequestParam(required = false) String releaseNote,
                                                     @RequestParam(required = false) String grayList,
                                                     @RequestParam(required = false) Integer chunkSize,
                                                     HttpServletRequest req) {
        return Result.ok(otaService.uploadVersion(openid(req), file, ver, releaseNote, grayList, chunkSize));
    }

    @GetMapping("/versions")
    @Operation(summary = "固件版本列表（分页）")
    public Result<Map<String, Object>> listVersions(@RequestParam(defaultValue = "1") int page,
                                                    @RequestParam(defaultValue = "10") int size) {
        return Result.ok(otaService.listVersions(page, size));
    }

    @GetMapping("/versions/latest")
    @Operation(summary = "查询设备可升级的最新版本（含灰度判定）")
    public Result<Map<String, Object>> latest(@RequestParam String sn,
                                              @RequestParam(required = false) String currentVer) {
        return Result.ok(otaService.latestVersion(sn, currentVer));
    }

    @PostMapping("/tasks")
    @Operation(summary = "创建 OTA 任务（防重锁 + 异步分片下发）")
    public Result<Map<String, Object>> createTask(@RequestBody Map<String, Object> body, HttpServletRequest req) {
        return Result.ok(otaService.createTask(openid(req), body));
    }

    @GetMapping("/tasks")
    @Operation(summary = "设备 OTA 任务列表（deviceId 或 sn）")
    public Result<Map<String, Object>> listTasks(@RequestParam(required = false) Long deviceId,
                                                 @RequestParam(required = false) String sn,
                                                 @RequestParam(defaultValue = "1") int page,
                                                 @RequestParam(defaultValue = "10") int size,
                                                 HttpServletRequest req) {
        return Result.ok(otaService.listTasks(openid(req), deviceId, sn, page, size));
    }

    @GetMapping("/tasks/{taskId}")
    @Operation(summary = "OTA 任务详情（含进度）")
    public Result<Map<String, Object>> getTask(@PathVariable String taskId, HttpServletRequest req) {
        return Result.ok(otaService.getTask(taskId, openid(req)));
    }

    @PostMapping("/tasks/{taskId}/report")
    @Operation(summary = "设备上报升级结果（success/rollback）")
    public Result<Map<String, Object>> report(@PathVariable String taskId, @RequestBody Map<String, Object> body,
                                              HttpServletRequest req) {
        return Result.ok(otaService.report(taskId, openid(req), body));
    }
}