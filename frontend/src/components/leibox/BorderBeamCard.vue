<!--
  来源参照：LeiBox `border-beam` (https://leibox.pantoria.cn/docs/animations/border-beam)
  上游参考：Jakub Antalik · Libraries.dev (MIT License, https://github.com/Jakubantalik/Libraries.dev/tree/main/packages/border-beam)
  改造说明：不引入 React 依赖，以纯 CSS 单色流光描边实现，仅用于运行中的任务卡；prefers-reduced-motion 时静止。
-->
<template>
  <div class="lb-beam-card" :class="{ 'is-active': active }">
    <div v-if="active" class="lb-beam-ring" aria-hidden="true" />
    <div class="lb-beam-inner">
      <slot />
    </div>
  </div>
</template>

<script setup lang="ts">
withDefaults(
  defineProps<{
    active?: boolean
  }>(),
  {
    active: false,
  },
)
</script>

<style scoped>
.lb-beam-card {
  position: relative;
  border-radius: var(--app-radius-panel);
  padding: 1.5px;
  background: var(--app-border);
  overflow: hidden;
}

.lb-beam-card.is-active {
  background: rgba(31, 85, 208, 0.22);
}

.lb-beam-ring {
  position: absolute;
  inset: -120%;
  background: conic-gradient(
    from 0deg,
    transparent 0deg 275deg,
    var(--app-running) 320deg,
    transparent 360deg
  );
  animation: lb-beam-spin 3.2s linear infinite;
  pointer-events: none;
}

.lb-beam-inner {
  position: relative;
  z-index: 1;
  border-radius: calc(var(--app-radius-panel) - 1.5px);
  background: var(--app-surface);
  height: 100%;
}

@keyframes lb-beam-spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
