// components/device-card — 设备卡片（D-10）
// props: device(Object)；事件: tap（detail={sn}）；slot: 默认插槽（操作区，由页面传入）。
// 防呆：device 缺字段用占位符；快速连点 600ms 去重，避免重复 navigateTo。
Component({
  properties: {
    device: { type: Object, value: {} }
  },
  methods: {
    // 操作区插槽的点击不冒泡到整卡（避免点「详情」又触发卡片跳转）
    noop() {},
    onTap() {
      if (this.__tapping) return;
      this.__tapping = true;
      setTimeout(() => { this.__tapping = false; }, 600);
      const sn = this.data.device && this.data.device.sn;
      this.triggerEvent('tap', { sn: sn });
    }
  }
});