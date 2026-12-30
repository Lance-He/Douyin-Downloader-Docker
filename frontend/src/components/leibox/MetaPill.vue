<!--
  来源参照：LeiBox `stacked-metadata` (https://leibox.pantoria.cn/docs/animations/stacked-metadata)
  设计参考：Gabriel (https://x.com/gabriell_lab/status/2117611847805272267/video/1)
  改造说明：采用中性灰小胶囊标签样式；不做叠放遮挡，确保任务列表与订阅行次要信息直接清晰可见。
-->
<template>
  <span class="lb-meta-pill num-tabular" :class="`tone-${tone}`" :title="title">
    <slot />
  </span>
</template>

<script setup lang="ts">
withDefaults(
  defineProps<{
    tone?: 'neutral' | 'running' | 'success' | 'warning' | 'danger'
    title?: string
  }>(),
  {
    tone: 'neutral',
    title: undefined,
  },
)
</script>

<style scoped>
.lb-meta-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 22px;
  padding: 0 9px;
  border-radius: var(--app-radius-pill);
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
}

.tone-neutral {
  background: var(--app-surface-muted);
  color: var(--app-text-secondary);
}

.tone-running {
  background: var(--app-running-bg);
  color: var(--app-running);
}

.tone-success {
  background: var(--app-success-bg);
  color: var(--app-success);
}

.tone-warning {
  background: var(--app-warning-bg);
  color: var(--app-warning);
}

.tone-danger {
  background: var(--app-danger-bg);
  color: var(--app-danger);
}
</style>
