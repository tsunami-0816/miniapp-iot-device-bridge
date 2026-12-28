package com.iot.devicebridge.config;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.servlet.config.annotation.CorsRegistry;
import org.springframework.web.servlet.config.annotation.InterceptorRegistry;
import org.springframework.web.servlet.config.annotation.ResourceHandlerRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

import java.nio.file.Paths;

/** MVC 配置：登录态拦截范围 + 白名单 + 本地跨域 + /files/assets/** 素材只读静态映射。 */
@Configuration
public class WebConfig implements WebMvcConfigurer {
    private final AuthInterceptor authInterceptor;
    private final String dataDir;

    public WebConfig(AuthInterceptor authInterceptor, @Value("${app.data-dir:./data}") String dataDir) {
        this.authInterceptor = authInterceptor;
        this.dataDir = dataDir;
    }

    @Override
    public void addInterceptors(InterceptorRegistry registry) {
        registry.addInterceptor(authInterceptor)
                .addPathPatterns("/api/**")
                .excludePathPatterns(
                        "/api/health",
                        "/api/auth/login",
                        "/api/devices/provision",
                        "/error"
                );
    }

    @Override
    public void addCorsMappings(CorsRegistry registry) {
        registry.addMapping("/**")
                .allowedOriginPatterns("*")
                .allowedMethods("GET", "POST", "PUT", "DELETE", "OPTIONS")
                .allowedHeaders("*")
                .exposedHeaders("X-Trace-Id")
                .maxAge(3600);
    }

    @Override
    public void addResourceHandlers(ResourceHandlerRegistry registry) {
        String assetsLocation = Paths.get(dataDir, "assets").toAbsolutePath().normalize().toUri().toString();
        if (!assetsLocation.endsWith("/")) {
            assetsLocation = assetsLocation + "/";
        }
        registry.addResourceHandler("/files/assets/**").addResourceLocations(assetsLocation);
    }
}