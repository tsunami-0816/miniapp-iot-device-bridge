package com.iot.devicebridge.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import java.time.LocalDateTime;

/** asset_anim 表实体（字段与 sql/init.sql 一一对应，public 字段供 MyBatis-Plus/Jackson 直接读写）。 */
@TableName("asset_anim")
public class AssetAnim {
    @TableId(type = IdType.AUTO)
    public Long id;
    public Long assetId;
    public String animType;
    public Integer durationMs;
    public String params;
    public LocalDateTime createdAt;
    public LocalDateTime updatedAt;
}
