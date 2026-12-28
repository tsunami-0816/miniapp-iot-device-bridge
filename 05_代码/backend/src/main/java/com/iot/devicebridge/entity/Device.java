package com.iot.devicebridge.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import java.time.LocalDateTime;

/** device 表实体（字段与 sql/init.sql 一一对应，public 字段供 MyBatis-Plus/Jackson 直接读写）。 */
@TableName("device")
public class Device {
    @TableId(type = IdType.AUTO)
    public Long id;
    public String sn;
    public String model;
    public String firmwareVer;
    public Integer online;
    /** DB 列名 signal_strength（signal 是 MySQL 保留字，实体字段避开）。 */
    public Integer signalStrength;
    public Integer battery;
    public Long currentAssetId;
    public String ownerOpenid;
    public LocalDateTime lastSeen;
    public LocalDateTime createdAt;
    public LocalDateTime updatedAt;
}