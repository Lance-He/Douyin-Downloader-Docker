<template>
  <el-drawer
    :model-value="modelValue"
    direction="btt"
    size="auto"
    :show-close="false"
    :destroy-on-close="destroyOnClose"
    class="app-bottom-sheet app-sheet-surface"
    @update:model-value="(val: boolean) => $emit('update:modelValue', val)"
  >
    <template v-if="title" #header>
      <div class="bottom-sheet-header">
        <span class="bottom-sheet-title">{{ title }}</span>
        <button
          type="button"
          class="sheet-close-btn touch-target"
          aria-label="关闭"
          @click="$emit('update:modelValue', false)"
        >
          <el-icon><Close /></el-icon>
        </button>
      </div>
    </template>
    <div class="bottom-sheet-body">
      <slot />
    </div>
    <template v-if="$slots.footer" #footer>
      <div class="dialog-footer-actions">
        <slot name="footer" />
      </div>
    </template>
  </el-drawer>
</template>

<script setup lang="ts">
import { onUnmounted, watch } from 'vue'
import { Close } from '@element-plus/icons-vue'
import { lockPageScroll } from '@/utils/scrollLock'

const props = withDefaults(
  defineProps<{
    modelValue: boolean
    title?: string
    destroyOnClose?: boolean
  }>(),
  {
    title: '',
    destroyOnClose: false,
  },
)

defineEmits<{
  'update:modelValue': [value: boolean]
}>()

let unlockScroll: (() => void) | null = null

watch(
  () => props.modelValue,
  (open) => {
    if (open) {
      if (!unlockScroll) unlockScroll = lockPageScroll()
    } else if (unlockScroll) {
      unlockScroll()
      unlockScroll = null
    }
  },
  { immediate: true },
)

onUnmounted(() => {
  unlockScroll?.()
  unlockScroll = null
})
</script>

<style scoped>
.bottom-sheet-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
}

.bottom-sheet-title {
  font-size: 16px;
  font-weight: 600;
  color: var(--app-text);
}

.sheet-close-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--app-text-secondary);
  cursor: pointer;
}

.bottom-sheet-body {
  max-height: 70vh;
  overflow-y: auto;
}

.dialog-footer-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
}
</style>

<style>
.app-bottom-sheet.el-drawer.btt {
  height: auto !important;
  max-height: 85vh !important;
  border-radius: var(--app-radius-sheet) var(--app-radius-sheet) 0 0 !important;
}

.app-bottom-sheet .el-drawer__header {
  margin-bottom: 0;
  padding: 12px calc(16px + env(safe-area-inset-right, 0px)) 10px calc(16px + env(safe-area-inset-left, 0px));
  border-bottom: 1px solid var(--app-border);
}

.app-bottom-sheet .el-drawer__body {
  padding: 12px calc(16px + env(safe-area-inset-right, 0px)) calc(16px + env(safe-area-inset-bottom, 0px))
    calc(16px + env(safe-area-inset-left, 0px));
}

.app-bottom-sheet .el-drawer__footer {
  padding: 12px calc(16px + env(safe-area-inset-right, 0px)) calc(12px + env(safe-area-inset-bottom, 0px))
    calc(16px + env(safe-area-inset-left, 0px));
  border-top: 1px solid var(--app-border);
}
</style>
