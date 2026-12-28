package com.iot.devicebridge;

import com.iot.devicebridge.service.AuthService;
import com.iot.devicebridge.util.CryptoUtil;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

/** T25 单元测试：mock code2session 的确定性 openid（seed 设备归属 mock_openid_38811c92）。 */
class AuthServiceMockOpenidTest {

    @Test
    void openidHasMockPrefixAnd8HexChars() {
        String openid = AuthService.mockOpenid("dev001");
        assertTrue(openid.matches("mock_openid_[0-9a-f]{8}"), openid);
    }

    @Test
    void openidIsDeterministicForSameCode() {
        assertEquals(AuthService.mockOpenid("wx-code-xyz"), AuthService.mockOpenid("wx-code-xyz"));
    }

    @Test
    void differentCodesProduceDifferentOpenids() {
        assertNotEquals(AuthService.mockOpenid("code-A"), AuthService.mockOpenid("code-B"));
    }

    @Test
    void openidMatchesSha256Derivation() {
        String code = "dev001";
        assertEquals("mock_openid_" + CryptoUtil.sha256Hex(code).substring(0, 8), AuthService.mockOpenid(code));
    }
}