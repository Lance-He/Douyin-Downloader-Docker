<template>
  <div
    ref="outerRef"
    class="feed-root"
    :class="{
      'is-mobile': isFeedMobile,
      'is-rotated': isRotated,
      'is-fullscreen': isFullscreen,
    }"
  >
    <div
      ref="stageRef"
      class="feed-stage"
      :style="rotatedStageStyle"
      @wheel.passive="onWheel"
    >
      <!-- 顶部栏：手机返回、排序切换、只看博主标签、旋转按钮 -->
      <header class="feed-topbar">
        <div class="feed-topbar-left">
          <button
            v-if="isFeedMobile"
            type="button"
            class="feed-glass-btn touch-target"
            aria-label="返回"
            @click="handleBack"
          >
            <el-icon><ArrowLeft /></el-icon>
          </button>

          <div class="feed-sort-group" role="group" aria-label="排序方式">
            <button
              type="button"
              class="feed-sort-btn"
              :class="{ active: sortMode === 'random' }"
              @click="switchSortMode('random')"
            >
              随机
            </button>
            <button
              type="button"
              class="feed-sort-btn"
              :class="{ active: sortMode === 'latest' }"
              @click="switchSortMode('latest')"
            >
              最新
            </button>
          </div>

          <button
            v-if="authorFilter"
            type="button"
            class="feed-author-chip"
            aria-label="退出只看博主，返回全部"
            @click="clearAuthorFilter"
          >
            <span class="truncate-1">只看：{{ authorFilter.name }}</span>
            <el-icon><Close /></el-icon>
          </button>
        </div>

        <div class="feed-topbar-right">
          <span v-if="queueState.queue.length > 0" class="feed-counter num-tabular">
            {{ queueState.index + 1 }} / {{ queueState.queue.length }}
          </span>
          <button
            v-if="isFeedMobile"
            type="button"
            class="feed-glass-pill touch-target"
            :aria-label="isRotated ? '恢复竖屏' : '旋转画面'"
            @click="toggleRotation"
          >
            <el-icon><RefreshRight /></el-icon>
            <span>{{ isRotated ? '恢复' : '旋转' }}</span>
          </button>
        </div>
      </header>

      <!-- iPhone / 移动端添加到主屏幕的一次性可关闭提示 -->
      <div v-if="showPwaTip" class="feed-pwa-tip" role="status">
        <span>在分享菜单选择“添加到主屏幕”，从图标打开后没有工具栏，可能需要重新登录一次。</span>
        <button
          type="button"
          class="feed-pwa-close"
          aria-label="关闭提示"
          @click="dismissPwaTip"
        >
          <el-icon><Close /></el-icon>
        </button>
      </div>

      <!-- 列表加载 / 错误 / 空状态 -->
      <div v-if="listLoading" class="feed-center-state" role="status">
        <DotMatrixLoader caption="正在加载作品…" />
      </div>

      <div v-else-if="listError" class="feed-center-state" role="alert">
        <p class="feed-state-title">加载作品列表失败</p>
        <p class="feed-state-desc">{{ listError }}</p>
        <div class="feed-state-actions">
          <button type="button" class="feed-pill-action primary" @click="loadFeedIds">重试</button>
          <button v-if="authorFilter" type="button" class="feed-pill-action" @click="clearAuthorFilter">
            返回全部
          </button>
        </div>
      </div>

      <div v-else-if="queueState.queue.length === 0" class="feed-center-state">
        <p class="feed-state-title">
          {{ authorFilter ? `「${authorFilter.name}」暂无已下载作品` : '还没有可播放的已下载作品' }}
        </p>
        <p class="feed-state-desc">
          {{
            authorFilter
              ? '可以返回全部作品继续浏览。'
              : '先在“博主订阅”添加博主并完成下载，作品就会出现在这里。'
          }}
        </p>
        <div class="feed-state-actions">
          <button v-if="authorFilter" type="button" class="feed-pill-action primary" @click="clearAuthorFilter">
            返回全部作品
          </button>
          <RouterLink v-else to="/works" class="feed-pill-action primary">前往作品页</RouterLink>
          <RouterLink v-if="!authorFilter" to="/subscriptions" class="feed-pill-action">
            前往博主订阅
          </RouterLink>
        </div>
      </div>

      <!-- 主滑动与播放舞台 -->
      <div
        v-else
        class="feed-deck"
        @touchstart="onStageTouchStart"
        @touchmove="onStageTouchMove"
        @touchend="onStageTouchEnd"
        @touchcancel="onStageTouchCancel"
        @click="onStageClick"
      >
        <div
          class="feed-track"
          :class="{ 'is-animating': trackAnimating }"
          :style="{ transform: `translate3d(0, ${trackOffsetPx}px, 0)` }"
        >
          <!-- 上一个占位槽（封面图） -->
          <div class="feed-slide feed-slide-prev">
            <img
              v-if="prevDetail?.cover_url"
              :src="prevDetail.cover_url"
              :alt="prevDetail.title || '上一个作品'"
              class="feed-cover-preview"
            />
          </div>

          <!-- 当前作品槽 -->
          <div class="feed-slide feed-slide-current">
            <!-- 多文件（图集 / 实况）分段进度指示 -->
            <div
              v-if="currentDetail && currentDetail.files.length > 1"
              class="feed-segments"
              aria-label="作品文件进度"
              @click.stop
            >
              <button
                v-for="(f, idx) in currentDetail.files"
                :key="f.index"
                type="button"
                class="feed-segment-btn"
                :aria-label="`切换到第 ${idx + 1} 项`"
                @click="jumpToFileIndex(idx)"
              >
                <span
                  class="feed-segment-fill"
                  :class="{
                    done: idx < activeFileIndex,
                    active: idx === activeFileIndex,
                  }"
                />
              </button>
            </div>

            <!-- 详情加载中 -->
            <div v-if="currentDetailLoading && !currentDetail" class="feed-center-state" role="status">
              <DotMatrixLoader caption="正在加载作品…" />
            </div>

            <!-- 网络错误（不自动跳过，允许重试或切换下一个） -->
            <div v-else-if="currentDetailError" class="feed-center-state" role="alert" @click.stop>
              <p class="feed-state-title">加载作品失败</p>
              <p class="feed-state-desc">{{ currentDetailError }}</p>
              <div class="feed-state-actions">
                <button type="button" class="feed-pill-action primary" @click="retryCurrentDetail">
                  重试
                </button>
                <button
                  v-if="canNext"
                  type="button"
                  class="feed-pill-action"
                  @click="goNext()"
                >
                  看下一个
                </button>
              </div>
            </div>

            <!-- 正常详情 -->
            <template v-else-if="currentDetail">
              <!-- 无文件或文件缺失 -->
              <div
                v-if="!activeFile || !activeFile.exists"
                class="feed-center-state"
                role="alert"
                @click.stop
              >
                <p class="feed-state-title">本地文件已缺失</p>
                <p class="feed-state-desc">该文件已不在磁盘上，可继续切换到下一个作品。</p>
                <div class="feed-state-actions">
                  <button v-if="canNext" type="button" class="feed-pill-action primary" @click="goNext()">
                    下一个作品
                  </button>
                </div>
              </div>

              <!-- 视频播放器宿主（挂载复用池的 active <video>） -->
              <div
                v-else-if="isActiveVideo"
                class="feed-media-box"
              >
                <div ref="currentVideoHostRef" class="feed-video-host" />
                <img
                  v-if="currentDetail.cover_url && !videoFrameReady && !videoDecodeError"
                  :src="currentDetail.cover_url"
                  :alt="currentDetail.title || ''"
                  class="feed-poster-overlay"
                />
                <div v-if="videoDecodeError" class="feed-error-overlay" role="alert" @click.stop>
                  <p class="feed-state-title">视频无法播放或解码失败</p>
                  <p class="feed-state-desc">
                    {{ activeFile.codec ? `编码：${activeFile.codec.toUpperCase()}，` : '' }}浏览器无法解码此视频，可以下载到本机或切换下一个。
                  </p>
                  <div class="feed-state-actions">
                    <a
                      :href="buildDownloadUrl(activeFile.url)"
                      :download="activeFile.name"
                      class="feed-pill-action primary"
                    >
                      下载到本机
                    </a>
                    <button v-if="canNext" type="button" class="feed-pill-action" @click="goNext()">
                      下一个
                    </button>
                  </div>
                </div>
              </div>

              <!-- 图片（图集 / 实况图片项） -->
              <div v-else-if="isActiveImage" class="feed-media-box">
                <div v-if="imageLoadError" class="feed-error-overlay" role="alert" @click.stop>
                  <p class="feed-state-title">图片加载失败</p>
                  <p class="feed-state-desc">无法在线预览此图片，可下载到本机或切换下一个。</p>
                  <div class="feed-state-actions">
                    <a
                      :href="buildDownloadUrl(activeFile.url)"
                      :download="activeFile.name"
                      class="feed-pill-action primary"
                    >
                      下载到本机
                    </a>
                    <button v-if="canNext" type="button" class="feed-pill-action" @click="goNext()">
                      下一个
                    </button>
                  </div>
                </div>
                <img
                  v-else
                  :key="`${currentDetail.id}-${activeFile.index}`"
                  :src="activeFile.url"
                  :alt="activeFile.name"
                  class="feed-image-el"
                  draggable="false"
                  @error="imageLoadError = true"
                />
              </div>

              <!-- 其他不支持在线预览的格式 -->
              <div v-else class="feed-center-state" @click.stop>
                <p class="feed-state-title">暂不支持在线预览此格式</p>
                <div class="feed-state-actions">
                  <a
                    :href="buildDownloadUrl(activeFile.url)"
                    :download="activeFile.name"
                    class="feed-pill-action primary"
                  >
                    下载到本机
                  </a>
                  <button v-if="canNext" type="button" class="feed-pill-action" @click="goNext()">
                    下一个
                  </button>
                </div>
              </div>
            </template>

            <!-- 暂停指示图标 -->
            <div v-if="isPaused && currentDetail && !currentDetailError && activeFile?.exists" class="feed-pause-badge" aria-hidden="true">
              <el-icon><CaretRight /></el-icon>
            </div>

            <!-- 浏览器拦截有声播放时的开声音按钮 -->
            <button
              v-if="autoplayBlockedMuted && isActiveVideo && !videoDecodeError"
              type="button"
              class="feed-unmute-banner"
              @click.stop="handleUnmuteBannerClick"
            >
              <svg class="feed-speaker-svg" viewBox="0 0 24 24" aria-hidden="true">
                <path
                  d="M11 5L6 9H3v6h3l5 4V5z"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="2"
                  stroke-linejoin="round"
                />
                <path
                  d="M22 9l-6 6M16 9l6 6"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="2"
                  stroke-linecap="round"
                />
              </svg>
              <span>点击开声音</span>
            </button>
          </div>

          <!-- 下一个预加载槽（封面 + 复用池 standby <video>） -->
          <div class="feed-slide feed-slide-next">
            <div ref="nextVideoHostRef" class="feed-video-host" />
            <img
              v-if="nextDetail?.cover_url"
              :src="nextDetail.cover_url"
              :alt="nextDetail.title || '下一个作品'"
              class="feed-cover-preview"
            />
          </div>
        </div>

        <!-- 底部信息与操作覆盖层 -->
        <div v-if="currentDetail" class="feed-overlay-bottom" @click.stop>
          <div class="feed-info-col">
            <div class="feed-author-row">
              <span class="feed-author-name">@{{ currentDetail.author_name }}</span>
              <span class="feed-type-badge">{{ workTypeLabel(currentDetail.type) }}</span>
              <span v-if="currentDetail.files.length > 1" class="feed-type-badge num-tabular">
                {{ activeFileIndex + 1 }} / {{ currentDetail.files.length }}
              </span>
            </div>
            <button
              type="button"
              class="feed-title-btn"
              :class="{ expanded: titleExpanded }"
              :aria-expanded="titleExpanded"
              @click="titleExpanded = !titleExpanded"
            >
              {{ currentDetail.title || '无标题作品' }}
            </button>
            <div class="feed-pub-time num-tabular">
              发布于 {{ formatDate(currentDetail.published_at) }}
            </div>
          </div>

          <!-- 右侧操作栏 -->
          <aside class="feed-actions-rail" aria-label="作品操作">
            <!-- 电脑端上下切换按钮 -->
            <template v-if="!isFeedMobile">
              <button
                type="button"
                class="feed-rail-btn"
                aria-label="上一个作品"
                :disabled="!canPrev"
                @click="goPrev()"
              >
                <span class="feed-rail-icon"><el-icon><ArrowUp /></el-icon></span>
                <span class="feed-rail-label">上一个</span>
              </button>
              <button
                type="button"
                class="feed-rail-btn"
                aria-label="下一个作品"
                :disabled="!canNext"
                @click="goNext()"
              >
                <span class="feed-rail-icon"><el-icon><ArrowDown /></el-icon></span>
                <span class="feed-rail-label">下一个</span>
              </button>
            </template>

            <button
              v-if="currentDetail.subscription_id !== null"
              type="button"
              class="feed-rail-btn"
              :class="{ active: authorFilter?.id === currentDetail.subscription_id }"
              :aria-label="authorFilter?.id === currentDetail.subscription_id ? '返回全部作品' : '只看这个博主'"
              @click="toggleAuthorFilter"
            >
              <span class="feed-rail-icon"><el-icon><User /></el-icon></span>
              <span class="feed-rail-label">
                {{ authorFilter?.id === currentDetail.subscription_id ? '看全部' : '只看TA' }}
              </span>
            </button>

            <button
              type="button"
              class="feed-rail-btn"
              aria-label="作品详情"
              @click="detailOpen = true"
            >
              <span class="feed-rail-icon"><el-icon><InfoFilled /></el-icon></span>
              <span class="feed-rail-label">详情</span>
            </button>

            <a
              v-if="activeFile && activeFile.exists"
              :href="buildDownloadUrl(activeFile.url)"
              :download="activeFile.name"
              class="feed-rail-btn"
              aria-label="下载到本机"
            >
              <span class="feed-rail-icon"><el-icon><Download /></el-icon></span>
              <span class="feed-rail-label">下载</span>
            </a>

            <button
              type="button"
              class="feed-rail-btn"
              aria-label="删除作品"
              @click="openDeleteConfirm"
            >
              <span class="feed-rail-icon"><el-icon><Delete /></el-icon></span>
              <span class="feed-rail-label">删除</span>
            </button>

            <button
              type="button"
              class="feed-rail-btn"
              :aria-label="effectiveMuted ? '开启声音' : '静音'"
              @click="toggleMute"
            >
              <span class="feed-rail-icon">
                <svg v-if="effectiveMuted" class="feed-speaker-svg" viewBox="0 0 24 24" aria-hidden="true">
                  <path
                    d="M11 5L6 9H3v6h3l5 4V5z"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="2"
                    stroke-linejoin="round"
                  />
                  <path
                    d="M22 9l-6 6M16 9l6 6"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="2"
                    stroke-linecap="round"
                  />
                </svg>
                <svg v-else class="feed-speaker-svg" viewBox="0 0 24 24" aria-hidden="true">
                  <path
                    d="M11 5L6 9H3v6h3l5 4V5z"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="2"
                    stroke-linejoin="round"
                  />
                  <path
                    d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="2"
                    stroke-linecap="round"
                  />
                </svg>
              </span>
              <span class="feed-rail-label">{{ effectiveMuted ? '已静音' : '声音' }}</span>
            </button>

            <button
              v-if="!isFeedMobile && fullscreenSupported"
              type="button"
              class="feed-rail-btn"
              :aria-label="isFullscreen ? '退出全屏' : '全屏播放'"
              @click="toggleDesktopFullscreen"
            >
              <span class="feed-rail-icon"><el-icon><FullScreen /></el-icon></span>
              <span class="feed-rail-label">{{ isFullscreen ? '退出' : '全屏' }}</span>
            </button>
          </aside>
        </div>

        <!-- 底部进度条（手机端悬浮在舞台底部） -->
        <div
          v-if="isFeedMobile && isActiveVideo && !videoDecodeError"
          class="feed-controls-bar"
          @click.stop
        >
          <div
            ref="progressBarRef"
            class="feed-progress-hit"
            role="slider"
            aria-label="播放进度"
            :aria-valuemin="0"
            :aria-valuemax="Math.round(videoDuration)"
            :aria-valuenow="Math.round(videoCurrentTime)"
            tabindex="0"
            @pointerdown="onProgressPointerDown"
            @touchstart.stop.prevent="onProgressTouchStart"
            @touchmove.stop.prevent="onProgressTouchMove"
            @touchend.stop.prevent="onProgressTouchEnd"
            @touchcancel.stop.prevent="onProgressTouchEnd"
          >
            <div class="feed-progress-track">
              <div class="feed-progress-fill" :style="{ width: `${progressPercent}%` }" />
              <div class="feed-progress-thumb" :style="{ left: `${progressPercent}%` }" />
            </div>
          </div>
        </div>
      </div>

      <!-- 电脑端底部独立控制条（位于舞台下方，不遮挡视频底部，全屏时同在 stage 内） -->
      <div
        v-if="!isFeedMobile && isActiveVideo && !videoDecodeError"
        class="feed-controls-bar is-desktop"
        @click.stop
      >
        <button
          type="button"
          class="feed-bar-icon-btn"
          :aria-label="isPaused ? '播放' : '暂停'"
          @click="togglePlayPause"
        >
          <el-icon><CaretRight v-if="isPaused" /><VideoPause v-else /></el-icon>
        </button>

        <div
          ref="progressBarRef"
          class="feed-progress-hit"
          role="slider"
          aria-label="播放进度"
          :aria-valuemin="0"
          :aria-valuemax="Math.round(videoDuration)"
          :aria-valuenow="Math.round(videoCurrentTime)"
          tabindex="0"
          @pointerdown="onProgressPointerDown"
          @touchstart.stop.prevent="onProgressTouchStart"
          @touchmove.stop.prevent="onProgressTouchMove"
          @touchend.stop.prevent="onProgressTouchEnd"
          @touchcancel.stop.prevent="onProgressTouchEnd"
        >
          <div class="feed-progress-track">
            <div class="feed-progress-fill" :style="{ width: `${progressPercent}%` }" />
            <div class="feed-progress-thumb" :style="{ left: `${progressPercent}%` }" />
          </div>
        </div>

        <span class="feed-time-text num-tabular">
          {{ formatDuration(videoCurrentTime) }} / {{ formatDuration(videoDuration) }}
        </span>

        <div class="feed-volume-box">
          <button
            type="button"
            class="feed-bar-icon-btn"
            :aria-label="effectiveMuted ? '取消静音' : '静音'"
            @click="toggleMute"
          >
            <svg v-if="effectiveMuted" class="feed-speaker-svg" viewBox="0 0 24 24" aria-hidden="true">
              <path
                d="M11 5L6 9H3v6h3l5 4V5z"
                fill="none"
                stroke="currentColor"
                stroke-width="2"
                stroke-linejoin="round"
              />
              <path
                d="M22 9l-6 6M16 9l6 6"
                fill="none"
                stroke="currentColor"
                stroke-width="2"
                stroke-linecap="round"
              />
            </svg>
            <svg v-else class="feed-speaker-svg" viewBox="0 0 24 24" aria-hidden="true">
              <path
                d="M11 5L6 9H3v6h3l5 4V5z"
                fill="none"
                stroke="currentColor"
                stroke-width="2"
                stroke-linejoin="round"
              />
              <path
                d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"
                fill="none"
                stroke="currentColor"
                stroke-width="2"
                stroke-linecap="round"
              />
            </svg>
          </button>
          <input
            type="range"
            min="0"
            max="1"
            step="0.05"
            class="feed-volume-slider"
            aria-label="音量"
            :value="effectiveMuted ? 0 : userVolume"
            @input="onVolumeInput"
            @change="blurVolumeSlider"
            @pointerup="blurVolumeSlider"
          />
        </div>
      </div>

      <!-- 作品详情弹层（挂载在旋转舞台内，旋转时方向与画面一致） -->
      <FeedDetailModal
        v-model:visible="detailOpen"
        :work="currentDetail"
        :active-file="activeFile"
        :is-mobile="isFeedMobile"
      />

      <!-- 删除确认（放在舞台内，全屏和旋转时才能正常显示） -->
      <FeedDeleteConfirm
        :work="deleteTarget"
        :deleting="deleting"
        :error="deleteError"
        @cancel="closeDeleteConfirm"
        @confirm="confirmDelete"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  CaretRight,
  Close,
  Delete,
  Download,
  FullScreen,
  InfoFilled,
  RefreshRight,
  User,
  VideoPause,
} from '@element-plus/icons-vue'
import { api } from '@/api/endpoints'
import { ApiRequestError, getErrorMessage } from '@/api/client'
import type { WorkDetail, WorkFile } from '@/api/types'
import { appState } from '@/state/appState'
import {
  buildDownloadUrl,
  formatDate,
  formatDuration,
  workTypeLabel,
} from '@/utils/format'
import { notifyInfo, notifySuccess } from '@/utils/feedback'
import { lockPageScroll } from '@/utils/scrollLock'
import { useIsFeedMobile } from '@/utils/viewport'
import {
  canUseFullscreen,
  exitElementFullscreen,
  getFullscreenElement,
  isStandaloneDisplayMode,
  requestElementFullscreen,
} from '@/utils/mobileViewport'
import {
  advanceFeedQueue,
  canAdvanceQueue,
  canRetreatQueue,
  canReuseStandbySlot,
  computeProgressRatio,
  createFeedQueue,
  getAutoAdvanceDelayMs,
  getCurrentWorkId,
  getNextWorkId,
  getPreloadableFirstVideoFile,
  getPrevWorkId,
  isImageMime,
  isVideoMime,
  mapGestureDelta,
  nextFileIndex,
  parseStoredVolume,
  prevFileIndex,
  removeIdFromQueue,
  resolveGestureAxis,
  resolveTouchStartAction,
  resolveUnmutedVolume,
  retreatFeedQueue,
  shouldCommitSwipe,
  shouldSkipWorkOnDetailResult,
  shouldSyncVideoPauseEvent,
  WheelGestureGate,
  type FeedQueueState,
  type FeedSortMode,
  type GestureAxis,
} from '@/utils/feedLogic'
import { sharedFeedVideoPool } from '@/utils/feedVideoPool'
import DotMatrixLoader from '@/components/leibox/DotMatrixLoader.vue'
import FeedDeleteConfirm from '@/components/feed/FeedDeleteConfirm.vue'
import FeedDetailModal from '@/components/feed/FeedDetailModal.vue'

const SORT_STORAGE_KEY = 'dy_feed_sort'
const MUTED_STORAGE_KEY = 'dy_feed_muted'
const VOLUME_STORAGE_KEY = 'dy_feed_volume'
const PWA_TIP_DISMISSED_KEY = 'dy_feed_pwa_tip_dismissed'
const MAX_DETAIL_CACHE = 8

function readStoredSort(): FeedSortMode {
  if (typeof window === 'undefined') return 'random'
  try {
    return window.localStorage.getItem(SORT_STORAGE_KEY) === 'latest' ? 'latest' : 'random'
  } catch {
    return 'random'
  }
}

function readStoredMuted(): boolean {
  if (typeof window === 'undefined') return false
  try {
    return window.localStorage.getItem(MUTED_STORAGE_KEY) === 'true'
  } catch {
    return false
  }
}

function readStoredVolume(): number {
  if (typeof window === 'undefined') return 1
  try {
    return parseStoredVolume(window.localStorage.getItem(VOLUME_STORAGE_KEY))
  } catch {
    return 1
  }
}

function readPwaTipDismissed(): boolean {
  if (typeof window === 'undefined') return true
  try {
    return window.localStorage.getItem(PWA_TIP_DISMISSED_KEY) === '1'
  } catch {
    return true
  }
}

const router = useRouter()
const isFeedMobile = useIsFeedMobile()
const fullscreenSupported = canUseFullscreen()

const outerRef = ref<HTMLElement | null>(null)
const stageRef = ref<HTMLElement | null>(null)
const currentVideoHostRef = ref<HTMLElement | null>(null)
const nextVideoHostRef = ref<HTMLElement | null>(null)
const progressBarRef = ref<HTMLElement | null>(null)

// 偏好与筛选状态
const sortMode = ref<FeedSortMode>(readStoredSort())
const initialStoredVolume = readStoredVolume()
const userMuted = ref<boolean>(readStoredMuted() || initialStoredVolume === 0)
const userVolume = ref<number>(initialStoredVolume)
const lastAudibleVolume = ref<number>(initialStoredVolume > 0 ? initialStoredVolume : 1)
const autoplayBlockedMuted = ref(false)
const authorFilter = ref<{ id: number; name: string } | null>(null)
const pwaTipDismissed = ref<boolean>(readPwaTipDismissed())

// 页面内旋转与全屏状态
const isRotated = ref(false)
const isFullscreen = ref(false)
const outerSize = ref({ width: 0, height: 0 })

// 列表与详情状态
const listLoading = ref(true)
const listError = ref<string | null>(null)
const queueState = ref<FeedQueueState>(createFeedQueue([], sortMode.value))

const detailCache = new Map<number, WorkDetail>()
const currentDetail = ref<WorkDetail | null>(null)
const nextDetail = ref<WorkDetail | null>(null)
const prevDetail = ref<WorkDetail | null>(null)
const currentDetailLoading = ref(false)
const currentDetailError = ref<string | null>(null)

// 播放状态
const activeFileIndex = ref(0)
const isPaused = ref(false)
const titleExpanded = ref(false)
const detailOpen = ref(false)
const deleteTarget = ref<WorkDetail | null>(null)
const deleting = ref(false)
const deleteError = ref<string | null>(null)
const overlayOpen = computed(() => detailOpen.value || deleteTarget.value !== null)
const videoCurrentTime = ref(0)
const videoDuration = ref(0)
const videoFrameReady = ref(false)
const videoDecodeError = ref(false)
const imageLoadError = ref(false)

// 滑动舞台状态
const trackOffsetPx = ref(0)
const trackAnimating = ref(false)

let unlockScroll: (() => void) | null = null
let resizeObserver: ResizeObserver | null = null
let feedListController: AbortController | null = null
let detailController: AbortController | null = null
let detailRequestSeq = 0
let autoAdvanceTimer: ReturnType<typeof setTimeout> | null = null
let unmounted = false
let swipeCommitTimer: ReturnType<typeof setTimeout> | null = null
let activeVideoListenersCleanup: (() => void) | null = null
let isSeekingProgress = false
let isSwitchingSlide = false
const wheelGate = new WheelGestureGate()

const effectiveMuted = computed(() => userMuted.value || autoplayBlockedMuted.value)

const showPwaTip = computed(
  () => isFeedMobile.value && !pwaTipDismissed.value && !isStandaloneDisplayMode(),
)

const activeFile = computed<WorkFile | null>(() => {
  if (!currentDetail.value || currentDetail.value.files.length === 0) return null
  return currentDetail.value.files[activeFileIndex.value] ?? currentDetail.value.files[0] ?? null
})

const isActiveVideo = computed(() =>
  Boolean(activeFile.value && activeFile.value.exists && isVideoMime(activeFile.value.mime)),
)

const isActiveImage = computed(() =>
  Boolean(activeFile.value && activeFile.value.exists && isImageMime(activeFile.value.mime)),
)

const canPrev = computed(() => canRetreatQueue(queueState.value))
const canNext = computed(() => canAdvanceQueue(queueState.value))

const progressPercent = computed(() => {
  if (!videoDuration.value || videoDuration.value <= 0) return 0
  return Math.max(0, Math.min(100, (videoCurrentTime.value / videoDuration.value) * 100))
})

const rotatedStageStyle = computed<Record<string, string>>(() => {
  if (!isRotated.value) return {} as Record<string, string>
  const w = outerSize.value.width || (typeof window !== 'undefined' ? window.innerWidth : 390)
  const h = outerSize.value.height || (typeof window !== 'undefined' ? window.innerHeight : 844)
  return {
    position: 'absolute',
    top: '50%',
    left: '50%',
    width: `${h}px`,
    height: `${w}px`,
    transform: 'translate(-50%, -50%) rotate(90deg)',
  }
})

function cacheDetail(work: WorkDetail) {
  detailCache.delete(work.id)
  detailCache.set(work.id, work)
  while (detailCache.size > MAX_DETAIL_CACHE) {
    const oldest = detailCache.keys().next().value
    if (oldest !== undefined) detailCache.delete(oldest)
  }
}

function getLogicalStageHeight(): number {
  const el = stageRef.value
  if (!el) return typeof window !== 'undefined' ? window.innerHeight : 800
  return el.clientHeight || 800
}

function clearAutoAdvanceTimer() {
  if (autoAdvanceTimer) {
    clearTimeout(autoAdvanceTimer)
    autoAdvanceTimer = null
  }
}

function scheduleAutoAdvanceIfNeeded() {
  clearAutoAdvanceTimer()
  if (isPaused.value || document.hidden || !currentDetail.value) return
  const delay = getAutoAdvanceDelayMs(
    currentDetail.value.type,
    activeFile.value,
    currentDetail.value.files.length,
  )
  if (delay === null) return
  autoAdvanceTimer = setTimeout(() => {
    if (!currentDetail.value || isPaused.value || document.hidden) return
    const nextIdx = nextFileIndex(activeFileIndex.value, currentDetail.value.files.length)
    switchActiveFileIndex(nextIdx)
  }, delay)
}

function detachActiveVideoListeners() {
  if (activeVideoListenersCleanup) {
    activeVideoListenersCleanup()
    activeVideoListenersCleanup = null
  }
}

function attachActiveVideoListeners(video: HTMLVideoElement) {
  detachActiveVideoListeners()
  const onTimeUpdate = () => {
    if (!isSeekingProgress) {
      videoCurrentTime.value = video.currentTime || 0
    }
  }
  const onDurationChange = () => {
    videoDuration.value = Number.isFinite(video.duration) ? video.duration : 0
  }
  const onPlay = () => {
    isPaused.value = false
  }
  const onPause = () => {
    if (
      shouldSyncVideoPauseEvent({
        isSwitching: isSwitchingSlide,
        hasSrc: Boolean(video.getAttribute('src')),
        ended: video.ended,
        pageHidden: document.hidden,
      })
    ) {
      isPaused.value = true
    }
  }
  const onLoadedData = () => {
    if (video.videoWidth > 0) {
      videoFrameReady.value = true
      videoDecodeError.value = false
    } else {
      videoDecodeError.value = true
    }
    onDurationChange()
  }
  const onPlaying = () => {
    if (video.videoWidth > 0) {
      videoFrameReady.value = true
      videoDecodeError.value = false
    }
  }
  const onError = () => {
    if (video.getAttribute('src')) {
      videoDecodeError.value = true
    }
  }
  const onEnded = () => {
    const detail = currentDetail.value
    if (!detail) return
    // 实况等多文件作品：视频播完自动进入下一项，最后一项后循环回第 0 项
    if (detail.files.length > 1) {
      const nextIdx = nextFileIndex(activeFileIndex.value, detail.files.length)
      switchActiveFileIndex(nextIdx)
    }
  }

  video.addEventListener('timeupdate', onTimeUpdate)
  video.addEventListener('durationchange', onDurationChange)
  video.addEventListener('play', onPlay)
  video.addEventListener('pause', onPause)
  video.addEventListener('loadeddata', onLoadedData)
  video.addEventListener('playing', onPlaying)
  video.addEventListener('error', onError)
  video.addEventListener('ended', onEnded)

  activeVideoListenersCleanup = () => {
    video.removeEventListener('timeupdate', onTimeUpdate)
    video.removeEventListener('durationchange', onDurationChange)
    video.removeEventListener('play', onPlay)
    video.removeEventListener('pause', onPause)
    video.removeEventListener('loadeddata', onLoadedData)
    video.removeEventListener('playing', onPlaying)
    video.removeEventListener('error', onError)
    video.removeEventListener('ended', onEnded)
  }
}

async function startActiveVideoPlayback(video: HTMLVideoElement) {
  const effectiveVol = userMuted.value
    ? userVolume.value
    : resolveUnmutedVolume(userVolume.value, lastAudibleVolume.value)
  if (!userMuted.value && userVolume.value === 0) {
    userVolume.value = effectiveVol
  }
  video.volume = effectiveVol
  video.muted = userMuted.value
  try {
    await video.play()
    autoplayBlockedMuted.value = false
    isPaused.value = false
  } catch (err) {
    // 浏览器拦截有声自动播放：退回静音播放并提示，不写入用户声音偏好
    if (!userMuted.value && err instanceof DOMException && err.name === 'NotAllowedError') {
      autoplayBlockedMuted.value = true
      video.muted = true
      try {
        await video.play()
        isPaused.value = false
      } catch {
        isPaused.value = true
      }
    } else if (err instanceof DOMException && err.name === 'AbortError') {
      // 快速切换作品导致的 play 中断，忽略
    } else {
      isPaused.value = true
    }
  }
}

async function syncVideoPoolAndPlayback() {
  clearAutoAdvanceTimer()
  await nextTick()

  const activeSlot = sharedFeedVideoPool.getActiveSlot()
  const standbySlot = sharedFeedVideoPool.getStandbySlot()

  // 1. 当前作品
  isSwitchingSlide = true
  try {
    if (currentDetail.value && activeFile.value && activeFile.value.exists && isVideoMime(activeFile.value.mime)) {
      const loop = currentDetail.value.files.length <= 1
      sharedFeedVideoPool.attachSlot(activeSlot, currentVideoHostRef.value)
      const changed = sharedFeedVideoPool.bindSource(activeSlot, currentDetail.value.id, activeFile.value.url, {
        loop,
        preload: 'auto',
      })
      attachActiveVideoListeners(activeSlot.el)
      if (changed) {
        videoCurrentTime.value = 0
        videoDuration.value = 0
        videoFrameReady.value = false
        videoDecodeError.value = false
      } else {
        videoFrameReady.value = activeSlot.el.readyState >= 2 && activeSlot.el.videoWidth > 0
        videoDuration.value = Number.isFinite(activeSlot.el.duration) ? activeSlot.el.duration : 0
        videoCurrentTime.value = activeSlot.el.currentTime || 0
      }
      if (!isPaused.value && !document.hidden) {
        void startActiveVideoPlayback(activeSlot.el)
      }
    } else {
      // 当前是图集/图片/错误：暂停并释放当前视频槽
      detachActiveVideoListeners()
      sharedFeedVideoPool.clearSlot(activeSlot)
      videoCurrentTime.value = 0
      videoDuration.value = 0
      videoFrameReady.value = false
      videoDecodeError.value = false
      scheduleAutoAdvanceIfNeeded()
    }

    // 2. 下一个作品预加载到备用槽（仅当首项 files[0] 就是视频时预加载）
    const nextVideoFile = getPreloadableFirstVideoFile(nextDetail.value)
    if (nextDetail.value && nextVideoFile && nextVideoHostRef.value) {
      sharedFeedVideoPool.attachSlot(standbySlot, nextVideoHostRef.value)
      sharedFeedVideoPool.bindSource(standbySlot, nextDetail.value.id, nextVideoFile.url, {
        loop: nextDetail.value.files.length <= 1,
        preload: 'metadata',
      })
      try {
        standbySlot.el.pause()
      } catch {
        // 忽略
      }
    } else {
      sharedFeedVideoPool.clearSlot(standbySlot)
    }
  } finally {
    isSwitchingSlide = false
  }
}

async function fetchWorkDetailSafe(
  id: number,
  signal?: AbortSignal,
): Promise<{ ok: true; work: WorkDetail } | { ok: false; skip: boolean; message: string }> {
  const cached = detailCache.get(id)
  if (cached) {
    return { ok: true, work: cached }
  }
  try {
    const work = await api.getWork(id, signal)
    if (shouldSkipWorkOnDetailResult({ workStatus: work.status })) {
      return { ok: false, skip: true, message: '作品已不可播放' }
    }
    cacheDetail(work)
    return { ok: true, work }
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err
    }
    const httpStatus = err instanceof ApiRequestError ? err.status : undefined
    if (shouldSkipWorkOnDetailResult({ httpStatus })) {
      return { ok: false, skip: true, message: '作品已删除或不存在' }
    }
    return {
      ok: false,
      skip: false,
      message: getErrorMessage(err, '网络异常，无法加载作品详情'),
    }
  }
}

async function prefetchNeighbors(seq: number) {
  const prevId = getPrevWorkId(queueState.value)
  prevDetail.value = prevId !== null ? detailCache.get(prevId) ?? null : null

  const nextId = getNextWorkId(queueState.value)
  if (nextId === null) {
    nextDetail.value = null
    return
  }
  try {
    const res = await fetchWorkDetailSafe(nextId)
    if (seq !== detailRequestSeq) return
    if (res.ok) {
      nextDetail.value = res.work
      // 预加载完毕后同步绑定到备用 video 槽（仅首项为视频时预加载）
      const nextVideoFile = getPreloadableFirstVideoFile(res.work)
      const standbySlot = sharedFeedVideoPool.getStandbySlot()
      if (nextVideoFile && nextVideoHostRef.value) {
        sharedFeedVideoPool.attachSlot(standbySlot, nextVideoHostRef.value)
        sharedFeedVideoPool.bindSource(standbySlot, res.work.id, nextVideoFile.url, {
          loop: res.work.files.length <= 1,
          preload: 'metadata',
        })
      } else {
        sharedFeedVideoPool.clearSlot(standbySlot)
      }
    } else if (res.skip) {
      queueState.value = removeIdFromQueue(queueState.value, nextId)
      nextDetail.value = null
      void prefetchNeighbors(seq)
    }
  } catch {
    // 预取失败不影响当前播放
  }
}

async function loadCurrentSlide() {
  if (detailController) {
    detailController.abort()
    detailController = null
  }
  const seq = ++detailRequestSeq
  clearAutoAdvanceTimer()

  // 切换一开始就解除旧监听并清理旧槽位，避免未缓存详情加载期间旧声音继续播或触发 pause 改写 isPaused
  isSwitchingSlide = true
  detachActiveVideoListeners()

  const curId = getCurrentWorkId(queueState.value)
  const prevId = getPrevWorkId(queueState.value)
  const nextId = getNextWorkId(queueState.value)

  // 立即更新 prevDetail / nextDetail，清空过期备用源，防止备用槽把当前视频再加载一遍
  prevDetail.value = prevId !== null ? detailCache.get(prevId) ?? null : null
  nextDetail.value = nextId !== null ? detailCache.get(nextId) ?? null : null

  const activeSlot = sharedFeedVideoPool.getActiveSlot()
  const standbySlot = sharedFeedVideoPool.getStandbySlot()
  const cachedCurrent = curId !== null ? detailCache.get(curId) ?? null : null
  const keepReusedActive = Boolean(
    cachedCurrent && canReuseStandbySlot(activeSlot, cachedCurrent),
  )
  if (!keepReusedActive) {
    sharedFeedVideoPool.clearSlot(activeSlot)
  }
  if (!nextDetail.value || !canReuseStandbySlot(standbySlot, nextDetail.value)) {
    sharedFeedVideoPool.clearSlot(standbySlot)
  }

  titleExpanded.value = false
  activeFileIndex.value = 0
  imageLoadError.value = false
  videoDecodeError.value = false
  currentDetailError.value = null
  isPaused.value = false
  isSwitchingSlide = false

  if (curId === null) {
    currentDetail.value = null
    nextDetail.value = null
    prevDetail.value = null
    sharedFeedVideoPool.pauseAll()
    return
  }

  if (cachedCurrent) {
    currentDetail.value = cachedCurrent
    currentDetailLoading.value = false
    await syncVideoPoolAndPlayback()
    void prefetchNeighbors(seq)
    return
  }

  currentDetail.value = null
  currentDetailLoading.value = true
  const controller = new AbortController()
  detailController = controller

  try {
    const res = await fetchWorkDetailSafe(curId, controller.signal)
    if (seq !== detailRequestSeq) return
    if (res.ok) {
      currentDetail.value = res.work
      currentDetailLoading.value = false
      await syncVideoPoolAndPlayback()
      void prefetchNeighbors(seq)
    } else if (res.skip) {
      // 404 / 已删除 / 非 completed：移出队列并自动加载下一个有效作品
      queueState.value = removeIdFromQueue(queueState.value, curId)
      currentDetailLoading.value = false
      if (queueState.value.queue.length > 0) {
        void loadCurrentSlide()
      } else {
        currentDetail.value = null
      }
    } else {
      // 网络错误：显示说明和重试按钮，不跳过
      currentDetailError.value = res.message
      currentDetailLoading.value = false
      sharedFeedVideoPool.pauseAll()
    }
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') return
    if (seq !== detailRequestSeq) return
    currentDetailError.value = getErrorMessage(err, '加载作品失败')
    currentDetailLoading.value = false
  }
}

async function loadFeedIds() {
  if (feedListController) {
    feedListController.abort()
    feedListController = null
  }
  const controller = new AbortController()
  feedListController = controller
  listLoading.value = true
  listError.value = null
  currentDetail.value = null
  nextDetail.value = null
  prevDetail.value = null
  sharedFeedVideoPool.pauseAll()

  try {
    const res = await api.getWorksFeed(authorFilter.value?.id, controller.signal)
    queueState.value = createFeedQueue(res.ids, sortMode.value)
    listLoading.value = false
    await loadCurrentSlide()
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') return
    listError.value = getErrorMessage(err, '加载作品列表失败，请稍后重试。')
    listLoading.value = false
  } finally {
    if (feedListController === controller) {
      feedListController = null
    }
  }
}

function retryCurrentDetail() {
  void loadCurrentSlide()
}

function switchActiveFileIndex(idx: number) {
  if (!currentDetail.value) return
  if (idx < 0 || idx >= currentDetail.value.files.length) return
  activeFileIndex.value = idx
  imageLoadError.value = false
  videoDecodeError.value = false
  void syncVideoPoolAndPlayback()
}

function jumpToFileIndex(idx: number) {
  switchActiveFileIndex(idx)
}

function tryReuseStandbySlotForTarget(targetId: number | null) {
  if (targetId === null) return
  const targetDetail = detailCache.get(targetId) ?? null
  const standby = sharedFeedVideoPool.getStandbySlot()
  if (canReuseStandbySlot(standby, targetDetail)) {
    isSwitchingSlide = true
    detachActiveVideoListeners()
    const oldActive = sharedFeedVideoPool.getActiveSlot()
    // 只暂停，保留最后一帧供滑出动画显示；源由随后的 loadCurrentSlide 清理
    oldActive.el.pause()
    const newActive = sharedFeedVideoPool.swapActiveSlot()
    // 若在用户手势里触发，同步起播以保持 iOS 有声权限
    const vol = userMuted.value
      ? userVolume.value
      : resolveUnmutedVolume(userVolume.value, lastAudibleVolume.value)
    newActive.el.muted = effectiveMuted.value
    newActive.el.volume = vol
    try {
      const p = newActive.el.play()
      if (p && typeof p.catch === 'function') {
        void p.catch(() => {})
      }
    } catch {
      // 忽略
    }
    isSwitchingSlide = false
  }
}

function goNext() {
  const { state, wrappedRound, reachedEnd } = advanceFeedQueue(queueState.value)
  if (reachedEnd) {
    notifyInfo('已经是最后一个作品了')
    return
  }
  const targetId = getCurrentWorkId(state)
  tryReuseStandbySlotForTarget(targetId)
  queueState.value = state
  if (wrappedRound) {
    notifyInfo('已看完一轮，重新随机播放')
  }
  void loadCurrentSlide()
}

function goPrev() {
  const { state, moved } = retreatFeedQueue(queueState.value)
  if (!moved) {
    notifyInfo('已经是第一个作品了')
    return
  }
  queueState.value = state
  void loadCurrentSlide()
}

function switchSortMode(mode: FeedSortMode) {
  if (sortMode.value === mode) return
  sortMode.value = mode
  try {
    window.localStorage.setItem(SORT_STORAGE_KEY, mode)
  } catch {
    // 忽略
  }
  queueState.value = createFeedQueue(queueState.value.rawIds, mode)
  void loadCurrentSlide()
}

function toggleAuthorFilter() {
  if (!currentDetail.value || currentDetail.value.subscription_id === null) return
  if (authorFilter.value?.id === currentDetail.value.subscription_id) {
    clearAuthorFilter()
    return
  }
  authorFilter.value = {
    id: currentDetail.value.subscription_id,
    name: currentDetail.value.author_name || `博主 #${currentDetail.value.subscription_id}`,
  }
  void loadFeedIds()
}

function clearAuthorFilter() {
  if (!authorFilter.value) return
  authorFilter.value = null
  void loadFeedIds()
}

function togglePlayPause() {
  if (isActiveVideo.value && !videoDecodeError.value) {
    const video = sharedFeedVideoPool.getActiveSlot().el
    if (video.paused) {
      isPaused.value = false
      void startActiveVideoPlayback(video)
    } else {
      video.pause()
      isPaused.value = true
    }
    return
  }
  // 图集 / 实况图片暂停/恢复轮播
  isPaused.value = !isPaused.value
  if (isPaused.value) {
    clearAutoAdvanceTimer()
  } else {
    scheduleAutoAdvanceIfNeeded()
  }
}

function handleUnmuteBannerClick() {
  autoplayBlockedMuted.value = false
  userMuted.value = false
  const restored = resolveUnmutedVolume(userVolume.value, lastAudibleVolume.value)
  userVolume.value = restored
  lastAudibleVolume.value = restored
  try {
    window.localStorage.setItem(MUTED_STORAGE_KEY, 'false')
    window.localStorage.setItem(VOLUME_STORAGE_KEY, String(restored))
  } catch {
    // 忽略
  }
  sharedFeedVideoPool.unlockInUserGesture({
    preferMuted: false,
    volume: restored,
    isPaused: isPaused.value,
  })
}

function toggleMute() {
  if (autoplayBlockedMuted.value) {
    handleUnmuteBannerClick()
    return
  }
  const nextMuted = !userMuted.value
  userMuted.value = nextMuted
  if (!nextMuted) {
    const restored = resolveUnmutedVolume(userVolume.value, lastAudibleVolume.value)
    userVolume.value = restored
    lastAudibleVolume.value = restored
    try {
      window.localStorage.setItem(VOLUME_STORAGE_KEY, String(restored))
    } catch {
      // 忽略
    }
  }
  try {
    window.localStorage.setItem(MUTED_STORAGE_KEY, String(nextMuted))
  } catch {
    // 忽略
  }
  sharedFeedVideoPool.unlockInUserGesture({
    preferMuted: nextMuted,
    volume: userVolume.value,
    isPaused: isPaused.value,
  })
}

function onVolumeInput(e: Event) {
  const input = e.target as HTMLInputElement
  const val = Math.max(0, Math.min(1, Number(input.value)))
  userVolume.value = val
  if (val > 0) {
    lastAudibleVolume.value = val
  }
  const muted = val === 0
  userMuted.value = muted
  autoplayBlockedMuted.value = false
  try {
    window.localStorage.setItem(VOLUME_STORAGE_KEY, String(val))
    window.localStorage.setItem(MUTED_STORAGE_KEY, String(muted))
  } catch {
    // 忽略
  }
  const active = sharedFeedVideoPool.getActiveSlot().el
  active.volume = val
  active.muted = muted
}

function blurVolumeSlider(e: Event) {
  const target = e.target as HTMLElement | null
  target?.blur()
}

// ===== 删除作品（二次确认，成功后自动播放下一个） =====
function openDeleteConfirm() {
  if (!currentDetail.value || swipeCommitTimer) return
  deleteError.value = null
  deleteTarget.value = currentDetail.value
}

function closeDeleteConfirm() {
  if (deleting.value) return
  deleteTarget.value = null
  deleteError.value = null
}

async function confirmDelete() {
  const target = deleteTarget.value
  if (!target || deleting.value) return
  deleting.value = true
  deleteError.value = null
  try {
    const res = await api.deleteWorks([target.id])
    if (!res.succeeded.includes(target.id)) {
      deleteError.value = res.failed[0]?.message || '删除失败，请稍后重试。'
      return
    }
    detailCache.delete(target.id)
    queueState.value = removeIdFromQueue(queueState.value, target.id)
    deleteTarget.value = null
    notifySuccess('已删除作品')
    if (unmounted) return
    void loadCurrentSlide()
  } catch (err) {
    deleteError.value = getErrorMessage(err, '删除失败，请稍后重试。')
  } finally {
    deleting.value = false
  }
}

function toggleRotation() {
  isRotated.value = !isRotated.value
}

function toggleDesktopFullscreen() {
  if (getFullscreenElement()) {
    exitElementFullscreen()
  } else {
    requestElementFullscreen(stageRef.value)
  }
}

function dismissPwaTip() {
  pwaTipDismissed.value = true
  try {
    window.localStorage.setItem(PWA_TIP_DISMISSED_KEY, '1')
  } catch {
    // 忽略
  }
}

function handleBack() {
  if (appState.hasInAppHistory) {
    router.back()
  } else {
    void router.push('/works')
  }
}

// ===== 进度条拖动（兼容旋转 90° 后的坐标） =====
function seekByClientPoint(clientX: number, clientY: number) {
  const bar = progressBarRef.value
  if (!bar || !videoDuration.value) return
  const rect = bar.getBoundingClientRect()
  const ratio = computeProgressRatio(clientX, clientY, rect, isRotated.value)
  const nextTime = ratio * videoDuration.value
  videoCurrentTime.value = nextTime
  const video = sharedFeedVideoPool.getActiveSlot().el
  if (Number.isFinite(nextTime)) {
    video.currentTime = nextTime
  }
}

function onProgressPointerDown(e: PointerEvent) {
  if (e.pointerType === 'touch') return
  isSeekingProgress = true
  seekByClientPoint(e.clientX, e.clientY)
  const onMove = (ev: PointerEvent) => seekByClientPoint(ev.clientX, ev.clientY)
  const onUp = () => {
    isSeekingProgress = false
    window.removeEventListener('pointermove', onMove)
    window.removeEventListener('pointerup', onUp)
    window.removeEventListener('pointercancel', onUp)
  }
  window.addEventListener('pointermove', onMove)
  window.addEventListener('pointerup', onUp)
  window.addEventListener('pointercancel', onUp)
}

function onProgressTouchStart(e: TouchEvent) {
  const t = e.touches[0]
  if (!t) return
  isSeekingProgress = true
  seekByClientPoint(t.clientX, t.clientY)
}

function onProgressTouchMove(e: TouchEvent) {
  const t = e.touches[0]
  if (!t) return
  seekByClientPoint(t.clientX, t.clientY)
}

function onProgressTouchEnd() {
  isSeekingProgress = false
}

// ===== 手机端滑动手势（跟手移动、吸附/回弹、图集左右滑、24px 边缘保护、旋转映射） =====
let touchTracking = false
let touchStartX = 0
let touchStartY = 0
let touchStartTime = 0
let touchAxis: GestureAxis = 'none'
let lastLogicalVx = 0
let lastLogicalVy = 0
let suppressNextClick = false

function resetTrackWithSpring() {
  touchTracking = false
  trackAnimating.value = true
  trackOffsetPx.value = 0
  setTimeout(() => {
    if (!swipeCommitTimer) {
      trackAnimating.value = false
    }
  }, 220)
}

function onStageTouchStart(e: TouchEvent) {
  // 每次新的触摸开始都清除上一次拖拽遗留的 suppressNextClick，避免首次单击暂停失效
  suppressNextClick = false
  const t = e.touches[0]
  const vw = typeof window !== 'undefined' ? window.innerWidth : 390
  const action = resolveTouchStartAction({
    detailOpen: overlayOpen.value,
    isCommitting: swipeCommitTimer !== null,
    touchCount: e.touches.length,
    clientX: t ? t.clientX : 0,
    viewportWidth: vw,
    hasActiveOffset: touchTracking || trackOffsetPx.value !== 0,
  })
  if (action === 'cancel_and_reset') {
    resetTrackWithSpring()
    return
  }
  if (action !== 'start' || !t) {
    touchTracking = false
    return
  }
  touchTracking = true
  touchStartX = t.clientX
  touchStartY = t.clientY
  touchStartTime = performance.now()
  touchAxis = 'none'
  lastLogicalVx = 0
  lastLogicalVy = 0
  trackAnimating.value = false
}

function onStageTouchMove(e: TouchEvent) {
  if (!touchTracking) return
  if (e.touches.length !== 1) {
    resetTrackWithSpring()
    return
  }
  const t = e.touches[0]!
  const rawDx = t.clientX - touchStartX
  const rawDy = t.clientY - touchStartY
  const { vx, vy } = mapGestureDelta(rawDx, rawDy, isRotated.value)

  if (touchAxis === 'none') {
    touchAxis = resolveGestureAxis(vx, vy)
  }
  if (touchAxis === 'none') return

  // 阻止浏览器下拉刷新与橡皮筋滚动
  e.preventDefault()
  lastLogicalVx = vx
  lastLogicalVy = vy

  if (touchAxis === 'vertical') {
    // 边界阻尼
    let offset = vy
    if ((offset > 0 && !canPrev.value) || (offset < 0 && !canNext.value)) {
      offset = vy * 0.25
    }
    trackOffsetPx.value = offset
  }
}

function onStageTouchEnd() {
  if (!touchTracking) return
  touchTracking = false

  const elapsed = Math.max(1, performance.now() - touchStartTime)

  if (touchAxis === 'horizontal' && currentDetail.value && currentDetail.value.files.length > 1) {
    suppressNextClick = true
    if (Math.abs(lastLogicalVx) >= 40) {
      const nextIdx =
        lastLogicalVx < 0
          ? nextFileIndex(activeFileIndex.value, currentDetail.value.files.length)
          : prevFileIndex(activeFileIndex.value, currentDetail.value.files.length)
      switchActiveFileIndex(nextIdx)
    }
    return
  }

  if (touchAxis === 'vertical') {
    suppressNextClick = true
    const stageH = getLogicalStageHeight()
    const velocity = lastLogicalVy / elapsed
    const decision = shouldCommitSwipe(lastLogicalVy, velocity, stageH)

    if (decision === 1 && canNext.value) {
      trackAnimating.value = true
      trackOffsetPx.value = -stageH
      // 在 touchend 同步手势里仅当下一个首项就是视频且已预加载时才提前起播
      const nextState = advanceFeedQueue(queueState.value)
      tryReuseStandbySlotForTarget(getCurrentWorkId(nextState.state))
      swipeCommitTimer = setTimeout(() => {
        swipeCommitTimer = null
        trackAnimating.value = false
        trackOffsetPx.value = 0
        goNext()
      }, 210)
      return
    }

    if (decision === -1 && canPrev.value) {
      trackAnimating.value = true
      trackOffsetPx.value = stageH
      swipeCommitTimer = setTimeout(() => {
        swipeCommitTimer = null
        trackAnimating.value = false
        trackOffsetPx.value = 0
        goPrev()
      }, 210)
      return
    }

    resetTrackWithSpring()
  }
}

function onStageTouchCancel() {
  if (swipeCommitTimer) return
  resetTrackWithSpring()
}

function onStageClick() {
  if (suppressNextClick) {
    suppressNextClick = false
    return
  }
  if (overlayOpen.value) return
  togglePlayPause()
}

// ===== 电脑端滚轮与快捷键 =====
function onWheel(e: WheelEvent) {
  if (isFeedMobile.value || overlayOpen.value) return
  const dir = wheelGate.consume(e.deltaY, performance.now())
  if (dir === 1) {
    goNext()
  } else if (dir === -1) {
    goPrev()
  }
}

function onGlobalKeydown(e: KeyboardEvent) {
  if (document.querySelector('.el-message-box') || document.querySelector('.el-dialog')) return
  const target = e.target as HTMLElement | null
  if (target) {
    const tag = target.tagName
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target.isContentEditable) {
      return
    }
  }

  if (e.key === 'Escape') {
    if (deleteTarget.value) {
      e.preventDefault()
      closeDeleteConfirm()
    } else if (detailOpen.value) {
      e.preventDefault()
      detailOpen.value = false
    }
    return
  }

  if (overlayOpen.value) return

  if (e.key === 'ArrowDown') {
    e.preventDefault()
    goNext()
  } else if (e.key === 'ArrowUp') {
    e.preventDefault()
    goPrev()
  } else if (e.code === 'Space' || e.key === ' ') {
    e.preventDefault()
    togglePlayPause()
  }
}

function onVisibilityChange() {
  if (document.hidden) {
    clearAutoAdvanceTimer()
    sharedFeedVideoPool.pauseAll()
    isPaused.value = true
  }
}

function onFullscreenChange() {
  isFullscreen.value = Boolean(getFullscreenElement())
}

function updateOuterSize() {
  const el = outerRef.value
  const w = el?.clientWidth || (typeof window !== 'undefined' ? window.innerWidth : 0)
  const h = el?.clientHeight || (typeof window !== 'undefined' ? window.innerHeight : 0)
  outerSize.value = { width: w, height: h }
  // 旋转中如果窗口本身变成横向（例如用户关闭了竖屏锁定并横拿手机），自动取消页内旋转，避免叠加
  if (isRotated.value && w > h) {
    isRotated.value = false
  }
}

watch(isFeedMobile, (mobile) => {
  if (!mobile && isRotated.value) {
    isRotated.value = false
  }
})

onMounted(() => {
  unlockScroll = lockPageScroll()
  sharedFeedVideoPool.ensureCreated()
  updateOuterSize()
  if (typeof ResizeObserver !== 'undefined' && outerRef.value) {
    resizeObserver = new ResizeObserver(() => updateOuterSize())
    resizeObserver.observe(outerRef.value)
  }
  window.addEventListener('resize', updateOuterSize)
  window.addEventListener('keydown', onGlobalKeydown)
  document.addEventListener('visibilitychange', onVisibilityChange)
  document.addEventListener('fullscreenchange', onFullscreenChange)
  document.addEventListener('webkitfullscreenchange', onFullscreenChange)
  void loadFeedIds()
})

onBeforeUnmount(() => {
  unmounted = true
  clearAutoAdvanceTimer()
  if (swipeCommitTimer) {
    clearTimeout(swipeCommitTimer)
    swipeCommitTimer = null
  }
  wheelGate.reset()
  detachActiveVideoListeners()
  feedListController?.abort()
  detailController?.abort()
  sharedFeedVideoPool.releaseAll()
  resizeObserver?.disconnect()
  window.removeEventListener('resize', updateOuterSize)
  window.removeEventListener('keydown', onGlobalKeydown)
  document.removeEventListener('visibilitychange', onVisibilityChange)
  document.removeEventListener('fullscreenchange', onFullscreenChange)
  document.removeEventListener('webkitfullscreenchange', onFullscreenChange)
  exitElementFullscreen()
  unlockScroll?.()
  unlockScroll = null
})
</script>

<style scoped>
.feed-root {
  position: relative;
  width: 100%;
  height: 100%;
  background: #0c0c0e;
  color: #f1f1ef;
  overflow: hidden;
  user-select: none;
  -webkit-user-select: none;
}

.feed-root.is-mobile {
  height: 100dvh;
}

.feed-stage {
  position: relative;
  width: 100%;
  height: 100%;
  background: #0c0c0e;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

/* 顶部栏 */
.feed-topbar {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  z-index: 20;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: calc(12px + env(safe-area-inset-top, 0px))
    calc(14px + env(safe-area-inset-right, 0px))
    12px
    calc(14px + env(safe-area-inset-left, 0px));
  background: linear-gradient(to bottom, rgba(12, 12, 14, 0.72), transparent);
  pointer-events: none;
}

.feed-root.is-rotated .feed-topbar {
  padding: 12px calc(14px + env(safe-area-inset-bottom, 0px)) 12px
    calc(14px + env(safe-area-inset-top, 0px));
}

.feed-topbar-left,
.feed-topbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  pointer-events: auto;
}

.feed-glass-btn,
.feed-glass-pill {
  height: 36px;
  border-radius: 9999px;
  border: 1px solid rgba(255, 255, 255, 0.14);
  background: rgba(24, 24, 27, 0.72);
  color: #f1f1ef;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  cursor: pointer;
  font-size: 13px;
  font-weight: 500;
}

.feed-glass-btn {
  width: 36px;
  padding: 0;
}

.feed-glass-pill {
  padding: 0 12px;
}

.feed-sort-group {
  display: inline-flex;
  padding: 3px;
  border-radius: 9999px;
  background: rgba(24, 24, 27, 0.72);
  border: 1px solid rgba(255, 255, 255, 0.14);
}

.feed-sort-btn {
  border: 0;
  background: transparent;
  color: #c2c2c7;
  font-size: 12px;
  font-weight: 500;
  padding: 5px 12px;
  border-radius: 9999px;
  cursor: pointer;
  transition: background-color 160ms ease, color 160ms ease;
}

.feed-sort-btn.active {
  background: #f1f1ef;
  color: #141416;
  font-weight: 600;
}

.feed-author-chip {
  max-width: 170px;
  height: 32px;
  padding: 0 10px;
  border-radius: 9999px;
  border: 1px solid rgba(255, 255, 255, 0.2);
  background: rgba(24, 24, 27, 0.84);
  color: #f1f1ef;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  cursor: pointer;
}

.feed-counter {
  font-size: 12px;
  color: rgba(241, 241, 239, 0.85);
  background: rgba(24, 24, 27, 0.65);
  border: 1px solid rgba(255, 255, 255, 0.1);
  padding: 4px 10px;
  border-radius: 9999px;
}

/* 添加到主屏幕提示条 */
.feed-pwa-tip {
  position: absolute;
  top: calc(58px + env(safe-area-inset-top, 0px));
  left: calc(12px + env(safe-area-inset-left, 0px));
  right: calc(12px + env(safe-area-inset-right, 0px));
  z-index: 22;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 12px;
  border-radius: 14px;
  background: rgba(28, 28, 32, 0.9);
  border: 1px solid rgba(255, 255, 255, 0.14);
  color: #e4e4e7;
  font-size: 12px;
  line-height: 1.45;
}

.feed-pwa-close {
  flex-shrink: 0;
  width: 28px;
  height: 28px;
  border: 0;
  border-radius: 9999px;
  background: rgba(255, 255, 255, 0.1);
  color: #f1f1ef;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}

/* 舞台与三槽位 */
.feed-deck {
  position: relative;
  flex: 1 1 0;
  min-height: 0;
  width: 100%;
  overflow: hidden;
  touch-action: none;
  overscroll-behavior: none;
}

.feed-track {
  position: relative;
  width: 100%;
  height: 100%;
  will-change: transform;
}

.feed-track.is-animating {
  transition: transform 210ms cubic-bezier(0.22, 1, 0.36, 1);
}

.feed-slide {
  position: absolute;
  left: 0;
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #0c0c0e;
  overflow: hidden;
}

.feed-slide-prev {
  top: -100%;
}

.feed-slide-current {
  top: 0;
}

.feed-slide-next {
  top: 100%;
}

.feed-media-box {
  position: relative;
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
}

.feed-video-host {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
}

.feed-video-host :deep(.feed-video-el) {
  width: 100%;
  height: 100%;
  object-fit: contain;
  background: #000000;
  display: block;
}

.feed-image-el,
.feed-cover-preview,
.feed-poster-overlay {
  width: 100%;
  height: 100%;
  object-fit: contain;
  display: block;
  pointer-events: none;
}

.feed-poster-overlay {
  position: absolute;
  inset: 0;
  background: #0c0c0e;
}

/* 多文件分段指示 */
.feed-segments {
  position: absolute;
  top: calc(56px + env(safe-area-inset-top, 0px));
  left: 14px;
  right: 14px;
  z-index: 18;
  display: flex;
  gap: 5px;
}

.feed-root:not(.is-mobile) .feed-segments {
  top: 62px;
  left: 50%;
  right: auto;
  transform: translateX(-50%);
  width: min(460px, 60%);
}

.feed-segment-btn {
  flex: 1;
  height: 14px;
  padding: 5px 0;
  border: 0;
  background: transparent;
  cursor: pointer;
}

.feed-segment-fill {
  display: block;
  width: 100%;
  height: 3px;
  border-radius: 9999px;
  background: rgba(255, 255, 255, 0.28);
  transition: background-color 180ms ease;
}

.feed-segment-fill.done,
.feed-segment-fill.active {
  background: #ffffff;
}

/* 暂停图标与开声音按钮 */
.feed-pause-badge {
  position: absolute;
  z-index: 14;
  width: 68px;
  height: 68px;
  border-radius: 9999px;
  background: rgba(12, 12, 14, 0.52);
  color: rgba(255, 255, 255, 0.92);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 34px;
  pointer-events: none;
}

.feed-unmute-banner {
  position: absolute;
  top: calc(64px + env(safe-area-inset-top, 0px));
  left: 50%;
  transform: translateX(-50%);
  z-index: 21;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  border-radius: 9999px;
  border: 1px solid rgba(255, 255, 255, 0.24);
  background: rgba(24, 24, 27, 0.88);
  color: #ffffff;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.4);
}

/* 错误与空态 */
.feed-center-state,
.feed-error-overlay {
  position: absolute;
  inset: 0;
  z-index: 16;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  padding: 24px;
  background: rgba(12, 12, 14, 0.84);
}

.feed-state-title {
  margin: 0 0 8px;
  font-size: 16px;
  font-weight: 600;
  color: #f1f1ef;
}

.feed-state-desc {
  margin: 0 0 18px;
  max-width: 320px;
  font-size: 13px;
  color: #a1a1aa;
  line-height: 1.55;
}

.feed-state-actions {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  flex-wrap: wrap;
}

.feed-pill-action {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 36px;
  padding: 0 18px;
  border-radius: 9999px;
  border: 1px solid rgba(255, 255, 255, 0.18);
  background: rgba(39, 39, 42, 0.9);
  color: #f1f1ef;
  font-size: 13px;
  font-weight: 500;
  text-decoration: none;
  cursor: pointer;
}

.feed-pill-action.primary {
  background: #f1f1ef;
  border-color: #f1f1ef;
  color: #141416;
  font-weight: 600;
}

/* 底部信息与右侧操作栏 */
.feed-overlay-bottom {
  position: absolute;
  left: 0;
  right: 0;
  bottom: calc(34px + env(safe-area-inset-bottom, 0px));
  z-index: 18;
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 12px;
  padding: 28px calc(14px + env(safe-area-inset-right, 0px)) 10px
    calc(16px + env(safe-area-inset-left, 0px));
  background: linear-gradient(to top, rgba(12, 12, 14, 0.78), rgba(12, 12, 14, 0.28) 65%, transparent);
  pointer-events: none;
}

.feed-root:not(.is-mobile) .feed-overlay-bottom {
  bottom: 0;
  padding: 24px 22px 14px;
}

.feed-root.is-rotated .feed-overlay-bottom {
  bottom: 30px;
  padding: 20px calc(16px + env(safe-area-inset-bottom, 0px)) 8px
    calc(16px + env(safe-area-inset-top, 0px));
}

.feed-info-col {
  flex: 1;
  min-width: 0;
  max-width: 560px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  pointer-events: auto;
}

.feed-author-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.feed-author-name {
  font-size: 15px;
  font-weight: 600;
  color: #ffffff;
  text-shadow: 0 1px 4px rgba(0, 0, 0, 0.65);
}

.feed-type-badge {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 9999px;
  background: rgba(255, 255, 255, 0.16);
  color: #f1f1ef;
}

.feed-title-btn {
  padding: 0;
  border: 0;
  background: transparent;
  color: rgba(255, 255, 255, 0.92);
  font-size: 14px;
  line-height: 1.48;
  text-align: left;
  cursor: pointer;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  text-shadow: 0 1px 4px rgba(0, 0, 0, 0.65);
}

.feed-title-btn.expanded {
  display: block;
  -webkit-line-clamp: unset;
  max-height: 36vh;
  overflow-y: auto;
}

.feed-pub-time {
  font-size: 12px;
  color: rgba(228, 228, 231, 0.78);
}

.feed-actions-rail {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  flex-shrink: 0;
  pointer-events: auto;
}

.feed-rail-btn {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 3px;
  border: 0;
  background: transparent;
  color: #f1f1ef;
  cursor: pointer;
  text-decoration: none;
  padding: 0;
}

.feed-rail-btn:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}

.feed-rail-icon {
  width: 42px;
  height: 42px;
  border-radius: 9999px;
  background: rgba(24, 24, 27, 0.72);
  border: 1px solid rgba(255, 255, 255, 0.14);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 19px;
  transition: background-color 160ms ease, transform 160ms ease;
}

.feed-rail-btn:hover:not(:disabled) .feed-rail-icon {
  background: rgba(56, 56, 62, 0.9);
}

.feed-rail-btn.active .feed-rail-icon {
  background: #f1f1ef;
  color: #141416;
}

.feed-rail-label {
  font-size: 11px;
  color: rgba(241, 241, 239, 0.9);
  text-shadow: 0 1px 3px rgba(0, 0, 0, 0.7);
}

/* 底部进度条与桌面控制条 */
.feed-controls-bar {
  position: absolute;
  left: 0;
  right: 0;
  bottom: calc(6px + env(safe-area-inset-bottom, 0px));
  z-index: 20;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 calc(14px + env(safe-area-inset-right, 0px)) 0
    calc(14px + env(safe-area-inset-left, 0px));
}

.feed-root.is-rotated .feed-controls-bar {
  bottom: 4px;
  padding: 0 calc(16px + env(safe-area-inset-bottom, 0px)) 0
    calc(16px + env(safe-area-inset-top, 0px));
}

.feed-controls-bar.is-desktop {
  position: relative;
  flex-shrink: 0;
  bottom: auto;
  height: 50px;
  padding: 0 20px;
  background: rgba(16, 16, 19, 0.94);
  border-top: 1px solid rgba(255, 255, 255, 0.08);
}

.feed-speaker-svg {
  width: 19px;
  height: 19px;
  display: block;
}

.feed-bar-icon-btn {
  width: 32px;
  height: 32px;
  border: 0;
  border-radius: 9999px;
  background: transparent;
  color: #f1f1ef;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 18px;
  cursor: pointer;
}

.feed-bar-icon-btn:hover {
  background: rgba(255, 255, 255, 0.12);
}

.feed-progress-hit {
  flex: 1;
  height: 28px;
  display: flex;
  align-items: center;
  cursor: pointer;
  touch-action: none;
}

.feed-progress-track {
  position: relative;
  width: 100%;
  height: 3px;
  border-radius: 9999px;
  background: rgba(255, 255, 255, 0.28);
}

.feed-controls-bar.is-desktop .feed-progress-track {
  height: 4px;
}

.feed-progress-fill {
  height: 100%;
  border-radius: 9999px;
  background: #ffffff;
}

.feed-progress-thumb {
  position: absolute;
  top: 50%;
  width: 11px;
  height: 11px;
  border-radius: 9999px;
  background: #ffffff;
  transform: translate(-50%, -50%);
  box-shadow: 0 0 6px rgba(0, 0, 0, 0.45);
}

.feed-time-text {
  font-size: 12px;
  color: #d4d4d8;
  white-space: nowrap;
}

.feed-volume-box {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.feed-volume-slider {
  width: 78px;
  accent-color: #f1f1ef;
  cursor: pointer;
}

/* 横屏手机（例如 844×390）与页内旋转模式紧凑排版 */
@media (max-height: 500px) and (max-width: 960px) {
  .feed-actions-rail {
    gap: 8px;
  }

  .feed-rail-icon {
    width: 36px;
    height: 36px;
    font-size: 16px;
  }

  .feed-rail-label {
    font-size: 10px;
  }
}

.feed-root.is-rotated .feed-actions-rail {
  gap: 6px;
}

.feed-root.is-rotated .feed-rail-icon {
  width: 34px;
  height: 34px;
  font-size: 15px;
}

.feed-root.is-rotated .feed-rail-label {
  font-size: 10px;
}

/* 高度不够时操作栏改为两列，避免顶到顶部按钮 */
@media (max-height: 380px) and (max-width: 960px) {
  .feed-root:not(.is-rotated) .feed-actions-rail {
    display: grid;
    grid-template-columns: repeat(2, auto);
  }
}

@media (max-width: 389px) {
  .feed-root.is-rotated .feed-actions-rail {
    display: grid;
    grid-template-columns: repeat(2, auto);
  }
}

@media (min-width: 961px) and (max-height: 760px) {
  .feed-actions-rail {
    gap: 7px;
  }

  .feed-rail-icon {
    width: 36px;
    height: 36px;
    font-size: 16px;
  }
}
</style>
