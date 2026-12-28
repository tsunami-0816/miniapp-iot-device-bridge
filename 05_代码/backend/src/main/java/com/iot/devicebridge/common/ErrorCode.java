package com.iot.devicebridge.common;

/**
 * 统一错误码（12 个业务错误码 + 0=OK），与架构 §6.2 一一对应。
 * 业务失败 HTTP 仍 200 + code != 0；参数/鉴权等按 {@link #httpStatus()} 返回对应 HTTP 状态。
 */
public enum ErrorCode {
    OK(0, 200, "OK"),
    INVALID_PARAM(1001, 400, "参数缺失或格式错误"),
    UNAUTHORIZED(1002, 401, "未登录或 token 失效"),
    FORBIDDEN(1003, 403, "无权访问该资源"),
    NOT_FOUND(1004, 404, "资源不存在"),
    CONFLICT(1005, 409, "状态冲突"),
    DEVICE_OFFLINE(2001, 200, "设备离线"),
    DEVICE_CRED_INVALID(2002, 200, "设备凭证或签名错误"),
    PROVISION_TIMEOUT(2003, 200, "配网超时"),
    CMD_TIMEOUT(3001, 200, "指令 ACK 超时"),
    ASSET_UNSUPPORTED(4001, 400, "素材类型或尺寸不支持"),
    OTA_CHECKSUM_MISMATCH(5001, 200, "固件校验失败，已回滚"),
    INTERNAL_ERROR(5002, 500, "服务内部错误");

    private final int code;
    private final int httpStatus;
    private final String message;

    ErrorCode(int code, int httpStatus, String message) {
        this.code = code;
        this.httpStatus = httpStatus;
        this.message = message;
    }

    public int code() {
        return code;
    }

    public int httpStatus() {
        return httpStatus;
    }

    public String message() {
        return message;
    }
}