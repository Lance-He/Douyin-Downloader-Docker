<template>
  <img
    :src="logoSrc"
    :width="numericSize"
    :height="numericSize"
    :style="{ width: cssSize, height: cssSize }"
    :alt="decorative ? '' : label"
    :aria-hidden="decorative ? 'true' : undefined"
    class="app-logo"
    draggable="false"
  />
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { appState } from '@/state/appState'

const props = withDefaults(
  defineProps<{
    size?: number | string
    decorative?: boolean
    label?: string
  }>(),
  {
    size: 32,
    decorative: true,
    label: '抖音订阅下载器',
  },
)

const logoSrc = computed(() => (appState.isDark ? '/logo-dark.svg' : '/logo.svg'))

const numericSize = computed(() => {
  const n = typeof props.size === 'number' ? props.size : Number.parseInt(props.size, 10)
  return Number.isFinite(n) && n > 0 ? n : 32
})

const cssSize = computed(() =>
  typeof props.size === 'number' ? `${props.size}px` : props.size,
)
</script>

<style scoped>
.app-logo {
  display: inline-block;
  flex-shrink: 0;
  object-fit: contain;
  user-select: none;
  vertical-align: middle;
}
</style>
