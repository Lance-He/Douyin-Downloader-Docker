<template>
  <div class="dashboard-page">
    <div class="page-header">
      <div class="page-header-main">
        <h1 class="page-title">概览</h1>
        <p v-if="data" class="page-summary">
          <RouterLink
            to="/settings?tab=cookies"
            class="summary-cookie"
            :class="cookieSummaryClass"
          >
            {{ cookieSummaryText }}
          </RouterLink>
          <span aria-hidden="true">·</span>
          <span v-if="data.schedule.paused_reason" class="danger-text">
            {{ pausedReasonText }}
          </span>
          <span v-else-if="data.schedule.enabled" class="num-tabular">
            下次 {{ formatShortDateTime(data.schedule.next_run_at) }}
          </span>
          <span v-else>定时未开启</span>
        </p>
      </div>
      <div class="page-actions">
        <el-button
          :loading="startingRun"
          :disabled="isCurrentRunActive"
          @click="handleStartRun"
        >
          {{ isCurrentRunActive ? '任务进行中' : '立即下载' }}
        </el-button>
      </div>
    </div>

    <div v-if="initialLoading" class="skeleton-wrap" role="status" aria-label="加载概览数据">
      <div class="cards-grid">
        <div v-for="n in 4" :key="n" class="panel skeleton-panel">
          <el-skeleton :rows="3" animated />
        </div>
      </div>
    </div>

    <StateView
      v-else
      :loading="false"
      :error="loadError"
      error-title="无法加载概览数据"
      @retry="manualRefresh"
    >
      <template v-if="data">
        <!-- 4 张核心状态卡 -->
        <section class="cards-grid" aria-label="概览摘要">
          <!-- 今天 -->
          <button
            type="button"
            class="panel stat-card today-card"
            @click="goToTodayWorks"
          >
            <div class="card-head">
              <span class="card-label">今天</span>
              <span class="card-link-hint">查看今天下载 →</span>
            </div>
            <div class="today-main">
              <span class="stat-num">{{ data.today.works }}</span>
              <span class="today-unit">个新增</span>
            </div>
            <div class="card-pills">
              <MetaPill>来自 {{ data.today.subscriptions }} 位博主</MetaPill>
              <MetaPill :tone="(displayRun?.works_failed || 0) > 0 ? 'danger' : 'neutral'">
                失败 {{ displayRun?.works_failed ?? 0 }}
              </MetaPill>
            </div>
            <div class="card-foot muted-text truncate-1">
              <template v-if="data.current_run">
                进行中：#{{ data.current_run.id }}（{{ data.current_run.works_completed }} / {{ data.current_run.works_found }}）
              </template>
              <template v-else-if="data.last_run">
                最近任务：#{{ data.last_run.id }} {{ runStatusLabel(data.last_run.status) }}
              </template>
              <template v-else>
                尚未执行过下载任务
              </template>
            </div>
          </button>

          <!-- 定时 -->
          <div class="panel stat-card">
            <div class="card-head">
              <span class="card-label">定时下载</span>
              <MetaPill
                :tone="
                  data.schedule.paused_reason
                    ? 'danger'
                    : data.schedule.enabled
                      ? 'success'
                      : 'neutral'
                "
              >
                {{ scheduleStatusText }}
              </MetaPill>
            </div>
            <div class="card-body">
              <div v-if="data.schedule.paused_reason" class="card-main danger-text">
                {{ pausedReasonText }}
              </div>
              <div v-else-if="data.schedule.enabled" class="card-main num-tabular">
                {{ formatNextRunLabel(data.schedule.next_run_at) }}
              </div>
              <div v-else class="card-main muted-text">未开启自动定时</div>
            </div>
            <div class="card-foot">
              <RouterLink to="/settings?tab=schedule" class="subtle-link">调整定时 →</RouterLink>
            </div>
          </div>

          <!-- 磁盘 -->
          <div class="panel stat-card" :class="{ 'card-alert': data.disk.low }">
            <div class="card-head">
              <span class="card-label">磁盘空间</span>
              <MetaPill :tone="data.disk.low ? 'danger' : 'neutral'">
                {{ data.disk.low ? '空间不足' : `${diskUsedPercent}% 已用` }}
              </MetaPill>
            </div>
            <div class="card-body">
              <div class="card-main num-tabular">
                可用 {{ formatBytes(data.disk.free) }}
              </div>
              <el-progress
                :percentage="diskUsedPercent"
                :status="data.disk.low ? 'exception' : undefined"
                :stroke-width="6"
                :show-text="false"
                class="disk-bar"
              />
              <div class="muted-text small-note num-tabular">
                共 {{ formatBytes(data.disk.total) }} · 下限 {{ formatBytes(data.disk.min_free) }}
              </div>
            </div>
            <div v-if="data.disk.low" class="card-foot">
              <RouterLink to="/settings?tab=download" class="danger-text">
                已低于保护下限，前往调整 →
              </RouterLink>
            </div>
          </div>

          <!-- 存档 -->
          <div class="panel stat-card">
            <div class="card-head">
              <span class="card-label">本地存档</span>
              <MetaPill>{{ formatBytes(data.counts.size_bytes) }}</MetaPill>
            </div>
            <div class="counts-rows num-tabular">
              <div class="count-row">
                <span class="muted-text">订阅博主</span>
                <RouterLink to="/subscriptions" class="count-val">
                  {{ data.counts.subscriptions }} 位
                </RouterLink>
              </div>
              <div class="count-row">
                <span class="muted-text">已下载作品</span>
                <RouterLink to="/works?status=completed" class="count-val">
                  {{ data.counts.works_completed }} 个
                </RouterLink>
              </div>
              <div class="count-row">
                <span class="muted-text">待下载 / 失败</span>
                <span>
                  <RouterLink to="/works?status=pending" class="count-val">
                    {{ data.counts.works_pending }}
                  </RouterLink>
                  <span class="muted-text"> / </span>
                  <RouterLink
                    to="/works?status=failed"
                    class="count-val"
                    :class="{ 'danger-text': data.counts.works_failed > 0 }"
                  >
                    {{ data.counts.works_failed }}
                  </RouterLink>
                </span>
              </div>
            </div>
          </div>
        </section>

        <!-- 当前运行中的任务条（参照 LeiBox border-beam 单色流光描边，仅运行中启用） -->
        <BorderBeamCard v-if="data.current_run" :active="data.current_run.status === 'running'" class="active-run-beam">
          <div class="active-run-strip" aria-label="当前运行中的任务">
            <div class="active-run-left">
              <span class="running-dot" aria-hidden="true" />
              <strong>任务 #{{ data.current_run.id }} {{ runTriggerLabel(data.current_run.trigger) }}</strong>
              <MetaPill tone="running">运行中</MetaPill>
              <span class="muted-text num-tabular">
                博主 {{ data.current_run.subscriptions_done }}/{{ data.current_run.subscriptions_total }}
                · 已下载 {{ data.current_run.works_completed }}/{{ data.current_run.works_found }}
                · {{ formatBytes(data.current_run.bytes_downloaded) }}
              </span>
            </div>
            <RouterLink
              :to="{ name: 'runs', query: { id: String(data.current_run.id) } }"
              class="subtle-link"
            >
              查看实时日志 →
            </RouterLink>
          </div>
        </BorderBeamCard>

        <!-- 最近下载 -->
        <section class="panel" aria-label="最近下载">
          <div class="panel-header">
            <h2 class="panel-title">最近下载</h2>
            <RouterLink to="/works?sort=downloaded_at&order=desc" class="subtle-link">
              查看全部 →
            </RouterLink>
          </div>

          <div v-if="data.recent_works.length === 0" class="empty-recent">
            <p class="muted-text">暂无已下载的作品。</p>
            <RouterLink to="/subscriptions" class="el-button el-button--primary el-button--small">
              添加博主订阅
            </RouterLink>
          </div>

          <div v-else class="recent-grid">
            <button
              v-for="work in data.recent_works"
              :key="work.id"
              type="button"
              class="work-tile"
              @click="openViewer(work.id)"
            >
              <div class="tile-cover">
                <img
                  v-if="work.cover_url"
                  :src="work.cover_url"
                  :alt="work.title || work.author_name"
                  loading="lazy"
                />
                <div v-else class="cover-placeholder">{{ workTypeLabel(work.type) }}</div>
                <span class="type-badge">{{ workTypeLabel(work.type) }}</span>
                <span v-if="work.duration" class="duration-badge num-tabular">
                  {{ formatDuration(work.duration) }}
                </span>
              </div>
              <div class="tile-info">
                <div class="tile-title truncate-2">{{ work.title || '无标题作品' }}</div>
                <div class="tile-meta truncate-1">
                  {{ work.author_name }}
                </div>
                <div class="tile-time truncate-1 num-tabular">
                  {{ work.downloaded_at ? `${formatRelativeTime(work.downloaded_at)}下载` : formatDate(work.published_at) }}
                </div>
              </div>
            </button>
          </div>
        </section>
      </template>
    </StateView>

    <WorkViewer
      v-model:visible="viewerVisible"
      :work-id="viewerWorkId"
      :current-position="viewerIndex + 1"
      :total-count="recentWorks.length"
      :can-prev="viewerIndex > 0"
      :can-next="viewerIndex >= 0 && viewerIndex < recentWorks.length - 1"
      @prev="stepViewer(-1)"
      @next="stepViewer(1)"
      @changed="handleViewerChanged"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '@/api/endpoints'
import { getErrorMessage } from '@/api/client'
import type { Dashboard } from '@/api/types'
import { setActiveRunFlag, setCookieBanner } from '@/state/appState'
import { createSerialPoller } from '@/utils/polling'
import { confirmAction } from '@/utils/confirm'
import { notifyError, notifySuccess } from '@/utils/feedback'
import {
  formatBytes,
  formatDate,
  formatDuration,
  formatNextRunLabel,
  formatRelativeTime,
  formatShortDateTime,
  getTodayDateString,
  isActiveRunStatus,
  runStatusLabel,
  runTriggerLabel,
  workTypeLabel,
} from '@/utils/format'
import StateView from '@/components/StateView.vue'
import WorkViewer from '@/components/WorkViewer.vue'
import MetaPill from '@/components/leibox/MetaPill.vue'
import BorderBeamCard from '@/components/leibox/BorderBeamCard.vue'

const router = useRouter()
const data = ref<Dashboard | null>(null)
const initialLoading = ref(true)
const loadError = ref<string | null>(null)
const startingRun = ref(false)

const viewerVisible = ref(false)
const viewerWorkId = ref<number | null>(null)

const isCurrentRunActive = computed(() =>
  Boolean(data.value?.current_run && isActiveRunStatus(data.value.current_run.status)),
)

const displayRun = computed(() => data.value?.current_run || data.value?.last_run || null)
const recentWorks = computed(() => data.value?.recent_works ?? [])

const viewerIndex = computed(() => {
  if (viewerWorkId.value === null) return -1
  return recentWorks.value.findIndex((w) => w.id === viewerWorkId.value)
})

const diskUsedPercent = computed(() => {
  if (!data.value || data.value.disk.total <= 0) return 0
  const used = data.value.disk.total - data.value.disk.free
  return Math.min(100, Math.max(0, Math.round((used / data.value.disk.total) * 100)))
})

const cookieSummaryText = computed(() => {
  const c = data.value?.cookie
  if (!c) return ''
  if (c.status === 'missing') return '未设置 Cookie（前往添加）'
  if (c.status === 'invalid') return 'Cookie 已全部失效（前往处理）'
  if (c.invalid > 0) {
    return `Cookie 正常（使用「${c.active?.name || '默认'}」，另有 ${c.invalid} 个失效）`
  }
  if (c.status === 'unverified') return `Cookie 待验证（${c.active?.name || '默认'}）`
  return `Cookie 正常（${c.active?.name || '默认'}）`
})

const cookieSummaryClass = computed(() => {
  const c = data.value?.cookie
  if (!c) return ''
  if (c.status === 'invalid' || c.status === 'missing') return 'danger-text'
  if (c.invalid > 0 || c.status === 'unverified') return 'warning-text'
  return ''
})

const scheduleStatusText = computed(() => {
  if (!data.value) return ''
  if (data.value.schedule.paused_reason) return '已暂停'
  return data.value.schedule.enabled ? '已开启' : '未开启'
})

const pausedReasonText = computed(() => {
  const reason = data.value?.schedule.paused_reason
  if (reason === 'cookie_missing') return '未设置 Cookie，定时已暂停'
  if (reason === 'cookie_invalid') return 'Cookie 已失效，定时已暂停'
  return ''
})

async function fetchDashboard(signal?: AbortSignal) {
  try {
    const res = await api.getDashboard(signal)
    data.value = res
    loadError.value = null
    setCookieBanner(res.cookie)
    setActiveRunFlag(Boolean(res.current_run && isActiveRunStatus(res.current_run.status)))
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') return
    if (!data.value) {
      loadError.value = getErrorMessage(err, '无法加载概览数据，请稍后重试。')
    }
  } finally {
    initialLoading.value = false
  }
}

const poller = createSerialPoller({
  task: (signal) => fetchDashboard(signal),
  getIntervalMs: () => (isCurrentRunActive.value ? 2000 : 15000),
})

function manualRefresh() {
  if (!data.value) {
    initialLoading.value = true
    loadError.value = null
  }
  poller.triggerNow()
}

function goToTodayWorks() {
  const today = getTodayDateString()
  void router.push({
    name: 'works',
    query: {
      downloaded_from: today,
      downloaded_to: today,
      sort: 'downloaded_at',
      order: 'desc',
    },
  })
}

async function handleStartRun() {
  const count = data.value?.counts.subscriptions ?? 0
  const ok = await confirmAction({
    title: '立即下载全部订阅',
    message: `将立即检查所有已启用的订阅博主（共 ${count} 位订阅）并下载新作品。确定开始吗？`,
    confirmText: '开始下载',
  })
  if (!ok) return

  startingRun.value = true
  try {
    const run = await api.createRun()
    notifySuccess(`已启动下载任务 #${run.id}`)
    await router.push({ name: 'runs', query: { id: String(run.id) } })
  } catch (err) {
    notifyError(getErrorMessage(err, '启动下载任务失败，请稍后重试。'))
  } finally {
    startingRun.value = false
  }
}

function openViewer(workId: number) {
  viewerWorkId.value = workId
  viewerVisible.value = true
}

function stepViewer(delta: number) {
  const next = recentWorks.value[viewerIndex.value + delta]
  if (next) viewerWorkId.value = next.id
}

function handleViewerChanged(payload: { action: 'deleted' | 'retried'; workId: number }) {
  if (payload.action === 'deleted') {
    const idx = viewerIndex.value
    const next = recentWorks.value[idx + 1] || recentWorks.value[idx - 1]
    if (next && next.id !== payload.workId) {
      viewerWorkId.value = next.id
    } else {
      viewerVisible.value = false
    }
  }
  poller.triggerNow()
}

onMounted(() => {
  poller.start()
})

onUnmounted(() => {
  poller.stop()
})
</script>

<style scoped>
.summary-cookie {
  color: inherit;
}

.summary-cookie.danger-text {
  color: var(--app-danger-text);
  font-weight: 500;
}

.summary-cookie.warning-text {
  color: var(--app-warning-text);
  font-weight: 500;
}

.subtle-link {
  font-size: 13px;
  font-weight: 500;
  color: var(--app-text-secondary);
}

.subtle-link:hover {
  color: var(--app-text);
}

.cards-grid {
  display: grid;
  grid-template-columns: 1.4fr 1fr 1fr 1fr;
  gap: 16px;
  margin-bottom: 16px;
}

.stat-card {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 10px;
  margin-top: 0 !important;
  text-align: left;
  color: inherit;
}

.today-card {
  cursor: pointer;
  transition: border-color var(--app-transition), transform var(--app-transition);
}

.today-card:hover {
  border-color: var(--app-text);
  transform: translateY(-1px);
}

.card-alert {
  border-color: var(--app-danger-border);
  background: var(--app-danger-bg);
}

.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.card-label {
  font-size: 13px;
  font-weight: 600;
  color: var(--app-text-secondary);
}

.card-link-hint {
  font-size: 12px;
  color: var(--app-text-muted);
}

.today-main {
  display: flex;
  align-items: baseline;
  gap: 6px;
}

.today-unit {
  font-size: 13px;
  color: var(--app-text-muted);
}

.card-pills {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.card-body {
  flex: 1;
}

.card-main {
  font-size: 15px;
  font-weight: 600;
  color: var(--app-text);
}

.disk-bar {
  margin: 8px 0 6px;
}

.small-note {
  font-size: 12px;
}

.card-foot {
  font-size: 12px;
}

.counts-rows {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.count-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 13px;
}

.count-val {
  font-weight: 600;
  color: var(--app-text);
}

.active-run-beam {
  margin-bottom: 16px;
  box-shadow: var(--app-panel-shadow);
}

.active-run-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 12px 18px;
  font-size: 13px;
}

.active-run-left {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.running-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--app-running);
  flex-shrink: 0;
}

.empty-recent {
  padding: 20px 0;
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
}

.recent-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 14px;
}

.work-tile {
  display: flex;
  flex-direction: column;
  padding: 0;
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-panel);
  overflow: hidden;
  background: var(--app-surface);
  color: inherit;
  text-align: left;
  cursor: pointer;
  transition: border-color var(--app-transition), transform var(--app-transition);
}

.work-tile:hover {
  border-color: var(--app-text);
  transform: translateY(-2px);
}

.tile-cover {
  position: relative;
  aspect-ratio: 3 / 4;
  background: var(--app-surface-muted);
  overflow: hidden;
  border-radius: var(--app-radius-cover);
  margin: 6px 6px 0;
}

.tile-cover img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
  object-position: 50% 20%;
  display: block;
}

.cover-placeholder {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--app-text-muted);
  font-size: 12px;
}

.type-badge,
.duration-badge {
  position: absolute;
  bottom: 6px;
  padding: 2px 7px;
  border-radius: 9999px;
  background: rgba(17, 17, 18, 0.74);
  color: #f1f1ef;
  font-size: 11px;
  line-height: 1.4;
}

.type-badge {
  left: 6px;
}

.duration-badge {
  right: 6px;
}

.tile-info {
  padding: 8px 10px 10px;
}

.tile-title {
  font-size: 13px;
  font-weight: 500;
  line-height: 1.4;
  min-height: 36px;
}

.tile-meta {
  margin-top: 4px;
  font-size: 12px;
  color: var(--app-text-secondary);
}

.tile-time {
  margin-top: 2px;
  font-size: 12px;
  color: var(--app-text-muted);
}

@media (max-width: 1199px) {
  .cards-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .recent-grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}

@media (max-width: 767px) {
  .cards-grid {
    grid-template-columns: 1fr;
    gap: 10px;
  }

  .recent-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
  }
}
</style>
