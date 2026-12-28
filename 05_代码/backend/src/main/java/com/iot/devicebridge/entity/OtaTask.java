package com.iot.devicebridge.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import java.time.LocalDateTime;

/** ota_task 表实体（字段与 sql/init.sql 一一对应，public 字段供 MyBatis-Plus/Jackson 直接读写）。 */
@TableName("ota_task")
public class OtaTask {
    @TableId(type = IdType.AUTO)
    public Long id;
    public String taskId;
    public Long deviceId;
    public Long versionId;
    public Integer confirmedChunk;
    public String status;
    public String errorMsg;
    public String fromVer;
    public LocalDateTime createdAt;
    public LocalDateTime updatedAt;
}
