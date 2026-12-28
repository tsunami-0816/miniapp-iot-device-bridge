package com.iot.devicebridge;

import com.iot.devicebridge.common.ErrorCode;
import org.junit.jupiter.api.Test;

import java.util.HashSet;
import java.util.Set;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

/** T25 单元测试：统一错误码（12 个业务错误码 + 0=OK）与 HTTP 映射。 */
class ErrorCodeTest {

    @Test
    void hasExactlyTwelveBusinessCodesPlusOk() {
        assertEquals(13, ErrorCode.values().length);
        long business = java.util.Arrays.stream(ErrorCode.values()).filter(e -> e != ErrorCode.OK).count();
        assertEquals(12, business);
    }

    @Test
    void codesAreUnique() {
        Set<Integer> codes = new HashSet<>();
        for (ErrorCode e : ErrorCode.values()) {
            assertTrue(codes.add(e.code()), "重复 code: " + e.code());
        }
    }

    @Test
    void okIsZeroAndHttp200() {
        assertEquals(0, ErrorCode.OK.code());
        assertEquals(200, ErrorCode.OK.httpStatus());
    }

    @Test
    void httpStatusMappingIsAlignedWithContract() {
        assertEquals(400, ErrorCode.INVALID_PARAM.httpStatus());
        assertEquals(401, ErrorCode.UNAUTHORIZED.httpStatus());
        assertEquals(403, ErrorCode.FORBIDDEN.httpStatus());
        assertEquals(404, ErrorCode.NOT_FOUND.httpStatus());
        assertEquals(409, ErrorCode.CONFLICT.httpStatus());
        assertEquals(400, ErrorCode.ASSET_UNSUPPORTED.httpStatus());
        assertEquals(500, ErrorCode.INTERNAL_ERROR.httpStatus());
        // 设备/指令/OTA 业务失败：HTTP 200 + code != 0
        assertEquals(200, ErrorCode.DEVICE_OFFLINE.httpStatus());
        assertEquals(200, ErrorCode.DEVICE_CRED_INVALID.httpStatus());
        assertEquals(200, ErrorCode.PROVISION_TIMEOUT.httpStatus());
        assertEquals(200, ErrorCode.CMD_TIMEOUT.httpStatus());
        assertEquals(200, ErrorCode.OTA_CHECKSUM_MISMATCH.httpStatus());
    }

    @Test
    void businessCodeNumbersMatchArchitectureSection62() {
        assertEquals(1001, ErrorCode.INVALID_PARAM.code());
        assertEquals(1002, ErrorCode.UNAUTHORIZED.code());
        assertEquals(1003, ErrorCode.FORBIDDEN.code());
        assertEquals(1004, ErrorCode.NOT_FOUND.code());
        assertEquals(1005, ErrorCode.CONFLICT.code());
        assertEquals(2001, ErrorCode.DEVICE_OFFLINE.code());
        assertEquals(2002, ErrorCode.DEVICE_CRED_INVALID.code());
        assertEquals(2003, ErrorCode.PROVISION_TIMEOUT.code());
        assertEquals(3001, ErrorCode.CMD_TIMEOUT.code());
        assertEquals(4001, ErrorCode.ASSET_UNSUPPORTED.code());
        assertEquals(5001, ErrorCode.OTA_CHECKSUM_MISMATCH.code());
        assertEquals(5002, ErrorCode.INTERNAL_ERROR.code());
    }

    @Test
    void messagesAreNonBlank() {
        for (ErrorCode e : ErrorCode.values()) {
            assertFalse(e.message() == null || e.message().isBlank(), "空消息: " + e.name());
        }
    }
}