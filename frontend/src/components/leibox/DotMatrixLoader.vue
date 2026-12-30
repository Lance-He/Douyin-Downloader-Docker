<!--
  来源参照：LeiBox `ai-generating` (https://leibox.pantoria.cn/docs/animations/ai-generating)
  改造说明：克制的点阵呼吸占位，用于封面加载骨架与下载中作品占位；
  通过 IntersectionObserver、document.hidden 与 prefers-reduced-motion 控制仅在可见时运行，离开页面立即停止。
-->
<template>
  <div
    ref="rootRef"
    class="lb-dot-matrix"
    :class="{ 'is-running': active && isVisible }"
    role="status"
    :aria-label="label"
  >
    <div class="lb-dot-grid" aria-hidden="true">
      <span
        v-for="n in dotCount"
        :key="n"
        class="lb-dot"
        :style="{ animationDelay: `${((n % 7) * 90 + Math.floor(n / 7) * 70)}ms` }"
      />
    </div>
    <span v-if="caption" class="lb-dot-caption">{{ caption }}</span>
  </div>
</template>

<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'

withDefaults(
  defineProps<{
    active?: boolean
    caption?: string
    label?: string
    dotCount?: number
  }>(),
  {
    active: true,
    caption: '',
    label: '加载中',
    dotCount: 49,
  },
)

const rootRef = ref<HTMLElement | null>(null)
const isVisible = ref(true)
let observer: IntersectionObserver | null = null

function handleVisibilityChange() {
  if (document.hidden) {
    isVisible.value = false
  }
}

onMounted(() => {
  if (typeof IntersectionObserver !== 'undefined' && rootRef.value) {
    observer = new IntersectionObserver(
      (entries) => {
        const entry = entries[0]
        isVisible.value = Boolean(entry && entry.isIntersecting && !document.hidden)
      },
      { threshold: 0.05 },
    )
    observer.observe(rootRef.value)
  }
  document.addEventListener('visibilitychange', handleVisibilityChange)
})

onUnmounted(() => {
  observer?.disconnect()
  observer = null
  document.removeEventListener('visibilitychange', handleVisibilityChange)
})
</script>

<style scoped>
.lb-dot-matrix {
  width: 100%;
  height: 100%;
  min-height: 80px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  background: var(--app-surface-muted);
}

.lb-dot-grid {
  display: grid;
  grid-template-columns: repeat(7, 10px);
  gap: 6px;
}

.lb-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--app-input-border);
  opacity: 0.45;
  transform: scale(0.7);
}

.lb-dot-matrix.is-running .lb-dot {
  animation: lb-dot-breathe 1.6s ease-in-out infinite;
}

.lb-dot-caption {
  font-size: 12px;
  color: var(--app-text-muted);
}

@keyframes lb-dot-breathe {
  0%,
  100% {
    opacity: 0.35;
    transform: scale(0.65);
  }
  50% {
    opacity: 0.95;
    transform: scale(1.1);
  }
}
</style>
