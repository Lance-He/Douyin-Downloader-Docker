<!--
  来源参照：LeiBox `fluid-tooltip` (https://leibox.pantoria.cn/docs/animations/fluid-tooltip)
  改造说明：保留黑色胶囊随 64px 紧凑侧栏图标平滑跟随移动的体验，以纯 Vue 3 + CSS 独立实现，不引入 GSAP。
-->
<template>
  <Teleport to="body">
    <div
      v-if="visible && label"
      class="lb-fluid-tooltip"
      role="tooltip"
      :style="tooltipStyle"
    >
      <span class="lb-fluid-tooltip-text">{{ label }}</span>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{
  visible: boolean
  label: string
  x: number
  y: number
}>()

const tooltipStyle = computed(() => ({
  transform: `translate3d(${Math.round(props.x)}px, ${Math.round(props.y)}px, 0) translateY(-50%)`,
}))
</script>

<style scoped>
.lb-fluid-tooltip {
  position: fixed;
  top: 0;
  left: 0;
  z-index: 3000;
  padding: 6px 12px;
  border-radius: var(--app-radius-pill);
  background: #1a1a1c;
  color: #f1f1ef;
  font-size: 12px;
  font-weight: 500;
  line-height: 1.3;
  white-space: nowrap;
  pointer-events: none;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.22);
  transition: transform var(--app-spring), opacity var(--app-transition);
}

html.dark .lb-fluid-tooltip {
  background: #f1f1ef;
  color: #1a1a1c;
}
</style>
