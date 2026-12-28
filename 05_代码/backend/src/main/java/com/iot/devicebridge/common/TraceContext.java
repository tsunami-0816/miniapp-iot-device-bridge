package com.iot.devicebridge.common;

import org.slf4j.MDC;

import java.util.UUID;

/** traceId 上下文：入口 Filter 写入 MDC，响应体与日志统一读取。 */
public final class TraceContext {
    public static final String KEY = "traceId";

    private TraceContext() {
    }

    public static void set(String traceId) {
        MDC.put(KEY, traceId);
    }

    public static String get() {
        String t = MDC.get(KEY);
        return t == null ? "-" : t;
    }

    public static String newTraceId() {
        return UUID.randomUUID().toString().replace("-", "").substring(0, 16);
    }
}