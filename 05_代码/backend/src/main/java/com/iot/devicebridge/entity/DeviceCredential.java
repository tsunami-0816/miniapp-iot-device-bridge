package com.iot.devicebridge.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import java.time.LocalDateTime;

/** device_credential 表实体（字段与 sql/init.sql 一一对应，public 字段供 MyBatis-Plus/Jackson 直接读写）。 */
@TableName("device_credential")
public class DeviceCredential {
    @TableId(type = IdType.AUTO)
    public Long id;
    public Long deviceId;
    public String secretHash;
    public LocalDateTime issuedAt;
    public LocalDateTime expireAt;
    public String status;
    public LocalDateTime createdAt;
    public LocalDateTime updatedAt;
}
