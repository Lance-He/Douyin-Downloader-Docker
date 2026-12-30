<template>
  <el-drawer
    :model-value="modelValue"
    :direction="'rtl'"
    :size="isMobile ? '100%' : width"
    :show-close="!isMobile"
    :close-on-click-modal="!dirty"
    :close-on-press-escape="true"
    :before-close="handleBeforeClose"
    :destroy-on-close="destroyOnClose"
    class="app-drawer app-sheet-surface"
    @update:model-value="onModelUpdate"
  >
    <template #header>
      <div class="drawer-header">
        <button
          v-if="isMobile"
          type="button"
          class="drawer-back-btn touch-target"
          aria-label="返回"
          @click="requestClose"
        >
          <el-icon><ArrowLeft /></el-icon>
          <span>返回</span>
        </button>
        <span class="drawer-title truncate-1">{{ title }}</span>
      </div>
    </template>

    <div class="drawer-content">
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
import { ArrowLeft } from '@element-plus/icons-vue'
import { useIsMobile } from '@/utils/viewport'
import { confirmDiscardChanges } from '@/utils/confirm'
import { lockPageScroll } from '@/utils/scrollLock'

const props = withDefaults(
  defineProps<{
    modelValue: boolean
    title: string
    width?: string
    dirty?: boolean
    destroyOnClose?: boolean
  }>(),
  {
    width: '560px',
    dirty: false,
    destroyOnClose: true,
  },
)

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
}>()

const isMobile = useIsMobile()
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

async function handleBeforeClose(done: () => void) {
  if (props.dirty) {
    const ok = await confirmDiscardChanges()
    if (!ok) return
  }
  done()
}

async function requestClose() {
  if (props.dirty) {
    const ok = await confirmDiscardChanges()
    if (!ok) return
  }
  emit('update:modelValue', false)
}

function onModelUpdate(val: boolean) {
  emit('update:modelValue', val)
}
</script>

<style scoped>
.drawer-header {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.drawer-back-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  border: 0;
  background: transparent;
  color: var(--app-text-secondary);
  font-size: 14px;
  cursor: pointer;
  padding: 0 8px 0 0;
}

.drawer-title {
  font-size: 16px;
  font-weight: 600;
  color: var(--app-text);
}

.drawer-content {
  height: 100%;
}

.dialog-footer-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  flex-wrap: wrap;
}
</style>

<style>
.app-drawer .el-drawer__header {
  margin-bottom: 0;
  padding: 16px 20px;
  border-bottom: 1px solid var(--app-border);
}

.app-drawer .el-drawer__body {
  padding: 20px;
  overflow-y: auto;
}

.app-drawer .el-drawer__footer {
  padding: 12px 20px calc(12px + env(safe-area-inset-bottom, 0px));
  border-top: 1px solid var(--app-border);
}

@media (max-width: 767px) {
  .app-drawer .el-drawer__header {
    padding: 10px 14px;
  }
  .app-drawer .el-drawer__body {
    padding: 14px;
  }
  .app-drawer .el-drawer__footer {
    padding: 12px 14px calc(12px + env(safe-area-inset-bottom, 0px));
  }
}
</style>
