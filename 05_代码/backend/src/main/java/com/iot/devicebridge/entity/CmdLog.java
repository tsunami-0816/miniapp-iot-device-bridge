package com.iot.devicebridge.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import java.time.LocalDateTime;

/** cmd_log 表实体（字段与 sql/init.sql 一一对应，public 字段供 MyBatis-Plus/Jackson 直接读写）。 */
@TableName("cmd_log")
public class CmdLog {
    @TableId(type = IdType.AUTO)
    public Long id;
    public String messageId;
    public Long deviceId;
    public String cmdType;
    public String payload;
    public String status;
    public Integer retry;
    public LocalDateTime ackAt;
    public LocalDateTime createdAt;
    public LocalDateTime updatedAt;
}
