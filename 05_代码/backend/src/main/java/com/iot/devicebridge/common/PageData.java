package com.iot.devicebridge.common;

import java.util.List;

/** 统一分页结构：data = {items,total,page,size}（与架构 §6.1 一致）。 */
public class PageData<T> {
    public List<T> items;
    public long total;
    public int page;
    public int size;

    public PageData() {
    }

    public PageData(List<T> items, long total, int page, int size) {
        this.items = items;
        this.total = total;
        this.page = page;
        this.size = size;
    }

    /** page 从 1 开始，size 限制 1..100（越界由调用方抛 1001）。 */
    public static void checkPage(int page, int size) {
        if (page < 1 || size < 1 || size > 100) {
            throw new BizException(ErrorCode.INVALID_PARAM, "page 需 >=1，size 需在 1..100");
        }
    }
}