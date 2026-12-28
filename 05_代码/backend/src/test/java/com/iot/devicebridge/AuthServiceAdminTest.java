package com.iot.devicebridge;

import com.iot.devicebridge.service.AuthService;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

/** 5.5 返工 I-04：管理员 openid 白名单判定（OTA 固件上传 1003 的依据）。 */
class AuthServiceAdminTest {

    private AuthService svc(String admins) {
        return new AuthService(null, true, 7, admins);
    }

    @Test
    void defaultDemoAdminIsSeedOwner() {
        AuthService s = svc(AuthService.DEFAULT_ADMIN_OPENIDS);
        assertTrue(s.isAdmin("mock_openid_38811c92"));
        assertFalse(s.isAdmin("mock_openid_d542c374"));
    }

    @Test
    void multipleAdminsCommaSeparatedWithSpaces() {
        AuthService s = svc(" mock_openid_38811c92 , mock_openid_d542c374 ");
        assertTrue(s.isAdmin("mock_openid_d542c374"));
        assertTrue(s.isAdmin("mock_openid_38811c92"));
    }

    @Test
    void nullAndUnknownAreNotAdmin() {
        AuthService s = svc("");
        assertFalse(s.isAdmin(null));
        assertFalse(s.isAdmin("mock_openid_xxxxxxxx"));
    }
}