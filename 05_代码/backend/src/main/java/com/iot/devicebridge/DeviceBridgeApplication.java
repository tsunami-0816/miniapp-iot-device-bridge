package com.iot.devicebridge;

import org.mybatis.spring.annotation.MapperScan;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.scheduling.annotation.EnableScheduling;

/**
 * miniapp-iot-device-bridge 后端启动类。
 * 分层：接入层（controller/config/ws）→ 服务层（service）→ 计算层（task/util）→ 存储层（mapper/entity/sql）→ 运维层（actuator）。
 */
@SpringBootApplication
@EnableScheduling
@MapperScan("com.iot.devicebridge.mapper")
public class DeviceBridgeApplication {

    public static void main(String[] args) {
        SpringApplication.run(DeviceBridgeApplication.class, args);
    }
}