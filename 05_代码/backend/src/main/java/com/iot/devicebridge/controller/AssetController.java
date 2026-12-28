package com.iot.devicebridge.controller;

import com.iot.devicebridge.common.Result;
import com.iot.devicebridge.config.AuthInterceptor;
import com.iot.devicebridge.service.AssetService;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.web.bind.annotation.DeleteMapping;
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
@RequestMapping("/api/assets")
@Tag(name = "素材")
public class AssetController {
    private final AssetService assetService;

    public AssetController(AssetService assetService) {
        this.assetService = assetService;
    }

    private static String openid(HttpServletRequest req) {
        return (String) req.getAttribute(AuthInterceptor.ATTR_OPENID);
    }

    @PostMapping
    @Operation(summary = "上传素材（jpg/png ≤2MB ≤4000px；可带动画参数）")
    public Result<Map<String, Object>> upload(@RequestParam("file") MultipartFile file,
                                              @RequestParam(required = false) String animType,
                                              @RequestParam(required = false) Integer durationMs,
                                              @RequestParam(required = false) String animParams,
                                              @RequestParam(required = false) String ratio,
                                              HttpServletRequest req) {
        return Result.ok(assetService.upload(openid(req), file, animType, durationMs, animParams, ratio));
    }

    @GetMapping
    @Operation(summary = "素材列表（分页）")
    public Result<Map<String, Object>> list(@RequestParam(defaultValue = "1") int page,
                                            @RequestParam(defaultValue = "10") int size,
                                            HttpServletRequest req) {
        return Result.ok(assetService.list(openid(req), page, size));
    }

    @GetMapping("/{id}")
    @Operation(summary = "素材详情（含动画参数）")
    public Result<Map<String, Object>> detail(@PathVariable Long id, HttpServletRequest req) {
        return Result.ok(assetService.detail(id, openid(req)));
    }

    @DeleteMapping("/{id}")
    @Operation(summary = "删除素材（软删 status=deleted）")
    public Result<Void> delete(@PathVariable Long id, HttpServletRequest req) {
        assetService.delete(id, openid(req));
        return Result.ok();
    }

    @PostMapping("/{id}/deploy")
    @Operation(summary = "下发素材到设备（走指令通道，5s 等 ACK）")
    public Result<Map<String, Object>> deploy(@PathVariable Long id, @RequestBody Map<String, Object> body,
                                              HttpServletRequest req) {
        return Result.ok(assetService.deploy(id, openid(req), body));
    }
}