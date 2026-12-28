package com.iot.devicebridge.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.iot.devicebridge.entity.Asset;
import org.apache.ibatis.annotations.Mapper;

@Mapper
public interface AssetMapper extends BaseMapper<Asset> {
}
