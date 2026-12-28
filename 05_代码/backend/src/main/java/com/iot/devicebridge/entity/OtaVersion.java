package com.iot.devicebridge.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import java.time.LocalDateTime;

/** ota_version 表实体（字段与 sql/init.sql 一一对应，public 字段供 MyBatis-Plus/Jackson 直接读写）。 */
@TableName("ota_version")
public class OtaVersion {
    @TableId(type = IdType.AUTO)
    public Long id;
    public String ver;
    public String packagePath;
    public String sha256;
    public Integer chunkSize;
    public Integer chunkTotal;
    public String grayList;
    public String releaseNote;
    public String status;
    public LocalDateTime createdAt;
    public LocalDateTime updatedAt;
}
