<template>
  <!-- 手机端使用底部面板，电脑端使用 420px 居中弹窗 -->
  <el-drawer
    v-if="isMobile"
    :model-value="modelValue"
    direction="btt"
    size="auto"
    :show-close="false"
    :close-on-click-modal="!dirty"
    :close-on-press-escape="true"
    :before-close="handleBeforeClose"
    :destroy-on-close="destroyOnClose"
    class="app-dialog-mobile-sheet app-sheet-surface"
    @update:model-value="onModelUpdate"
  >
    <template #header>
      <div class="sheet-header">
        <span class="sheet-title">{{ title }}</span>
        <button
          type="button"
          class="sheet-close-btn touch-target"
          aria-label="关闭"
          @click="requestClose"
        >
          <el-icon><Close /></el-icon>
        </button>
      </div>
    </template>
    <div class="app-dialog-body">
      <slot />
    </div>
    <template v-if="$slots.footer || readonly" #footer>
      <div class="dialog-footer-actions">
        <slot name="footer">
          <el-button @click="requestClose">关闭</el-button>
        </slot>
      </div>
    </template>
  </el-drawer>

  <el-dialog
    v-else
    :model-value="modelValue"
    :title="title"
    :width="width"
    :close-on-click-modal="!dirty"
    :close-on-press-escape="true"
    :before-close="handleBeforeClose"
    :destroy-on-close="destroyOnClose"
    align-center
    class="app-dialog-desktop"
    @update:model-value="onModelUpdate"
  >
    <div class="app-dialog-body">
      <slot />
    </div>
    <template v-if="$slots.footer || readonly" #footer>
      <div class="dialog-footer-actions">
        <slot name="footer">
          <el-button @click="requestClose">关闭</el-button>
        </slot>
      </div>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { onUnmounted, watch } from 'vue'
import { Close } from '@element-plus/icons-vue'
import { useIsMobile } from '@/utils/viewport'
import { confirmDiscardChanges } from '@/utils/confirm'
import { lockPageScroll } from '@/utils/scrollLock'

const props = withDefaults(
  defineProps<{
    modelValue: boolean
    title: string
    width?: string
    dirty?: boolean
    readonly?: boolean
    destroyOnClose?: boolean
  }>(),
  {
    width: '420px',
    dirty: false,
    readonly: false,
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
.sheet-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
}

.sheet-title {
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

.sheet-close-btn:hover {
  background: var(--app-surface-muted);
  color: var(--app-text);
}

.app-dialog-body {
  max-height: 68vh;
  overflow-y: auto;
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
.app-dialog-mobile-sheet.el-drawer.btt {
  height: auto !important;
  max-height: 85vh !important;
  border-radius: var(--app-radius-sheet) var(--app-radius-sheet) 0 0 !important;
}

.app-dialog-mobile-sheet .el-drawer__header {
  margin-bottom: 0;
  padding: 14px 16px 10px;
  border-bottom: 1px solid var(--app-border);
}

.app-dialog-mobile-sheet .el-drawer__body {
  padding: 14px 16px;
}

.app-dialog-mobile-sheet .el-drawer__footer {
  padding: 12px 16px calc(12px + env(safe-area-inset-bottom, 0px));
  border-top: 1px solid var(--app-border);
}
</style>
