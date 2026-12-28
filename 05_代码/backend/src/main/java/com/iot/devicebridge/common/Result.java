package com.iot.devicebridge.common;

import com.fasterxml.jackson.annotation.JsonInclude;

import java.time.Instant;

/**
 * 统一响应体 {code,message,data,traceId,timestamp}。业务错误也走该结构（HTTP 按错误码映射）。
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public class Result<T> {
    public int code;
    public String message;
    public T data;
    public String traceId;
    public long timestamp;

    public Result() {
    }

    public Result(int code, String message, T data, String traceId, long timestamp) {
        this.code = code;
        this.message = message;
        this.data = data;
        this.traceId = traceId;
        this.timestamp = timestamp;
    }

    public static <T> Result<T> ok(T data) {
        return new Result<>(0, "OK", data, TraceContext.get(), Instant.now().toEpochMilli());
    }

    public static <T> Result<T> ok() {
        return ok(null);
    }

    public static <T> Result<T> fail(ErrorCode ec, String message) {
        return new Result<>(ec.code(), message == null || message.isBlank() ? ec.message() : message, null,
                TraceContext.get(), Instant.now().toEpochMilli());
    }
}