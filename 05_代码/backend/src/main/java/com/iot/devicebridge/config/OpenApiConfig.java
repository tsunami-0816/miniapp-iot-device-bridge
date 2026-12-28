package com.iot.devicebridge.config;

import io.swagger.v3.oas.models.Components;
import io.swagger.v3.oas.models.OpenAPI;
import io.swagger.v3.oas.models.info.Info;
import io.swagger.v3.oas.models.security.SecurityRequirement;
import io.swagger.v3.oas.models.security.SecurityScheme;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/** OpenAPI 3 文档：/v3/api-docs，Swagger UI：/swagger-ui.html（本地演示直连，不上公网）。 */
@Configuration
public class OpenApiConfig {

    @Bean
    public OpenAPI deviceBridgeOpenApi() {
        return new OpenAPI()
                .info(new Info().title("miniapp-iot-device-bridge API").version("1.0.0")
                        .description("智能屏 + 小程序设备桥接后端：配网、设备详情、素材、OTA。统一返回 {code,message,data,traceId,timestamp}"))
                .components(new Components().addSecuritySchemes("bearerAuth",
                        new SecurityScheme().type(SecurityScheme.Type.HTTP).scheme("bearer").bearerFormat("token")))
                .addSecurityItem(new SecurityRequirement().addList("bearerAuth"));
    }
}