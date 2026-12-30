<template>
  <div v-if="loading" class="state-box state-loading" role="status" aria-live="polite">
    <DotMatrixLoader caption="正在加载内容…" />
  </div>
  <div v-else-if="error" class="state-box state-error" role="alert">
    <div class="state-badge badge-danger" aria-hidden="true">!</div>
    <p class="state-title">{{ errorTitle }}</p>
    <p class="state-desc">{{ error }}</p>
    <el-button type="primary" @click="$emit('retry')">重新加载</el-button>
  </div>
  <div v-else-if="empty" class="state-box state-empty">
    <div class="state-badge badge-neutral" aria-hidden="true">○</div>
    <p class="state-title">{{ emptyTitle }}</p>
    <p v-if="emptyDescription" class="state-desc">{{ emptyDescription }}</p>
    <div v-if="$slots.action" class="state-action">
      <slot name="action" />
    </div>
  </div>
  <slot v-else />
</template>

<script setup lang="ts">
import DotMatrixLoader from '@/components/leibox/DotMatrixLoader.vue'

withDefaults(
  defineProps<{
    loading?: boolean
    error?: string | null
    errorTitle?: string
    empty?: boolean
    emptyTitle?: string
    emptyDescription?: string
    skeletonRows?: number
  }>(),
  {
    loading: false,
    error: null,
    errorTitle: '加载失败',
    empty: false,
    emptyTitle: '暂无内容',
    emptyDescription: '',
    skeletonRows: 4,
  },
)

defineEmits<{
  retry: []
}>()
</script>

<style scoped>
.state-box {
  padding: 36px 20px;
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
}

.state-loading {
  padding: 28px 16px;
}

.state-badge {
  width: 40px;
  height: 40px;
  border-radius: 9999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 16px;
  font-weight: 700;
  margin-bottom: 12px;
}

.badge-neutral {
  background: var(--app-surface-muted);
  color: var(--app-text-muted);
}

.badge-danger {
  background: var(--app-danger-bg);
  color: var(--app-danger);
}

.state-title {
  margin: 0 0 6px;
  font-size: 15px;
  font-weight: 600;
  color: var(--app-text);
}

.state-desc {
  margin: 0 0 16px;
  font-size: 13px;
  color: var(--app-text-muted);
  max-width: 360px;
}

.state-error .state-title {
  color: var(--app-danger-text);
}

.state-action {
  margin-top: 4px;
}
</style>
