<template>
  <transition name="feed-delete-fade">
    <div
      v-if="work"
      class="feed-delete-backdrop"
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="feed-delete-heading"
      aria-describedby="feed-delete-desc"
      @click.self="requestCancel"
    >
      <div class="feed-delete-card">
        <h3 id="feed-delete-heading" class="feed-delete-heading">删除这个作品？</h3>
        <p class="feed-delete-name">@{{ work.author_name }}：{{ work.title || '无标题作品' }}</p>
        <p id="feed-delete-desc" class="feed-delete-desc">
          将删除 NAS 上的{{ work.files.length > 1 ? `全部 ${work.files.length} 个文件` : '文件' }}（{{
            formatBytes(work.size_bytes)
          }}），以后不会自动下载。需要时可在“作品”页手动重新下载。
        </p>
        <p v-if="error" class="feed-delete-error" role="alert">{{ error }}</p>
        <div class="feed-delete-actions">
          <button
            ref="cancelRef"
            type="button"
            class="feed-delete-btn"
            :disabled="deleting"
            @click="requestCancel"
          >
            取消
          </button>
          <button
            type="button"
            class="feed-delete-btn danger"
            :disabled="deleting"
            @click="$emit('confirm')"
          >
            {{ deleting ? '正在删除…' : '确认删除' }}
          </button>
        </div>
      </div>
    </div>
  </transition>
</template>

<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import type { WorkDetail } from '@/api/types'
import { formatBytes } from '@/utils/format'

const props = defineProps<{
  /** 待删除的作品，为 null 时不显示 */
  work: WorkDetail | null
  deleting: boolean
  error: string | null
}>()

const emit = defineEmits<{
  cancel: []
  confirm: []
}>()

const cancelRef = ref<HTMLButtonElement | null>(null)

function requestCancel() {
  if (!props.deleting) emit('cancel')
}

// 默认聚焦“取消”，避免误按回车直接删除
watch(
  () => props.work,
  async (work) => {
    if (!work) return
    await nextTick()
    cancelRef.value?.focus({ preventScroll: true })
  },
)
</script>

<style scoped>
.feed-delete-backdrop {
  position: absolute;
  inset: 0;
  z-index: 50;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
  background: rgba(0, 0, 0, 0.6);
}

.feed-delete-card {
  width: 100%;
  max-width: 340px;
  max-height: 100%;
  overflow-y: auto;
  padding: 20px;
  border-radius: 22px;
  border: 1px solid rgba(255, 255, 255, 0.12);
  background: #18181b;
  color: #f1f1ef;
  box-shadow: 0 16px 48px rgba(0, 0, 0, 0.55);
}

.feed-delete-heading {
  margin: 0 0 10px;
  font-size: 16px;
  font-weight: 600;
}

.feed-delete-name {
  margin: 0 0 8px;
  font-size: 13px;
  line-height: 1.5;
  color: #e4e4e7;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  word-break: break-word;
}

.feed-delete-desc {
  margin: 0;
  font-size: 13px;
  line-height: 1.55;
  color: #a1a1aa;
}

.feed-delete-error {
  margin: 10px 0 0;
  font-size: 13px;
  line-height: 1.5;
  color: #fca5a5;
}

.feed-delete-actions {
  display: flex;
  gap: 10px;
  margin-top: 18px;
}

.feed-delete-btn {
  flex: 1;
  height: 42px;
  border: 1px solid rgba(255, 255, 255, 0.16);
  border-radius: 9999px;
  background: rgba(255, 255, 255, 0.08);
  color: #f1f1ef;
  font-size: 14px;
  font-weight: 500;
  cursor: pointer;
}

.feed-delete-btn.danger {
  border-color: #dc2626;
  background: #dc2626;
  color: #ffffff;
  font-weight: 600;
}

.feed-delete-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.feed-delete-fade-enter-active,
.feed-delete-fade-leave-active {
  transition: opacity 160ms ease;
}

.feed-delete-fade-enter-from,
.feed-delete-fade-leave-to {
  opacity: 0;
}
</style>
