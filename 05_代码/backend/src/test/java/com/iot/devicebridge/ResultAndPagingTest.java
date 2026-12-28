package com.iot.devicebridge;

import com.iot.devicebridge.common.BizException;
import com.iot.devicebridge.common.ErrorCode;
import com.iot.devicebridge.common.PageData;
import com.iot.devicebridge.common.Result;
import com.iot.devicebridge.common.TraceContext;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.slf4j.MDC;

import java.util.List;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

/** T25 单元测试：统一响应体、分页校验、traceId 上下文、业务异常。 */
class ResultAndPagingTest {

    @AfterEach
    void clearMdc() {
        MDC.remove(TraceContext.KEY);
    }

    @Test
    void okResultCarriesCodeZeroAndData() {
        Result<String> r = Result.ok("hello");
        assertEquals(0, r.code);
        assertEquals("OK", r.message);
        assertEquals("hello", r.data);
        assertNotNull(r.traceId);
        assertTrue(r.timestamp > 0);
    }

    @Test
    void failResultUsesDefaultMessageWhenBlank() {
        Result<Object> r = Result.fail(ErrorCode.DEVICE_OFFLINE, null);
        assertEquals(2001, r.code);
        assertEquals(ErrorCode.DEVICE_OFFLINE.message(), r.message);
        assertNull(r.data);
        Result<Object> r2 = Result.fail(ErrorCode.CONFLICT, "   ");
        assertEquals(ErrorCode.CONFLICT.message(), r2.message);
    }

    @Test
    void failResultKeepsCustomMessage() {
        Result<Object> r = Result.fail(ErrorCode.INVALID_PARAM, "brightness 需 0..100");
        assertEquals(1001, r.code);
        assertEquals("brightness 需 0..100", r.message);
    }

    @Test
    void traceIdIsPropagatedIntoResult() {
        TraceContext.set("trace-abc-123");
        assertEquals("trace-abc-123", Result.ok().traceId);
    }

    @Test
    void defaultTraceIdIsDash() {
        assertEquals("-", TraceContext.get());
    }

    @Test
    void newTraceIdIs16HexChars() {
        String t = TraceContext.newTraceId();
        assertEquals(16, t.length());
        assertTrue(t.matches("[0-9a-f]{16}"));
    }

    @Test
    void checkPageAcceptsBoundaryValues() {
        PageData.checkPage(1, 1);
        PageData.checkPage(1, 100);
        PageData.checkPage(999, 50);
    }

    @Test
    void checkPageRejectsOutOfRangeWith1001() {
        BizException e1 = assertThrows(BizException.class, () -> PageData.checkPage(0, 10));
        assertEquals(ErrorCode.INVALID_PARAM, e1.getErrorCode());
        BizException e2 = assertThrows(BizException.class, () -> PageData.checkPage(1, 0));
        assertEquals(ErrorCode.INVALID_PARAM, e2.getErrorCode());
        BizException e3 = assertThrows(BizException.class, () -> PageData.checkPage(1, 101));
        assertEquals(ErrorCode.INVALID_PARAM, e3.getErrorCode());
    }

    @Test
    void pageDataHoldsListAndMeta() {
        PageData<String> p = new PageData<>(List.of("a", "b"), 2L, 1, 10);
        assertEquals(2, p.items.size());
        assertEquals(2L, p.total);
        assertEquals(1, p.page);
        assertEquals(10, p.size);
    }

    @Test
    void bizExceptionDefaultMessageComesFromErrorCode() {
        BizException e = new BizException(ErrorCode.NOT_FOUND);
        assertEquals(ErrorCode.NOT_FOUND, e.getErrorCode());
        assertEquals(ErrorCode.NOT_FOUND.message(), e.getMessage());
    }
}