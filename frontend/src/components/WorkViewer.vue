<template>
  <Teleport to="body">
    <div
      v-if="visible"
      ref="viewerRootRef"
      class="work-viewer"
      role="dialog"
      aria-modal="true"
      :aria-label="matchedDetail?.title || '作品查看器'"
      tabindex="-1"
    >
      <!-- 左侧/主媒体区（双主题统一深色） -->
      <div
        class="viewer-stage"
        @touchstart.passive="onTouchStart"
        @touchend.passive="onTouchEnd"
      >
        <!-- 顶部浮动磨砂胶囊栏 -->
        <div class="stage-topbar">
          <div class="stage-counter num-tabular">
            <template v-if="totalCount > 0 && currentPosition > 0">
              {{ currentPosition }} / {{ totalCount }}
            </template>
            <span v-if="matchedDetail && matchedDetail.files.length > 1" class="stage-file-counter">
              · 第 {{ activeFileIndex + 1 }} / {{ matchedDetail.files.length }} 项
            </span>
          </div>
          <div class="stage-top-actions">
            <button
              v-if="isMobile"
              type="button"
              class="stage-icon-btn touch-target"
              aria-label="作品详情"
              :disabled="!isDetailMatched"
              @click="mobileInfoOpen = true"
            >
              <el-icon><InfoFilled /></el-icon>
            </button>
            <button
              type="button"
              class="stage-icon-btn touch-target"
              aria-label="关闭查看器"
              @click="closeViewer()"
            >
              <el-icon><Close /></el-icon>
            </button>
          </div>
        </div>

        <!-- 上一个 / 下一个作品切换按钮 -->
        <button
          v-if="canPrev"
          type="button"
          class="stage-nav-btn stage-nav-prev touch-target"
          aria-label="上一个作品"
          :disabled="navigating"
          @click="emit('prev')"
        >
          <el-icon><ArrowLeft /></el-icon>
        </button>

        <button
          v-if="canNext"
          type="button"
          class="stage-nav-btn stage-nav-next touch-target"
          aria-label="下一个作品"
          :disabled="navigating"
          @click="emit('next')"
        >
          <el-icon><ArrowRight /></el-icon>
        </button>

        <!-- 主体内容区 -->
        <div class="stage-canvas">
          <div v-if="loading && !matchedDetail" class="stage-placeholder" role="status">
            <DotMatrixLoader caption="正在加载作品…" />
          </div>

          <div v-else-if="error" class="stage-placeholder stage-error" role="alert">
            <p class="stage-msg-title">加载作品详情失败</p>
            <p class="stage-msg-desc">{{ error }}</p>
            <button type="button" class="viewer-pill-btn primary" @click="loadDetail">
              重新加载
            </button>
          </div>

          <template v-else-if="matchedDetail">
            <div v-if="matchedDetail.files.length === 0" class="stage-placeholder">
              <p class="stage-msg-title">当前没有可预览的本地文件</p>
              <p v-if="matchedDetail.status === 'failed'" class="stage-msg-desc">
                {{ matchedDetail.error || '下载失败，可尝试重新下载。' }}
              </p>
              <p v-else-if="matchedDetail.status === 'pending'" class="stage-msg-desc">
                该作品尚未下载。
              </p>
              <p v-else-if="matchedDetail.status === 'downloading'" class="stage-msg-desc">
                作品正在下载中，请稍候。
              </p>
              <p v-else-if="matchedDetail.status === 'deleted'" class="stage-msg-desc">
                本地文件已删除，如需恢复请点击重新下载。
              </p>
              <button
                v-if="canRetry(matchedDetail.status)"
                type="button"
                class="viewer-pill-btn primary"
                :disabled="actionLoading || !isDetailMatched"
                @click="handleRetryWork"
              >
                {{ retryActionLabel(matchedDetail.status) }}
              </button>
            </div>

            <template v-else-if="activeFile">
              <!-- 文件缺失 -->
              <div v-if="!activeFile.exists" class="stage-placeholder">
                <p class="stage-msg-title">本地文件已缺失</p>
                <p class="stage-msg-desc">该文件已不在磁盘上，可点击下方按钮重新下载恢复。</p>
                <button
                  v-if="canRetry(matchedDetail.status)"
                  type="button"
                  class="viewer-pill-btn primary"
                  :disabled="actionLoading || !isDetailMatched"
                  @click="handleRetryWork"
                >
                  重新下载
                </button>
              </div>

              <!-- 视频播放（含 mediaReloadTick 防止重新下载后同 URL 变空） -->
              <div v-else-if="isVideoMime(activeFile.mime)" class="media-frame">
                <!-- 播放器元素在组件存续期间只有一个，切换作品不重建，才能保住 iOS 的有声播放权限 -->
                <div ref="videoHostRef" class="stage-video-host" />
                <button
                  v-if="soundBlocked && !decodeIssues[activeFile.index]"
                  type="button"
                  class="stage-unmute-btn"
                  @click.stop="enableSound"
                >
                  点击开声音
                </button>
                <div v-if="decodeIssues[activeFile.index]" class="decode-banner" role="alert">
                  <span>
                    浏览器无法正常解码该视频{{ activeFile.codec ? `（${activeFile.codec.toUpperCase()}）` : '' }}，可能无画面或无法播放。
                  </span>
                  <a
                    :href="buildDownloadUrl(activeFile.url)"
                    :download="activeFile.name"
                    class="decode-download-link"
                  >
                    下载到本机播放
                  </a>
                </div>
              </div>

              <!-- 图片预览 -->
              <div v-else-if="isImageMime(activeFile.mime)" class="media-frame">
                <div v-if="imageErrors[activeFile.index]" class="stage-placeholder">
                  <p class="stage-msg-title">图片无法在线预览</p>
                  <p class="stage-msg-desc">
                    请
                    <a
                      :href="buildDownloadUrl(activeFile.url)"
                      :download="activeFile.name"
                      class="decode-download-link"
                    >
                      下载到本机查看
                    </a>
                    。
                  </p>
                </div>
                <img
                  v-else
                  :key="`${matchedDetail.id}-${activeFile.index}-${mediaReloadTick}`"
                  :src="activeFile.url"
                  :alt="activeFile.name"
                  class="stage-image"
                  @error="markImageError(activeFile.index)"
                />
              </div>

              <!-- 其他格式 -->
              <div v-else class="stage-placeholder">
                <p class="stage-msg-title">暂不支持在线预览此格式</p>
                <a
                  :href="buildDownloadUrl(activeFile.url)"
                  :download="activeFile.name"
                  class="decode-download-link"
                >
                  下载到本机
                </a>
              </div>
            </template>
          </template>
        </div>

        <!-- 图集 / 实况缩略图切换条 -->
        <div
          v-if="matchedDetail && matchedDetail.files.length > 1"
          class="thumb-strip"
          aria-label="切换作品内文件"
        >
          <button
            v-for="(file, idx) in matchedDetail.files"
            :key="file.index"
            type="button"
            class="thumb-item"
            :class="{ active: idx === activeFileIndex }"
            :aria-label="`切换到第 ${idx + 1} 项`"
            @click="switchFileIndex(idx)"
          >
            <img
              v-if="file.exists && isImageMime(file.mime)"
              :src="file.url"
              :alt="file.name"
              loading="lazy"
            />
            <span v-else class="thumb-badge">
              {{ isVideoMime(file.mime) ? '视频' : file.exists ? `${idx + 1}` : '缺失' }}
            </span>
          </button>
        </div>

        <!-- 手机端底部快捷信息条 -->
        <div
          v-if="isMobile && matchedDetail"
          class="mobile-bottom-bar"
          @click="mobileInfoOpen = true"
        >
          <div class="mobile-bar-text">
            <div class="mobile-bar-title truncate-1">{{ matchedDetail.title || '无标题作品' }}</div>
            <div class="mobile-bar-sub truncate-1">
              {{ matchedDetail.author_name }}
              <template v-if="activeFile"> · {{ formatWorkFileResolution(activeFile) }}</template>
            </div>
          </div>
          <span class="mobile-bar-more">详情 ▴</span>
        </div>
      </div>

      <!-- 电脑端右侧 340px 信息栏（两套主题下均使用深色，与媒体区统一） -->
      <aside v-if="!isMobile" class="viewer-sidebar" aria-label="作品信息">
        <div v-if="loading && !matchedDetail" class="sidebar-loading">
          <span class="viewer-muted">正在加载作品信息…</span>
        </div>

        <div v-else-if="matchedDetail" class="sidebar-inner">
          <div class="info-scroll">
            <h2 class="info-title">{{ matchedDetail.title || '无标题作品' }}</h2>

            <div class="info-author-row">
              <span class="info-author">{{ matchedDetail.author_name }}</span>
              <span class="viewer-tag">{{ workTypeLabel(matchedDetail.type) }}</span>
              <span
                v-if="matchedDetail.status !== 'completed'"
                class="viewer-tag"
                :class="`tag-${matchedDetail.status}`"
              >
                {{ workStatusLabel(matchedDetail.status) }}
              </span>
            </div>

            <div v-if="matchedDetail.status === 'failed'" class="viewer-alert alert-danger" role="alert">
              <strong>{{ matchedDetail.error || '下载失败' }}</strong>
              <p>重试次数已耗尽，不会自动再试，可手动重试。</p>
            </div>
            <div
              v-else-if="matchedDetail.status === 'completed' && matchedDetail.error"
              class="viewer-alert alert-warning"
            >
              <strong>上次重新下载失败，已保留原文件</strong>
              <p>{{ matchedDetail.error }}</p>
            </div>
            <div v-else-if="matchedDetail.status === 'deleted'" class="viewer-alert alert-neutral">
              <strong>作品已删除，不会自动再下载</strong>
            </div>

            <dl class="info-dl">
              <div class="info-kv">
                <dt>发布时间</dt>
                <dd class="num-tabular">{{ formatDateTime(matchedDetail.published_at) }}</dd>
              </div>
              <div class="info-kv">
                <dt>下载时间</dt>
                <dd class="num-tabular">{{ formatDateTime(matchedDetail.downloaded_at) }}</dd>
              </div>
              <div class="info-kv">
                <dt>文件大小</dt>
                <dd class="num-tabular">
                  {{ formatBytes(activeFile ? activeFile.size_bytes : matchedDetail.size_bytes) }}
                  <span v-if="matchedDetail.files.length > 1" class="viewer-muted">
                    （共 {{ formatBytes(matchedDetail.size_bytes) }}）
                  </span>
                </dd>
              </div>
              <div v-if="activeFile" class="info-kv">
                <dt>画质信息</dt>
                <dd class="num-tabular">{{ formatWorkFileResolution(activeFile) }}</dd>
              </div>
              <div v-if="matchedDetail.duration" class="info-kv">
                <dt>时长</dt>
                <dd class="num-tabular">{{ formatDuration(matchedDetail.duration) }}</dd>
              </div>
              <div v-if="matchedDetail.files.length > 1" class="info-kv">
                <dt>文件数</dt>
                <dd class="num-tabular">{{ matchedDetail.files.length }} 个</dd>
              </div>
            </dl>

            <div v-if="matchedDetail.share_url" class="info-link-row">
              <a
                :href="matchedDetail.share_url"
                target="_blank"
                rel="noopener noreferrer"
                class="origin-link"
              >
                打开抖音原链接 ↗
              </a>
            </div>
          </div>

          <div class="sidebar-footer">
            <a
              v-if="activeFile && activeFile.exists"
              :href="buildDownloadUrl(activeFile.url)"
              :download="activeFile.name"
              class="viewer-pill-btn primary download-primary-btn"
            >
              下载到本机
            </a>
            <button
              v-else-if="canRetry(matchedDetail.status)"
              type="button"
              class="viewer-pill-btn primary download-primary-btn"
              :disabled="actionLoading || !isDetailMatched"
              @click="handleRetryWork"
            >
              {{ retryActionLabel(matchedDetail.status) }}
            </button>

            <el-dropdown
              ref="moreDropdownRef"
              trigger="click"
              placement="top-end"
              @visible-change="(v: boolean) => (dropdownOpen = v)"
              @command="handleMoreCommand"
            >
              <button
                type="button"
                class="viewer-pill-btn icon-only"
                aria-label="更多操作"
                :disabled="actionLoading || !isDetailMatched"
              >
                <el-icon><MoreFilled /></el-icon>
              </button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item
                    v-if="canRetry(matchedDetail.status)"
                    command="retry"
                  >
                    {{ retryActionLabel(matchedDetail.status) }}
                  </el-dropdown-item>
                  <el-dropdown-item
                    v-if="matchedDetail.status !== 'deleted' && matchedDetail.status !== 'downloading'"
                    command="delete"
                    divided
                  >
                    <span class="danger-text">删除作品</span>
                  </el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
          </div>

          <div class="kbd-hint">
            <span>←/→ 切换</span>
            <span>空格 播放/暂停</span>
            <span>Esc 关闭</span>
          </div>
        </div>
      </aside>

      <!-- 手机端底部详情面板 -->
      <AppBottomSheet v-model="mobileInfoOpen" title="作品详情">
        <div v-if="matchedDetail" class="mobile-info-content">
          <h3 class="mobile-info-title">{{ matchedDetail.title || '无标题作品' }}</h3>
          <div class="info-author-row">
            <span class="secondary-text">{{ matchedDetail.author_name }}</span>
            <el-tag size="small" type="info" disable-transitions>
              {{ workTypeLabel(matchedDetail.type) }}
            </el-tag>
            <el-tag
              v-if="matchedDetail.status !== 'completed'"
              size="small"
              disable-transitions
              :type="workStatusTagType(matchedDetail.status)"
            >
              {{ workStatusLabel(matchedDetail.status) }}
            </el-tag>
          </div>

          <dl class="mobile-info-dl">
            <div class="mobile-info-kv">
              <dt>发布时间</dt>
              <dd class="num-tabular">{{ formatDateTime(matchedDetail.published_at) }}</dd>
            </div>
            <div class="mobile-info-kv">
              <dt>下载时间</dt>
              <dd class="num-tabular">{{ formatDateTime(matchedDetail.downloaded_at) }}</dd>
            </div>
            <div class="mobile-info-kv">
              <dt>文件大小</dt>
              <dd class="num-tabular">{{ formatBytes(matchedDetail.size_bytes) }}</dd>
            </div>
            <div v-if="activeFile" class="mobile-info-kv">
              <dt>画质信息</dt>
              <dd class="num-tabular">{{ formatWorkFileResolution(activeFile) }}</dd>
            </div>
          </dl>

          <div class="mobile-info-actions">
            <a
              v-if="activeFile && activeFile.exists"
              :href="buildDownloadUrl(activeFile.url)"
              :download="activeFile.name"
              class="el-button el-button--primary"
              style="flex: 1"
            >
              下载到本机
            </a>
            <a
              v-if="matchedDetail.share_url"
              :href="matchedDetail.share_url"
              target="_blank"
              rel="noopener noreferrer"
              class="el-button"
            >
              原链接
            </a>
          </div>
          <div class="mobile-info-actions">
            <el-button
              v-if="canRetry(matchedDetail.status)"
              style="flex: 1"
              :loading="actionLoading"
              :disabled="!isDetailMatched"
              @click="handleRetryWork"
            >
              {{ retryActionLabel(matchedDetail.status) }}
            </el-button>
            <el-button
              v-if="matchedDetail.status !== 'deleted' && matchedDetail.status !== 'downloading'"
              type="danger"
              plain
              style="flex: 1"
              :loading="actionLoading"
              :disabled="!isDetailMatched"
              @click="handleDeleteWork"
            >
              删除作品
            </el-button>
          </div>
        </div>
      </AppBottomSheet>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
import { computed, onUnmounted, reactive, ref, watch } from 'vue'
import { ArrowLeft, ArrowRight, Close, InfoFilled, MoreFilled } from '@element-plus/icons-vue'
import { api } from '@/api/endpoints'
import { getErrorMessage } from '@/api/client'
import type { WorkDetail, WorkFile, WorkStatus } from '@/api/types'
import {
  buildDownloadUrl,
  formatBytes,
  formatDateTime,
  formatDuration,
  formatWorkFileResolution,
  workStatusLabel,
  workStatusTagType,
  workTypeLabel,
} from '@/utils/format'
import { confirmAction, confirmDanger } from '@/utils/confirm'
import { notifyError, notifySuccess } from '@/utils/feedback'
import { lockPageScroll } from '@/utils/scrollLock'
import { useIsMobile } from '@/utils/viewport'
import AppBottomSheet from './AppBottomSheet.vue'
import DotMatrixLoader from '@/components/leibox/DotMatrixLoader.vue'

// 旧键 dy_viewer_muted 默认静音，不再读取；现在默认有声
const MUTED_STORAGE_KEY = 'dy_viewer_muted_v2'

function readMutedPref(): boolean {
  if (typeof window === 'undefined') return false
  try {
    return window.localStorage.getItem(MUTED_STORAGE_KEY) === 'true'
  } catch {
    return false
  }
}

const props = withDefaults(
  defineProps<{
    visible: boolean
    workId: number | null
    currentPosition?: number
    totalCount?: number
    canPrev?: boolean
    canNext?: boolean
    navigating?: boolean
    originalQuality?: boolean
  }>(),
  {
    currentPosition: 0,
    totalCount: 0,
    canPrev: false,
    canNext: false,
    navigating: false,
    originalQuality: false,
  },
)

const emit = defineEmits<{
  'update:visible': [value: boolean]
  prev: []
  next: []
  changed: [payload: { action: 'deleted' | 'retried'; workId: number }]
}>()

const isMobile = useIsMobile()
const viewerRootRef = ref<HTMLElement | null>(null)
const videoHostRef = ref<HTMLElement | null>(null)
const moreDropdownRef = ref<{ handleClose?: () => void } | null>(null)
const mobileInfoOpen = ref(false)
const dropdownOpen = ref(false)

const loading = ref(false)
const error = ref<string | null>(null)
const detail = ref<WorkDetail | null>(null)
const activeFileIndex = ref(0)
const actionLoading = ref(false)
let mutedPref = readMutedPref()
/** 浏览器拦截了有声播放，正在临时静音播放 */
const soundBlocked = ref(false)
const mediaReloadTick = ref(0)
const decodeIssues = reactive<Record<number, boolean>>({})
const imageErrors = reactive<Record<number, boolean>>({})

let requestSeq = 0
let activeController: AbortController | null = null
let unlockScroll: (() => void) | null = null
let pushedHistoryState = false

// 仅当 detail.id 与当前 props.workId 严格一致时才展示信息并允许操作
const isDetailMatched = computed(
  () => Boolean(detail.value && props.workId !== null && detail.value.id === props.workId),
)

const matchedDetail = computed<WorkDetail | null>(() =>
  isDetailMatched.value ? detail.value : null,
)

const activeFile = computed<WorkFile | null>(() => {
  if (!matchedDetail.value || matchedDetail.value.files.length === 0) return null
  return matchedDetail.value.files[activeFileIndex.value] ?? matchedDetail.value.files[0] ?? null
})

function clearMediaStates() {
  for (const key of Object.keys(decodeIssues)) delete decodeIssues[Number(key)]
  for (const key of Object.keys(imageErrors)) delete imageErrors[Number(key)]
}

const video = createPlayer()
let boundVideoKey = ''
let playerUnlocked = false

function createPlayer(): HTMLVideoElement {
  const el = document.createElement('video')
  el.className = 'stage-video'
  el.controls = true
  el.playsInline = true
  el.setAttribute('playsinline', '')
  el.preload = 'auto'
  el.addEventListener('volumechange', onVideoVolumeChange)
  el.addEventListener('error', () => {
    if (el.getAttribute('src') && activeFile.value) markDecodeIssue(activeFile.value.index)
  })
  const check = (e: Event) => {
    if (el.getAttribute('src') && activeFile.value) checkVideoFrames(activeFile.value.index, e)
  }
  el.addEventListener('loadeddata', check)
  el.addEventListener('playing', check)
  return el
}

/** iOS 只允许在用户点击中加载过的播放器自动有声播放，所以在页面上的第一次点击时先解锁 */
function unlockPlayerOnGesture() {
  if (playerUnlocked) return
  playerUnlocked = true
  document.removeEventListener('click', unlockPlayerOnGesture, true)
  if (!video.getAttribute('src')) video.load()
}

async function playVideo() {
  soundBlocked.value = false
  video.muted = mutedPref
  try {
    await video.play()
  } catch (err) {
    if (mutedPref || !(err instanceof DOMException) || err.name !== 'NotAllowedError') return
    // 有声播放被拦截：先静音播放并提示，不写入用户的声音偏好
    soundBlocked.value = true
    video.muted = true
    void video.play().catch(() => {})
  }
}

function enableSound() {
  soundBlocked.value = false
  mutedPref = false
  saveMutedPref()
  video.muted = false
  void video.play().catch(() => {})
}

function saveMutedPref() {
  try {
    window.localStorage.setItem(MUTED_STORAGE_KEY, String(mutedPref))
  } catch {
    // 忽略
  }
}

/** 切走或关闭时彻底停止视频播放和网络加载 */
function stopActiveVideo() {
  boundVideoKey = ''
  soundBlocked.value = false
  if (!video.getAttribute('src')) return
  try {
    video.pause()
    video.removeAttribute('src')
    video.load()
  } catch {
    // 忽略测试环境未实现 media load 的情况
  }
}

function abortActiveRequest() {
  if (activeController) {
    activeController.abort()
    activeController = null
  }
}

function switchFileIndex(idx: number) {
  if (idx === activeFileIndex.value) return
  stopActiveVideo()
  activeFileIndex.value = idx
}

async function loadDetail() {
  const targetId = props.workId
  if (!targetId) return

  stopActiveVideo()
  abortActiveRequest()
  const seq = ++requestSeq
  const controller = new AbortController()
  activeController = controller

  // 切换到新作品时立刻清空旧 detail，避免旧标题配新序号或失败时残留旧内容
  if (detail.value && detail.value.id !== targetId) {
    detail.value = null
  }

  loading.value = true
  error.value = null
  activeFileIndex.value = 0
  clearMediaStates()

  try {
    const res = await api.getWork(targetId, controller.signal)
    if (seq !== requestSeq || !props.visible || props.workId !== targetId) {
      return
    }
    detail.value = res
    // 递增 mediaReloadTick，确保重新下载后同 URL 也能重新挂载播放器
    mediaReloadTick.value += 1
  } catch (err) {
    if (seq !== requestSeq || !props.visible || props.workId !== targetId) {
      return
    }
    if (err instanceof DOMException && err.name === 'AbortError') {
      return
    }
    detail.value = null
    error.value = getErrorMessage(err, '加载作品详情失败，请稍后重试。')
  } finally {
    if (seq === requestSeq) {
      activeController = null
      loading.value = false
    }
  }
}

function onVideoVolumeChange(event: Event) {
  const muted = (event.target as HTMLVideoElement).muted
  // 被浏览器拦截后的临时静音不算用户的选择
  if (soundBlocked.value && muted) return
  soundBlocked.value = false
  if (muted === mutedPref) return
  mutedPref = muted
  saveMutedPref()
}

function isVideoMime(mime: string): boolean {
  return mime.toLowerCase().startsWith('video/')
}

function isImageMime(mime: string): boolean {
  return mime.toLowerCase().startsWith('image/')
}

function markDecodeIssue(index: number) {
  decodeIssues[index] = true
}

function markImageError(index: number) {
  imageErrors[index] = true
}

function checkVideoFrames(index: number, event: Event) {
  const video = event.target as HTMLVideoElement | null
  if (video && video.videoWidth === 0) {
    decodeIssues[index] = true
  } else if (video && video.videoWidth > 0) {
    decodeIssues[index] = false
  }
}

function canRetry(status: WorkStatus): boolean {
  return status === 'pending' || status === 'failed' || status === 'deleted' || status === 'completed'
}

function retryActionLabel(status: WorkStatus): string {
  if (status === 'pending') return '立即下载'
  if (status === 'failed') return '重试下载'
  return '重新下载'
}

function handleMoreCommand(command: string) {
  dropdownOpen.value = false
  if (command === 'retry') {
    void handleRetryWork()
  } else if (command === 'delete') {
    void handleDeleteWork()
  }
}

async function handleRetryWork() {
  if (!isDetailMatched.value || !matchedDetail.value) return
  const targetId = matchedDetail.value.id
  const label = retryActionLabel(matchedDetail.value.status)

  if (matchedDetail.value.status === 'completed') {
    const parts = [
      '重新下载将重新获取全部文件，新文件完整下好后才替换旧文件。',
    ]
    if (props.originalQuality) {
      parts.push('按原画下载，文件会明显变大。')
    }
    parts.push('确定继续吗？')
    const ok = await confirmAction({
      title: '重新下载',
      message: parts.join(' '),
      confirmText: '确定重新下载',
    })
    if (!ok) return
  }

  actionLoading.value = true
  try {
    const res = await api.retryWorks([targetId])
    if (res.succeeded.length > 0) {
      notifySuccess('已加入下载队列，可前往“任务与日志”查看进度')
      emit('changed', { action: 'retried', workId: targetId })
      if (props.visible && props.workId === targetId) {
        await loadDetail()
      }
    } else if (res.failed[0]) {
      notifyError(res.failed[0].message || `${label}失败`)
    }
  } catch (err) {
    notifyError(getErrorMessage(err, `${label}失败，请稍后重试。`))
  } finally {
    actionLoading.value = false
  }
}

async function handleDeleteWork() {
  if (!isDetailMatched.value || !matchedDetail.value) return
  const targetId = matchedDetail.value.id
  const sizeText =
    matchedDetail.value.size_bytes > 0 ? `（${formatBytes(matchedDetail.value.size_bytes)}）` : ''
  const ok = await confirmDanger({
    title: '删除作品',
    message: `删除后将移除本地文件${sizeText}并保留记录，以后不会自动下载该作品（如需恢复可手动重新下载）。确定删除吗？`,
    confirmText: sizeText ? `删除作品和${sizeText.slice(1, -1)}文件` : '删除作品',
  })
  if (!ok) return

  actionLoading.value = true
  try {
    const res = await api.deleteWorks([targetId])
    if (res.succeeded.length > 0) {
      notifySuccess('作品已删除，以后不会自动下载')
      mobileInfoOpen.value = false
      emit('changed', { action: 'deleted', workId: targetId })
    } else if (res.failed[0]) {
      notifyError(res.failed[0].message || '删除作品失败')
    }
  } catch (err) {
    notifyError(getErrorMessage(err, '删除作品失败，请稍后重试。'))
  } finally {
    actionLoading.value = false
  }
}

function closeViewer(fromPopstate = false) {
  stopActiveVideo()
  mobileInfoOpen.value = false
  dropdownOpen.value = false
  emit('update:visible', false)
  if (!fromPopstate && pushedHistoryState) {
    pushedHistoryState = false
    if (typeof window !== 'undefined') {
      window.history.back()
    }
  }
}

// 手机系统返回键先关查看器，不离开当前页面
function handlePopstate() {
  if (props.visible && pushedHistoryState) {
    pushedHistoryState = false
    closeViewer(true)
  }
}

// 手机左右滑动切换作品
let touchStartX = 0
let touchStartY = 0

function onTouchStart(e: TouchEvent) {
  const t = e.touches[0]
  if (!t) return
  touchStartX = t.clientX
  touchStartY = t.clientY
}

function onTouchEnd(e: TouchEvent) {
  const t = e.changedTouches[0]
  if (!t) return
  const dx = t.clientX - touchStartX
  const dy = t.clientY - touchStartY
  if (Math.abs(dx) < 48 || Math.abs(dx) <= Math.abs(dy)) return
  if (dx < 0 && props.canNext) {
    emit('next')
  } else if (dx > 0 && props.canPrev) {
    emit('prev')
  }
}

// 快捷键统一接管（打开“⋯”菜单时 Esc 先关菜单）
function handleGlobalKeydown(e: KeyboardEvent) {
  if (!props.visible) return
  if (document.querySelector('.el-message-box')) return

  const target = e.target as HTMLElement | null
  if (target) {
    const tag = target.tagName
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target.isContentEditable) {
      return
    }
  }

  if (e.key === 'Escape') {
    e.preventDefault()
    e.stopImmediatePropagation()
    if (dropdownOpen.value) {
      moreDropdownRef.value?.handleClose?.()
      dropdownOpen.value = false
    } else if (mobileInfoOpen.value) {
      mobileInfoOpen.value = false
    } else {
      closeViewer()
    }
    return
  }

  if (e.key === 'ArrowLeft') {
    e.preventDefault()
    e.stopImmediatePropagation()
    if (props.canPrev && !props.navigating) emit('prev')
    return
  }

  if (e.key === 'ArrowRight') {
    e.preventDefault()
    e.stopImmediatePropagation()
    if (props.canNext && !props.navigating) emit('next')
    return
  }

  if (e.code === 'Space' || e.key === ' ') {
    if (boundVideoKey) {
      e.preventDefault()
      e.stopImmediatePropagation()
      if (video.paused) {
        void video.play().catch(() => {})
      } else {
        video.pause()
      }
    }
  }
}

// 把唯一的播放器放进当前画面，并在作品或文件变化时换源播放
watch(
  [videoHostRef, activeFile, mediaReloadTick],
  ([host, file]) => {
    const work = matchedDetail.value
    if (!host || !file || !work || !file.exists || !isVideoMime(file.mime)) return
    if (video.parentElement !== host) host.replaceChildren(video)
    const key = `${work.id}-${file.index}-${mediaReloadTick.value}`
    if (key === boundVideoKey) return
    boundVideoKey = key
    video.src = file.url
    void playVideo()
  },
  { flush: 'post' },
)

document.addEventListener('click', unlockPlayerOnGesture, true)

watch(
  () => props.visible,
  (open) => {
    if (open) {
      if (!unlockScroll) unlockScroll = lockPageScroll()
      window.addEventListener('keydown', handleGlobalKeydown, true)
      window.addEventListener('popstate', handlePopstate)
      if (!pushedHistoryState && typeof window !== 'undefined') {
        try {
          window.history.pushState({ ...(window.history.state || {}), __viewerOpen: true }, '')
          pushedHistoryState = true
        } catch {
          pushedHistoryState = false
        }
      }
    } else {
      stopActiveVideo()
      window.removeEventListener('keydown', handleGlobalKeydown, true)
      window.removeEventListener('popstate', handlePopstate)
      unlockScroll?.()
      unlockScroll = null
    }
  },
  { immediate: true },
)

watch(
  () => [props.visible, props.workId] as const,
  ([visible, workId]) => {
    if (visible && workId) {
      void loadDetail()
    } else if (!visible) {
      requestSeq += 1
      abortActiveRequest()
      stopActiveVideo()
      loading.value = false
      detail.value = null
      error.value = null
      activeFileIndex.value = 0
      dropdownOpen.value = false
      clearMediaStates()
    }
  },
  { immediate: true },
)

onUnmounted(() => {
  requestSeq += 1
  abortActiveRequest()
  stopActiveVideo()
  document.removeEventListener('click', unlockPlayerOnGesture, true)
  window.removeEventListener('keydown', handleGlobalKeydown, true)
  window.removeEventListener('popstate', handlePopstate)
  unlockScroll?.()
  unlockScroll = null
})
</script>

<style scoped>
/* 两套主题下查看器整体统一深色，避免浅色主题下右侧白色割裂 */
.work-viewer {
  position: fixed;
  inset: 0;
  z-index: 2000;
  background: #0c0c0e;
  color: #f1f1ef;
  display: flex;
  overflow: hidden;
}

.viewer-stage {
  flex: 1;
  min-width: 0;
  position: relative;
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}

.stage-topbar {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  z-index: 10;
  height: calc(60px + env(safe-area-inset-top, 0px));
  padding: env(safe-area-inset-top, 0px) calc(18px + env(safe-area-inset-right, 0px)) 0
    calc(18px + env(safe-area-inset-left, 0px));
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: linear-gradient(to bottom, rgba(12, 12, 14, 0.72), transparent);
  pointer-events: none;
}

.stage-counter {
  font-size: 13px;
  color: #f1f1ef;
  background: rgba(27, 27, 29, 0.78);
  border: 1px solid rgba(255, 255, 255, 0.1);
  padding: 5px 14px;
  border-radius: 9999px;
  pointer-events: auto;
}

@supports (backdrop-filter: blur(10px)) {
  .stage-counter,
  .stage-icon-btn,
  .stage-nav-btn {
    backdrop-filter: blur(14px);
    -webkit-backdrop-filter: blur(14px);
  }
}

.stage-file-counter {
  color: #c2c2c7;
}

.stage-top-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  pointer-events: auto;
}

.stage-icon-btn {
  width: 40px;
  height: 40px;
  border-radius: 9999px;
  border: 1px solid rgba(255, 255, 255, 0.12);
  background: rgba(27, 27, 29, 0.78);
  color: #f1f1ef;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 18px;
  cursor: pointer;
  transition: background-color var(--app-transition), transform var(--app-transition);
}

.stage-icon-btn:hover:not(:disabled) {
  background: rgba(50, 50, 54, 0.94);
}

.stage-nav-btn {
  position: absolute;
  top: 50%;
  transform: translateY(-50%);
  z-index: 10;
  width: 44px;
  height: 44px;
  border-radius: 9999px;
  border: 1px solid rgba(255, 255, 255, 0.14);
  background: rgba(27, 27, 29, 0.76);
  color: #f1f1ef;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 20px;
  cursor: pointer;
  transition: background-color var(--app-transition);
}

.stage-nav-btn:hover:not(:disabled) {
  background: rgba(56, 56, 62, 0.94);
}

.stage-nav-prev {
  left: calc(16px + env(safe-area-inset-left, 0px));
}

.stage-nav-next {
  right: calc(16px + env(safe-area-inset-right, 0px));
}

.stage-canvas {
  flex: 1;
  min-height: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 58px 72px 16px;
}

.media-frame {
  width: 100%;
  height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
}

.stage-video-host {
  display: contents;
}

.stage-unmute-btn {
  position: absolute;
  top: calc(72px + env(safe-area-inset-top, 0px));
  left: 50%;
  transform: translateX(-50%);
  z-index: 9;
  padding: 10px 18px;
  border: 1px solid rgba(255, 255, 255, 0.24);
  border-radius: 9999px;
  background: rgba(24, 24, 27, 0.88);
  color: #ffffff;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
}

.stage-video-host :deep(.stage-video),
.stage-image {
  max-width: 100%;
  max-height: 100%;
  width: auto;
  height: auto;
  object-fit: contain;
  border-radius: 12px;
  background: #000;
}

.decode-banner {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 8px 16px;
  border-radius: 9999px;
  background: rgba(245, 184, 64, 0.16);
  border: 1px solid rgba(245, 184, 64, 0.36);
  color: #f5b840;
  font-size: 13px;
}

.decode-download-link {
  color: #f1f1ef;
  font-weight: 600;
  text-decoration: underline;
}

.stage-placeholder {
  text-align: center;
  color: #c2c2c7;
  padding: 24px;
  max-width: 420px;
  border-radius: 20px;
}

.stage-msg-title {
  margin: 0 0 8px;
  font-size: 16px;
  font-weight: 600;
  color: #f1f1ef;
}

.stage-msg-desc {
  margin: 0 0 14px;
  font-size: 13px;
  color: #96969d;
}

.thumb-strip {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 10px 16px 14px;
  overflow-x: auto;
  flex-shrink: 0;
}

.thumb-item {
  width: 52px;
  height: 52px;
  padding: 0;
  border: 2px solid transparent;
  border-radius: 12px;
  overflow: hidden;
  background: #1b1b1d;
  color: #f1f1ef;
  cursor: pointer;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: border-color var(--app-transition);
}

.thumb-item.active {
  border-color: #f1f1ef;
}

.thumb-item img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.thumb-badge {
  font-size: 11px;
}

/* 电脑端右侧 340px 深色信息栏 */
.viewer-sidebar {
  width: 340px;
  flex-shrink: 0;
  background: #161618;
  color: #f1f1ef;
  border-left: 1px solid #2b2b30;
  display: flex;
  flex-direction: column;
  height: 100%;
}

.sidebar-loading {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 13px;
}

.sidebar-inner {
  display: flex;
  flex-direction: column;
  height: 100%;
  padding: 22px 20px;
}

.info-scroll {
  flex: 1;
  overflow-y: auto;
  min-height: 0;
}

.info-title {
  margin: 0 0 12px;
  font-size: 16px;
  font-weight: 600;
  line-height: 1.5;
  color: #f1f1ef;
  word-break: break-word;
}

.info-author-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 14px;
}

.info-author {
  font-size: 14px;
  font-weight: 500;
  color: #c2c2c7;
}

.viewer-tag {
  display: inline-flex;
  align-items: center;
  height: 22px;
  padding: 0 9px;
  border-radius: 9999px;
  background: #262629;
  color: #c2c2c7;
  font-size: 12px;
  font-weight: 500;
}

.viewer-tag.tag-failed {
  background: rgba(255, 123, 123, 0.14);
  color: #ff7b7b;
}

.viewer-tag.tag-downloading {
  background: rgba(111, 163, 255, 0.16);
  color: #6fa3ff;
}

.viewer-tag.tag-deleted {
  background: rgba(245, 184, 64, 0.14);
  color: #f5b840;
}

.viewer-alert {
  padding: 10px 12px;
  border-radius: 14px;
  font-size: 12px;
  margin-bottom: 14px;
  line-height: 1.5;
}

.viewer-alert p {
  margin: 4px 0 0;
  opacity: 0.88;
}

.alert-danger {
  background: rgba(255, 123, 123, 0.12);
  border: 1px solid rgba(255, 123, 123, 0.28);
  color: #ff7b7b;
}

.alert-warning {
  background: rgba(245, 184, 64, 0.12);
  border: 1px solid rgba(245, 184, 64, 0.28);
  color: #f5b840;
}

.alert-neutral {
  background: #262629;
  color: #c2c2c7;
}

.viewer-muted {
  color: #96969d;
}

.info-dl {
  margin: 0;
  padding: 14px 0;
  border-top: 1px solid #2b2b30;
  border-bottom: 1px solid #2b2b30;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.info-kv {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  font-size: 13px;
}

.info-kv dt {
  color: #96969d;
  flex-shrink: 0;
}

.info-kv dd {
  margin: 0;
  color: #f1f1ef;
  text-align: right;
  word-break: break-word;
}

.info-link-row {
  margin-top: 14px;
}

.origin-link {
  font-size: 13px;
  color: #c2c2c7;
}

.origin-link:hover {
  color: #f1f1ef;
}

.sidebar-footer {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid #2b2b30;
  display: flex;
  align-items: center;
  gap: 8px;
}

.viewer-pill-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 38px;
  padding: 0 18px;
  border-radius: 9999px;
  border: 1px solid #323236;
  background: #262629;
  color: #f1f1ef;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  text-decoration: none;
  transition: background-color var(--app-transition), opacity var(--app-transition);
}

.viewer-pill-btn:hover:not(:disabled) {
  background: #323236;
  text-decoration: none;
}

.viewer-pill-btn.primary {
  background: #f1f1ef;
  border-color: #f1f1ef;
  color: #1a1a1c;
  font-weight: 600;
}

.viewer-pill-btn.primary:hover:not(:disabled) {
  background: #dcdcd8;
}

.viewer-pill-btn.icon-only {
  width: 38px;
  padding: 0;
}

.viewer-pill-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.download-primary-btn {
  flex: 1;
}

.kbd-hint {
  margin-top: 12px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  color: #96969d;
}

.mobile-bottom-bar {
  display: none;
}

.mobile-info-content {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.mobile-info-title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--app-text);
}

.mobile-info-dl {
  margin: 0;
  padding: 12px 0;
  border-top: 1px solid var(--app-border);
  border-bottom: 1px solid var(--app-border);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.mobile-info-kv {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  font-size: 13px;
}

.mobile-info-kv dt {
  color: var(--app-text-muted);
}

.mobile-info-kv dd {
  margin: 0;
  color: var(--app-text);
}

.mobile-info-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

@media (max-width: 767px) {
  .stage-canvas {
    padding: 58px 10px 12px;
  }

  .stage-nav-btn {
    width: 38px;
    height: 38px;
    opacity: 0.78;
  }

  .stage-nav-prev {
    left: calc(8px + env(safe-area-inset-left, 0px));
  }

  .stage-nav-next {
    right: calc(8px + env(safe-area-inset-right, 0px));
  }

  .mobile-bottom-bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 12px calc(16px + env(safe-area-inset-right, 0px))
      calc(12px + env(safe-area-inset-bottom, 0px))
      calc(16px + env(safe-area-inset-left, 0px));
    background: rgba(22, 22, 24, 0.92);
    border-top: 1px solid #2b2b30;
    cursor: pointer;
  }

  .mobile-bar-text {
    min-width: 0;
    flex: 1;
  }

  .mobile-bar-title {
    font-size: 14px;
    font-weight: 500;
    color: #f1f1ef;
  }

  .mobile-bar-sub {
    font-size: 12px;
    color: #96969d;
    margin-top: 2px;
  }

  .mobile-bar-more {
    flex-shrink: 0;
    font-size: 13px;
    color: #f1f1ef;
    font-weight: 500;
  }
}
</style>
