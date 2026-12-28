package com.iot.devicebridge.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import java.time.LocalDateTime;

/** device_log 表实体（字段与 sql/init.sql 一一对应，public 字段供 MyBatis-Plus/Jackson 直接读写）。 */
@TableName("device_log")
public class DeviceLog {
    @TableId(type = IdType.AUTO)
    public Long id;
    public Long deviceId;
    public String level;
    public String event;
    public String detail;
    public LocalDateTime createdAt;
}
