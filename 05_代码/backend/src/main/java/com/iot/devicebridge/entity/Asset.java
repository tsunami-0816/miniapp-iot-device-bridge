package com.iot.devicebridge.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import java.time.LocalDateTime;

/** asset 表实体（字段与 sql/init.sql 一一对应，public 字段供 MyBatis-Plus/Jackson 直接读写）。 */
@TableName("asset")
public class Asset {
    @TableId(type = IdType.AUTO)
    public Long id;
    public String ownerOpenid;
    public String path;
    public String thumbPath;
    public Integer width;
    public Integer height;
    public Integer sizeBytes;
    public String ratio;
    public String status;
    public LocalDateTime createdAt;
    public LocalDateTime updatedAt;
}
