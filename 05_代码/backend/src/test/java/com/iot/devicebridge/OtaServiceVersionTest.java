package com.iot.devicebridge;

import com.iot.devicebridge.service.OtaService;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

/** 5.5 返工 I-08：OTA 语义化版本号比较（只升级到更高版本，不降级）。 */
class OtaServiceVersionTest {

    @Test
    void numericNotLexical() {
        assertTrue(OtaService.compareVer("1.10.0", "1.9.9") > 0);
        assertTrue(OtaService.compareVer("1.2.10", "1.2.9") > 0);
        assertEquals(0, OtaService.compareVer("1.59.749", "1.59.749"));
        assertTrue(OtaService.compareVer("1.59.749", "1.59.750") < 0);
    }

    @Test
    void currentNewerThanCandidateIsNegative() {
        assertTrue(OtaService.compareVer("1.60.750", "1.59.749") > 0);
        assertTrue(OtaService.compareVer("1.0.0", "1.0.1") < 0);
    }

    @Test
    void nullOrBlankTreatedAsZero() {
        assertEquals(0, OtaService.compareVer(null, "0.0.0"));
        assertTrue(OtaService.compareVer("1.0.0", null) > 0);
        assertTrue(OtaService.compareVer("0.0.1", "") > 0);
    }
}