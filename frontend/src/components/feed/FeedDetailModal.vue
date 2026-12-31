<template>
  <transition name="feed-detail-fade">
    <div
      v-if="visible"
      class="feed-detail-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="作品详情"
      @click.self="$emit('update:visible', false)"
    >
      <div class="feed-detail-panel" :class="{ 'is-mobile': isMobile }">
        <header class="feed-detail-header">
          <h3 class="feed-detail-heading">作品详情</h3>
          <button
            type="button"
            class="feed-detail-close touch-target"
            aria-label="关闭详情"
            @click="$emit('update:visible', false)"
          >
            <el-icon><Close /></el-icon>
          </button>
        </header>

        <div v-if="work" class="feed-detail-body">
          <h4 class="feed-detail-title">{{ work.title || '无标题作品' }}</h4>

          <div class="feed-detail-tags">
            <span class="feed-detail-author">{{ work.author_name }}</span>
            <span class="feed-detail-pill">{{ workTypeLabel(work.type) }}</span>
            <span v-if="work.files.length > 1" class="feed-detail-pill num-tabular">
              共 {{ work.files.length }} 项
            </span>
          </div>

          <dl class="feed-detail-dl">
            <div class="feed-detail-kv">
              <dt>发布时间</dt>
              <dd class="num-tabular">{{ formatDateTime(work.published_at) }}</dd>
            </div>
            <div class="feed-detail-kv">
              <dt>下载时间</dt>
              <dd class="num-tabular">{{ formatDateTime(work.downloaded_at) }}</dd>
            </div>
            <div class="feed-detail-kv">
              <dt>文件大小</dt>
              <dd class="num-tabular">
                {{ formatBytes(activeFile ? activeFile.size_bytes : work.size_bytes) }}
                <span v-if="work.files.length > 1" class="feed-detail-muted">
                  （共 {{ formatBytes(work.size_bytes) }}）
                </span>
              </dd>
            </div>
            <div v-if="activeFile" class="feed-detail-kv">
              <dt>画质信息</dt>
              <dd class="num-tabular">{{ formatWorkFileResolution(activeFile) }}</dd>
            </div>
            <div v-if="work.duration" class="feed-detail-kv">
              <dt>时长</dt>
              <dd class="num-tabular">{{ formatDuration(work.duration) }}</dd>
            </div>
          </dl>

          <div v-if="work.share_url" class="feed-detail-link-wrap">
            <a
              :href="work.share_url"
              target="_blank"
              rel="noopener noreferrer"
              class="feed-detail-link"
            >
              打开抖音原链接 ↗
            </a>
          </div>
        </div>
      </div>
    </div>
  </transition>
</template>

<script setup lang="ts">
import { Close } from '@element-plus/icons-vue'
import type { WorkDetail, WorkFile } from '@/api/types'
import {
  formatBytes,
  formatDateTime,
  formatDuration,
  formatWorkFileResolution,
  workTypeLabel,
} from '@/utils/format'

defineProps<{
  visible: boolean
  work: WorkDetail | null
  activeFile: WorkFile | null
  isMobile: boolean
}>()

defineEmits<{
  'update:visible': [value: boolean]
}>()
</script>

<style scoped>
.feed-detail-backdrop {
  position: absolute;
  inset: 0;
  z-index: 40;
  background: rgba(0, 0, 0, 0.56);
  display: flex;
  align-items: stretch;
  justify-content: flex-end;
}

.feed-detail-panel {
  width: 340px;
  max-width: 90%;
  height: 100%;
  background: #18181b;
  color: #f1f1ef;
  border-left: 1px solid rgba(255, 255, 255, 0.1);
  display: flex;
  flex-direction: column;
  box-shadow: -12px 0 36px rgba(0, 0, 0, 0.45);
}

.feed-detail-panel.is-mobile {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  width: 100%;
  max-width: 100%;
  height: auto;
  max-height: 76%;
  border-left: 0;
  border-top: 1px solid rgba(255, 255, 255, 0.12);
  border-radius: 22px 22px 0 0;
  box-shadow: 0 -12px 36px rgba(0, 0, 0, 0.55);
}

.feed-detail-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 16px 12px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
  flex-shrink: 0;
}

.feed-detail-heading {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: #f1f1ef;
}

.feed-detail-close {
  width: 34px;
  height: 34px;
  border: 0;
  border-radius: 9999px;
  background: rgba(255, 255, 255, 0.08);
  color: #f1f1ef;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}

.feed-detail-close:hover {
  background: rgba(255, 255, 255, 0.16);
}

.feed-detail-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 16px 16px calc(20px + env(safe-area-inset-bottom, 0px));
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.feed-detail-title {
  margin: 0;
  font-size: 15px;
  line-height: 1.5;
  font-weight: 600;
  color: #f1f1ef;
  word-break: break-word;
}

.feed-detail-tags {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.feed-detail-author {
  font-size: 13px;
  font-weight: 500;
  color: #d4d4d8;
}

.feed-detail-pill {
  font-size: 12px;
  padding: 2px 10px;
  border-radius: 9999px;
  background: rgba(255, 255, 255, 0.1);
  color: #e4e4e7;
}

.feed-detail-dl {
  margin: 0;
  padding: 12px 0;
  border-top: 1px solid rgba(255, 255, 255, 0.08);
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.feed-detail-kv {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  font-size: 13px;
}

.feed-detail-kv dt {
  color: #9ca3af;
  flex-shrink: 0;
}

.feed-detail-kv dd {
  margin: 0;
  color: #f1f1ef;
  text-align: right;
  word-break: break-word;
}

.feed-detail-muted {
  color: #9ca3af;
}

.feed-detail-link-wrap {
  padding-top: 2px;
}

.feed-detail-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 8px 14px;
  border-radius: 9999px;
  background: rgba(255, 255, 255, 0.1);
  color: #f1f1ef;
  font-size: 13px;
  text-decoration: none;
}

.feed-detail-link:hover {
  background: rgba(255, 255, 255, 0.18);
  text-decoration: none;
}

.feed-detail-fade-enter-active,
.feed-detail-fade-leave-active {
  transition: opacity 180ms ease;
}

.feed-detail-fade-enter-from,
.feed-detail-fade-leave-to {
  opacity: 0;
}
</style>
