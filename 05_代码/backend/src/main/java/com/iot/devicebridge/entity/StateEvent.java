package com.iot.devicebridge.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import java.time.LocalDateTime;

/** state_event 表实体（字段与 sql/init.sql 一一对应，public 字段供 MyBatis-Plus/Jackson 直接读写）。 */
@TableName("state_event")
public class StateEvent {
    @TableId(type = IdType.AUTO)
    public Long id;
    public Long deviceId;
    public String event;
    public String payload;
    public Long seq;
    public LocalDateTime ts;
    public LocalDateTime createdAt;
}
