package com.iot.devicebridge;

import com.iot.devicebridge.util.CryptoUtil;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

/** T25 单元测试：本地摘要工具（SHA-256 / HMAC-SHA256 / 随机十六进制）。 */
class CryptoUtilTest {

    @Test
    void sha256HexMatchesKnownVectors() {
        assertEquals("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad", CryptoUtil.sha256Hex("abc"));
        assertEquals("e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", CryptoUtil.sha256Hex(""));
    }

    @Test
    void sha256HexBytesEqualsTextForUtf8() {
        String s = "dev001-中文-UTF8";
        assertEquals(CryptoUtil.sha256Hex(s), CryptoUtil.sha256Hex(s.getBytes(java.nio.charset.StandardCharsets.UTF_8)));
    }

    @Test
    void hmacSha256HexMatchesRfc4231StyleVector() {
        assertEquals("f7bc83f430538424b13298e6aa6fb143ef4d59a14946175997479dbc2d1a3cd8",
                CryptoUtil.hmacSha256Hex("key", "The quick brown fox jumps over the lazy dog"));
    }

    @Test
    void hmacIsKeySensitive() {
        assertNotEquals(CryptoUtil.hmacSha256Hex("k1", "payload"), CryptoUtil.hmacSha256Hex("k2", "payload"));
    }

    @Test
    void randomHexHasRequestedLengthAndIsLowercaseHex() {
        String a = CryptoUtil.randomHex(16);
        String b = CryptoUtil.randomHex(16);
        assertEquals(32, a.length());
        assertTrue(a.matches("[0-9a-f]{32}"));
        assertNotEquals(a, b);
        assertEquals(6, CryptoUtil.randomHex(3).length());
    }
}