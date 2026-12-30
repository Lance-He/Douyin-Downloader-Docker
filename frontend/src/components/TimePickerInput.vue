<template>
  <el-popover
    v-model:visible="open"
    placement="bottom-start"
    :width="244"
    trigger="click"
  >
    <template #reference>
      <button
        type="button"
        class="time-trigger touch-target"
        :aria-label="ariaLabel"
        :aria-expanded="open"
      >
        <span class="time-value num-tabular">{{ modelValue || '00:00' }}</span>
        <el-icon class="time-icon" aria-hidden="true"><Clock /></el-icon>
      </button>
    </template>

    <div class="time-panel" role="dialog" :aria-label="`${ariaLabel}选择面板`">
      <div class="time-columns">
        <div class="time-col">
          <div class="time-col-head">时</div>
          <div class="time-scroll">
            <button
              v-for="h in hours"
              :key="h"
              type="button"
              class="time-opt num-tabular"
              :class="{ active: currentHour === h }"
              @click="selectHour(h)"
            >
              {{ h }}
            </button>
          </div>
        </div>
        <div class="time-col">
          <div class="time-col-head">分</div>
          <div class="time-scroll">
            <button
              v-for="m in minutes"
              :key="m"
              type="button"
              class="time-opt num-tabular"
              :class="{ active: currentMinute === m }"
              @click="selectMinute(m)"
            >
              {{ m }}
            </button>
          </div>
        </div>
      </div>
      <div class="time-panel-foot">
        <el-button size="small" type="primary" @click="open = false">确定</el-button>
      </div>
    </div>
  </el-popover>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { Clock } from '@element-plus/icons-vue'

const props = withDefaults(
  defineProps<{
    modelValue: string
    ariaLabel?: string
  }>(),
  {
    ariaLabel: '选择时间',
  },
)

const emit = defineEmits<{
  'update:modelValue': [value: string]
}>()

const open = ref(false)
const hours = Array.from({ length: 24 }, (_, i) => String(i).padStart(2, '0'))
const minutes = Array.from({ length: 60 }, (_, i) => String(i).padStart(2, '0'))

const currentHour = computed(() => {
  const parts = (props.modelValue || '00:00').split(':')
  return parts[0]?.padStart(2, '0') || '00'
})

const currentMinute = computed(() => {
  const parts = (props.modelValue || '00:00').split(':')
  return parts[1]?.padStart(2, '0') || '00'
})

function selectHour(h: string) {
  emit('update:modelValue', `${h}:${currentMinute.value}`)
}

function selectMinute(m: string) {
  emit('update:modelValue', `${currentHour.value}:${m}`)
}
</script>

<style scoped>
.time-trigger {
  width: 100%;
  height: 38px;
  padding: 0 14px;
  border-radius: var(--app-radius-pill);
  border: 1px solid transparent;
  background: var(--app-surface-muted);
  color: var(--app-text);
  font-size: 14px;
  font-weight: 500;
  display: flex;
  align-items: center;
  justify-content: space-between;
  cursor: pointer;
  transition: background-color var(--app-transition), border-color var(--app-transition);
}

.time-trigger:hover,
.time-trigger:focus-visible {
  background: var(--app-surface);
  border-color: var(--app-text);
}

.time-icon {
  color: var(--app-text-muted);
}

.time-panel {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.time-columns {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}

.time-col-head {
  text-align: center;
  font-size: 12px;
  color: var(--app-text-muted);
  margin-bottom: 4px;
}

.time-scroll {
  height: 180px;
  overflow-y: auto;
  border: 1px solid var(--app-border);
  border-radius: 14px;
  padding: 4px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.time-opt {
  width: 100%;
  height: 30px;
  border: 0;
  border-radius: 9999px;
  background: transparent;
  color: var(--app-text);
  font-size: 13px;
  cursor: pointer;
  transition: background-color var(--app-transition);
}

.time-opt:hover {
  background: var(--app-surface-muted);
}

.time-opt.active {
  background: var(--app-primary);
  color: var(--app-primary-fg);
  font-weight: 600;
}

.time-panel-foot {
  display: flex;
  justify-content: flex-end;
}
</style>
