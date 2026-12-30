<!--
  来源参照：LeiBox `glass-tab-menu` (https://leibox.pantoria.cn/docs/animations/glass-tab-menu)
  设计参考：solutionb (https://x.com/SolutionB2u/status/2113575003341881728/video/1)
  改造说明：保留胶囊底 + 弹性滑动选中块交互，以纯 Vue 3 + CSS 独立实现，支持横向分段/页签与移动端磨砂底栏。
-->
<template>
  <div
    ref="trackRef"
    class="lb-segmented"
    :class="[
      `size-${size}`,
      {
        'is-block': block,
        'is-glass': glass,
        'is-vertical': vertical,
      },
    ]"
    :role="role"
    :aria-label="ariaLabel"
  >
    <span
      v-if="indicatorStyle.ready"
      class="lb-segmented-indicator"
      aria-hidden="true"
      :style="indicatorCss"
    />

    <button
      v-for="(item, idx) in items"
      :key="String(item.value)"
      :ref="(el) => setItemRef(el, idx)"
      type="button"
      class="lb-segmented-item"
      :class="{
        active: item.value === modelValue,
        'touch-target': size === 'md',
      }"
      :role="role === 'tablist' ? 'tab' : 'radio'"
      :aria-selected="role === 'tablist' ? item.value === modelValue : undefined"
      :aria-checked="role !== 'tablist' ? item.value === modelValue : undefined"
      :disabled="item.disabled"
      @click="selectItem(item)"
    >
      <slot name="item" :item="item" :active="item.value === modelValue">
        <span class="lb-segmented-label">{{ item.label }}</span>
        <span v-if="item.count !== undefined" class="lb-segmented-count num-tabular">
          {{ item.count }}
        </span>
        <span
          v-if="item.dot"
          class="lb-segmented-dot"
          :class="`dot-${item.dot}`"
          aria-hidden="true"
        />
      </slot>
    </button>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch, type ComponentPublicInstance } from 'vue'

export interface SegmentedPillItem<T extends string | number = string> {
  value: T
  label: string
  count?: number | string
  dot?: 'danger' | 'warning' | 'running' | null
  disabled?: boolean
}

const props = withDefaults(
  defineProps<{
    modelValue: string | number
    items: SegmentedPillItem<string | number>[]
    size?: 'sm' | 'md'
    block?: boolean
    glass?: boolean
    vertical?: boolean
    role?: 'tablist' | 'radiogroup'
    ariaLabel?: string
  }>(),
  {
    size: 'md',
    block: false,
    glass: false,
    vertical: false,
    role: 'tablist',
    ariaLabel: '分段选择',
  },
)

const emit = defineEmits<{
  'update:modelValue': [value: string | number]
  change: [value: string | number]
}>()

const trackRef = ref<HTMLElement | null>(null)
const itemEls = ref<(HTMLElement | null)[]>([])

const indicatorStyle = reactive({
  ready: false,
  x: 0,
  y: 0,
  width: 0,
  height: 0,
})

const indicatorCss = computed(() => ({
  transform: `translate3d(${indicatorStyle.x}px, ${indicatorStyle.y}px, 0)`,
  width: `${indicatorStyle.width}px`,
  height: `${indicatorStyle.height}px`,
}))

function setItemRef(el: Element | ComponentPublicInstance | null, idx: number) {
  itemEls.value[idx] = el instanceof HTMLElement ? el : null
}

function updateIndicator() {
  const track = trackRef.value
  if (!track) return
  const idx = props.items.findIndex((i) => i.value === props.modelValue)
  const activeEl = idx >= 0 ? itemEls.value[idx] : null
  if (!activeEl) {
    indicatorStyle.ready = false
    return
  }
  indicatorStyle.x = activeEl.offsetLeft
  indicatorStyle.y = activeEl.offsetTop
  indicatorStyle.width = activeEl.offsetWidth
  indicatorStyle.height = activeEl.offsetHeight
  indicatorStyle.ready = activeEl.offsetWidth > 0 && activeEl.offsetHeight > 0
}

function selectItem(item: SegmentedPillItem<string | number>) {
  if (item.disabled || item.value === props.modelValue) return
  emit('update:modelValue', item.value)
  emit('change', item.value)
}

let ro: ResizeObserver | null = null

onMounted(() => {
  void nextTick(updateIndicator)
  if (typeof ResizeObserver !== 'undefined' && trackRef.value) {
    ro = new ResizeObserver(() => updateIndicator())
    ro.observe(trackRef.value)
  }
})

onUnmounted(() => {
  ro?.disconnect()
  ro = null
})

watch(
  () => [props.modelValue, props.items.length, props.vertical],
  () => {
    void nextTick(updateIndicator)
  },
)
</script>

<style scoped>
.lb-segmented {
  position: relative;
  display: inline-flex;
  align-items: center;
  padding: 4px;
  gap: 2px;
  border-radius: var(--app-radius-pill);
  background: var(--app-surface-muted);
  border: 1px solid var(--app-border);
  max-width: 100%;
}

.lb-segmented.is-block {
  display: flex;
  width: 100%;
}

.lb-segmented.is-vertical {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  border-radius: var(--app-radius-panel);
  padding: 6px;
}

.lb-segmented.is-glass {
  background: var(--app-glass-solid);
}

@supports (backdrop-filter: blur(12px)) {
  .lb-segmented.is-glass {
    background: var(--app-glass-bg);
    backdrop-filter: blur(16px);
    -webkit-backdrop-filter: blur(16px);
  }
}

.lb-segmented-indicator {
  position: absolute;
  top: 0;
  left: 0;
  border-radius: var(--app-radius-pill);
  background: var(--app-surface);
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.08), 0 1px 2px rgba(0, 0, 0, 0.04);
  transition: transform var(--app-spring), width var(--app-spring), height var(--app-spring);
  pointer-events: none;
  z-index: 0;
}

html.dark .lb-segmented-indicator {
  background: var(--app-surface-overlay);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.08), 0 2px 8px rgba(0, 0, 0, 0.35);
}

.lb-segmented.is-vertical .lb-segmented-indicator {
  border-radius: 14px;
}

.lb-segmented-item {
  position: relative;
  z-index: 1;
  border: 0;
  background: transparent;
  color: var(--app-text-secondary);
  border-radius: var(--app-radius-pill);
  cursor: pointer;
  font-weight: 500;
  white-space: nowrap;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  transition: color var(--app-transition);
}

.lb-segmented.is-block .lb-segmented-item {
  flex: 1;
}

.lb-segmented.is-vertical .lb-segmented-item {
  justify-content: space-between;
  border-radius: 14px;
  width: 100%;
  text-align: left;
}

.size-sm .lb-segmented-item {
  height: 28px;
  padding: 0 12px;
  font-size: 12px;
}

.size-md .lb-segmented-item {
  height: 36px;
  padding: 0 14px;
  font-size: 13px;
}

.lb-segmented-item:hover:not(:disabled) {
  color: var(--app-text);
}

.lb-segmented-item.active {
  color: var(--app-text);
  font-weight: 600;
}

.lb-segmented-item:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.lb-segmented-count {
  font-size: 11px;
  color: var(--app-text-muted);
}

.lb-segmented-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex-shrink: 0;
}

.dot-danger {
  background: var(--app-danger);
}

.dot-warning {
  background: var(--app-warning);
}

.dot-running {
  background: var(--app-running);
}
</style>
