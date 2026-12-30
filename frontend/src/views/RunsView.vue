<template>
  <div class="runs-page" :class="{ 'mobile-detail-mode': isMobile && mobileShowDetail }">
    <!-- 顶部页头 -->
    <div v-if="!(isMobile && mobileShowDetail)" class="page-header runs-page-header">
      <div class="page-header-main">
        <h1 class="page-title">任务与日志</h1>
        <p class="page-summary num-tabular">
          共 {{ total }} 条记录
          <template v-if="hasActiveRun">· 有任务运行中</template>
        </p>
      </div>
      <div class="page-actions">
        <el-select
          v-model="statusFilter"
          placeholder="全部状态"
          aria-label="按状态筛选任务"
          style="width: 124px"
          @change="handleStatusChange"
        >
          <el-option label="全部状态" value="" />
          <el-option label="运行中" value="running" />
          <el-option label="排队中" value="queued" />
          <el-option label="已完成" value="completed" />
          <el-option label="部分失败" value="partial" />
          <el-option label="已失败" value="failed" />
          <el-option label="已取消" value="cancelled" />
          <el-option label="已中断" value="interrupted" />
        </el-select>
        <el-button :loading="startingRun" @click="handleCreateRun">
          立即下载
        </el-button>
      </div>
    </div>

    <div class="runs-layout">
      <!-- 左侧任务列表 -->
      <section
        v-show="!isMobile || !mobileShowDetail"
        class="panel runs-list-panel"
        aria-label="任务列表"
      >
        <StateView
          :loading="listLoading"
          :error="listError"
          error-title="加载任务列表失败"
          :empty="runs.length === 0"
          :empty-title="statusFilter ? '没有符合状态的任务' : '暂无任务记录'"
          :empty-description="
            statusFilter
              ? '试试切换为“全部状态”。'
              : '点击右上角“立即下载”或开启定时任务后，这里会显示执行记录。'
          "
          @retry="manualRefresh"
        >
          <template #action>
            <el-button v-if="statusFilter" type="primary" @click="clearStatusFilter">
              查看全部状态
            </el-button>
          </template>

          <ul class="run-list">
            <li v-for="run in runs" :key="run.id">
              <BorderBeamCard :active="run.status === 'running'">
                <button
                  type="button"
                  class="run-row"
                  :class="{ active: selectedRunId === run.id }"
                  @click="selectRun(run.id, true)"
                >
                  <div class="run-row-top">
                    <span class="run-row-id num-tabular">
                      #{{ run.id }} {{ runTriggerLabel(run.trigger) }}
                    </span>
                    <MetaPill :tone="runStatusTone(run.status)">
                      {{ run.cancelling ? '正在取消' : runStatusLabel(run.status) }}
                    </MetaPill>
                  </div>
                  <div class="run-row-pills">
                    <MetaPill>新增 {{ run.works_completed }}</MetaPill>
                    <MetaPill v-if="run.works_failed > 0" tone="danger">
                      失败 {{ run.works_failed }}
                    </MetaPill>
                    <MetaPill>{{ formatBytes(run.bytes_downloaded) }}</MetaPill>
                  </div>
                  <div class="run-row-time muted-text num-tabular">
                    {{ formatDateTime(run.started_at || run.created_at) }}
                  </div>
                </button>
              </BorderBeamCard>
            </li>
          </ul>

          <div v-if="total > pageSize" class="pagination-wrap">
            <el-pagination
              v-model:current-page="page"
              :page-size="pageSize"
              :total="total"
              small
              layout="prev, pager, next"
              @current-change="manualRefresh"
            />
          </div>
        </StateView>
      </section>

      <!-- 右侧任务详情与日志 -->
      <section
        v-show="!isMobile || mobileShowDetail"
        class="panel run-detail-panel"
        aria-label="任务详情"
      >
        <div v-if="isMobile" class="mobile-back-bar">
          <button
            type="button"
            class="mobile-back-btn touch-target"
            @click="closeMobileDetail(false)"
          >
            <el-icon><ArrowLeft /></el-icon>
            <span>返回任务列表</span>
          </button>
        </div>

        <StateView
          :loading="detailLoading"
          :error="detailError"
          error-title="加载任务详情失败"
          :empty="!selectedRunId || !runDetail"
          empty-title="请选择左侧任务查看详情"
          @retry="manualRefresh"
        >
          <template v-if="runDetail">
            <div class="detail-summary-bar">
              <div class="detail-title-line">
                <strong class="detail-run-id num-tabular">
                  #{{ runDetail.id }} {{ runTriggerLabel(runDetail.trigger) }}
                </strong>
                <MetaPill :tone="runStatusTone(runDetail.status)">
                  {{ runDetail.cancelling ? '正在取消' : runStatusLabel(runDetail.status) }}
                </MetaPill>
                <span class="muted-text num-tabular">
                  {{ formatShortDateTime(runDetail.started_at || runDetail.created_at) }}
                  <template v-if="runDetail.finished_at">
                    – {{ formatTimeOnly(runDetail.finished_at).slice(0, 5) }}
                  </template>
                  · 耗时 {{ formatElapsed(runDetail.started_at, runDetail.finished_at) }}
                </span>
              </div>

              <div class="detail-metrics-inline num-tabular">
                <MetaPill>新增 {{ runDetail.works_completed }}</MetaPill>
                <MetaPill :tone="runDetail.works_failed > 0 ? 'danger' : 'neutral'">
                  失败 {{ runDetail.works_failed }}
                </MetaPill>
                <MetaPill>{{ formatBytes(runDetail.bytes_downloaded) }}</MetaPill>
                <el-button
                  v-if="isActiveRunStatus(runDetail.status)"
                  type="danger"
                  plain
                  size="small"
                  :disabled="runDetail.cancelling"
                  :loading="cancelling"
                  @click="handleCancelRun"
                >
                  {{ runDetail.cancelling ? '正在取消…' : '取消任务' }}
                </el-button>
              </div>
            </div>

            <el-alert
              v-if="runDetail.reason || runDetail.message"
              :type="runDetail.status === 'failed' ? 'error' : 'warning'"
              show-icon
              :closable="false"
              :title="runDetail.message || runReasonLabel(runDetail.reason)"
              class="detail-alert"
            />

            <div v-if="isActiveRunStatus(runDetail.status)" class="running-banner">
              <div class="running-meta num-tabular">
                <span v-if="runDetail.current_subscription">
                  当前博主：<strong>{{ runDetail.current_subscription.name }}</strong>
                </span>
                <span v-if="runDetail.subscriptions_total > 0">
                  博主 {{ runDetail.subscriptions_done }}/{{ runDetail.subscriptions_total }}
                </span>
                <span>
                  作品 {{ runDetail.works_completed }}/{{ runDetail.works_found }}
                </span>
                <span>速率 {{ formatSpeed(runDetail.speed_bps) }}</span>
              </div>
              <div v-if="runDetail.active_files.length > 0" class="active-files-compact">
                <div
                  v-for="file in runDetail.active_files"
                  :key="`${file.work_id}-${file.file_index}`"
                  class="active-file-row"
                >
                  <span class="truncate-1 file-title">
                    {{ file.title || `作品 #${file.work_id}` }}
                    <template v-if="file.attempt > 1">（第 {{ file.attempt - 1 }} 次重试）</template>
                  </span>
                  <el-progress
                    :percentage="fileProgressPercent(file.downloaded, file.total)"
                    :indeterminate="file.total === null || file.total <= 0"
                    :stroke-width="5"
                    :show-text="false"
                    class="active-file-progress"
                  />
                  <span class="muted-text num-tabular file-bytes">
                    {{ formatBytes(file.downloaded) }}
                    <template v-if="file.total"> / {{ formatBytes(file.total) }}</template>
                  </span>
                </div>
              </div>
            </div>

            <!-- 页签：SegmentedPill（参照 LeiBox glass-tab-menu） -->
            <div class="detail-tabs-bar">
              <SegmentedPill
                v-model="activeTab"
                :items="detailTabItems"
                size="sm"
                role="tablist"
                aria-label="任务详情视图"
              />
            </div>

            <!-- 页签 1：日志 -->
            <div v-show="activeTab === 'logs'" class="logs-pane">
              <div class="log-toolbar">
                <SegmentedPill
                  v-model="logLevelFilter"
                  :items="logLevelItems"
                  size="sm"
                  role="radiogroup"
                  aria-label="按日志级别筛选"
                />

                <el-input
                  v-model="logSearch"
                  size="small"
                  placeholder="搜索日志…"
                  clearable
                  aria-label="搜索日志"
                  class="log-search-input"
                  @input="handleLogSearchInput"
                />

                <div class="log-toolbar-actions">
                  <el-button
                    v-if="errorCount > 0"
                    size="small"
                    @click="jumpToFirstError"
                  >
                    跳到第一个错误
                  </el-button>
                  <el-button size="small" @click="copyLogs">复制</el-button>
                </div>
              </div>

              <div class="log-viewport-wrap">
                <div
                  ref="logBoxRef"
                  class="log-box"
                  tabindex="0"
                  aria-label="任务运行日志"
                  @scroll="handleLogScroll"
                >
                  <div v-if="loadingAllLogs" class="log-status-tip muted-text">
                    正在加载全部日志以便搜索…
                  </div>
                  <div v-if="filteredLogs.length === 0" class="muted-text log-empty">
                    {{ logs.length === 0 ? '暂无日志输出。' : '没有符合条件的日志。' }}
                  </div>
                  <div
                    v-for="entry in filteredLogs"
                    :key="entry.id"
                    :data-log-id="entry.id"
                    class="log-line"
                    :class="`log-${entry.level}`"
                  >
                    <span class="log-time mono-text">{{ formatTimeOnly(entry.time) }}</span>
                    <span class="log-level">{{ logLevelLabel(entry.level) }}</span>
                    <span class="log-msg">{{ entry.message }}</span>
                  </div>
                </div>

                <button
                  v-if="!autoFollow && filteredLogs.length > 0"
                  type="button"
                  class="back-to-latest-btn"
                  @click="resumeAutoFollow"
                >
                  回到最新 ↓
                </button>
              </div>
            </div>

            <!-- 页签 2：博主明细（每行 40px 紧凑表格） -->
            <div v-show="activeTab === 'items'" class="items-pane">
              <div v-if="runDetail.items.length === 0" class="muted-text log-empty">
                暂无明细记录。
              </div>
              <table v-else class="compact-items-table">
                <thead>
                  <tr>
                    <th>{{ runDetail.trigger === 'retry' ? '作品' : '博主' }}</th>
                    <th style="width: 90px">状态</th>
                    <th style="width: 140px">结果</th>
                    <th>说明</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="(item, idx) in runDetail.items" :key="idx">
                    <td class="truncate-1" :title="item.name">{{ item.name }}</td>
                    <td>
                      <MetaPill :tone="runItemTone(item.status)">
                        {{ runItemStatusLabel(item.status) }}
                      </MetaPill>
                    </td>
                    <td class="num-tabular">
                      <span
                        v-if="item.status === 'completed' && item.completed === 0 && item.failed === 0"
                        class="muted-text"
                      >
                        无新作品
                      </span>
                      <template v-else>
                        <span>新增 {{ item.completed }}</span>
                        <span v-if="item.failed > 0" class="danger-text"> · 失败 {{ item.failed }}</span>
                      </template>
                    </td>
                    <td
                      class="truncate-1"
                      :class="{ 'danger-text': Boolean(item.error) }"
                      :title="item.error || ''"
                    >
                      {{ item.error || '—' }}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </template>
        </StateView>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowLeft } from '@element-plus/icons-vue'
import { api } from '@/api/endpoints'
import { getErrorMessage } from '@/api/client'
import type { Run, RunDetail, RunItemStatus, RunLog, RunLogLevel, RunStatus } from '@/api/types'
import { refreshCookieBanner, setActiveRunFlag } from '@/state/appState'
import { createSerialPoller } from '@/utils/polling'
import { createIncrementalLogLoader } from '@/utils/logLoader'
import { copyText } from '@/utils/clipboard'
import { confirmAction } from '@/utils/confirm'
import { notifyError, notifySuccess } from '@/utils/feedback'
import { useIsMobile } from '@/utils/viewport'
import {
  formatBytes,
  formatDateTime,
  formatElapsed,
  formatShortDateTime,
  formatSpeed,
  formatTimeOnly,
  isActiveRunStatus,
  runItemStatusLabel,
  runReasonLabel,
  runStatusLabel,
  runTriggerLabel,
} from '@/utils/format'
import StateView from '@/components/StateView.vue'
import SegmentedPill, { type SegmentedPillItem } from '@/components/leibox/SegmentedPill.vue'
import MetaPill from '@/components/leibox/MetaPill.vue'
import BorderBeamCard from '@/components/leibox/BorderBeamCard.vue'

const route = useRoute()
const router = useRouter()
const isMobile = useIsMobile()

const statusFilter = ref<RunStatus | ''>('')
const page = ref(1)
const pageSize = 20
const runs = ref<Run[]>([])
const total = ref(0)
const listLoading = ref(true)
const listError = ref<string | null>(null)

const selectedRunId = ref<number | null>(null)
const runDetail = ref<RunDetail | null>(null)
const detailLoading = ref(false)
const detailError = ref<string | null>(null)
const mobileShowDetail = ref(false)
let pushedMobileDetailHistory = false

const activeTab = ref<'logs' | 'items'>('logs')
const logs = ref<RunLog[]>([])
const logLevelFilter = ref<'all' | 'warning' | 'error'>('all')
const logSearch = ref('')
const loadingAllLogs = ref(false)
const autoFollow = ref(true)
const logBoxRef = ref<HTMLElement | null>(null)

const startingRun = ref(false)
const cancelling = ref(false)

const logLoader = createIncrementalLogLoader((runId, after, limit, signal) =>
  api.getRunLogs(runId, after, limit, signal),
)

const hasActiveRun = computed(() => {
  if (runDetail.value && isActiveRunStatus(runDetail.value.status)) return true
  return runs.value.some((r) => isActiveRunStatus(r.status))
})

const warningCount = computed(() => logs.value.filter((l) => l.level === 'warning').length)
const errorCount = computed(() => logs.value.filter((l) => l.level === 'error').length)

const detailTabItems = computed<SegmentedPillItem[]>(() => [
  { value: 'logs', label: '日志', count: logs.value.length },
  {
    value: 'items',
    label: runDetail.value?.trigger === 'retry' ? '作品明细' : '博主明细',
    count: runDetail.value?.items.length ?? 0,
  },
])

const logLevelItems = computed<SegmentedPillItem[]>(() => [
  { value: 'all', label: '全部' },
  { value: 'warning', label: '警告', count: warningCount.value },
  { value: 'error', label: '错误', count: errorCount.value },
])

const filteredLogs = computed(() => {
  const q = logSearch.value.trim().toLowerCase()
  return logs.value.filter((entry) => {
    if (logLevelFilter.value !== 'all' && entry.level !== logLevelFilter.value) {
      return false
    }
    if (q && !entry.message.toLowerCase().includes(q)) {
      return false
    }
    return true
  })
})

function runStatusTone(status: RunStatus): 'neutral' | 'running' | 'success' | 'warning' | 'danger' {
  switch (status) {
    case 'running':
      return 'running'
    case 'completed':
      return 'success'
    case 'partial':
    case 'interrupted':
      return 'warning'
    case 'failed':
      return 'danger'
    default:
      return 'neutral'
  }
}

function runItemTone(status: RunItemStatus): 'neutral' | 'running' | 'success' | 'warning' | 'danger' {
  switch (status) {
    case 'running':
      return 'running'
    case 'completed':
      return 'success'
    case 'failed':
      return 'danger'
    case 'skipped':
      return 'warning'
    default:
      return 'neutral'
  }
}

function logLevelLabel(level: RunLogLevel): string {
  switch (level) {
    case 'info':
      return '信息'
    case 'warning':
      return '警告'
    case 'error':
      return '错误'
  }
}

function fileProgressPercent(downloaded: number, totalBytes: number | null): number {
  if (!totalBytes || totalBytes <= 0) return 0
  return Math.min(100, Math.max(0, Math.round((downloaded / totalBytes) * 100)))
}

async function scrollLogsToBottom() {
  if (!autoFollow.value) return
  await nextTick()
  if (logBoxRef.value) {
    logBoxRef.value.scrollTop = logBoxRef.value.scrollHeight
  }
}

function handleLogScroll() {
  const box = logBoxRef.value
  if (!box) return
  const distanceFromBottom = box.scrollHeight - box.scrollTop - box.clientHeight
  autoFollow.value = distanceFromBottom <= 24
}

function resumeAutoFollow() {
  autoFollow.value = true
  void scrollLogsToBottom()
}

async function ensureAllLogsLoaded() {
  if (!selectedRunId.value || !logLoader.getState().hasMore || loadingAllLogs.value) return
  const targetId = selectedRunId.value
  loadingAllLogs.value = true
  try {
    let guard = 0
    while (logLoader.getState().hasMore && selectedRunId.value === targetId && guard < 20) {
      const next = await logLoader.loadNext(targetId)
      if (selectedRunId.value !== targetId) return
      logs.value = next.logs
      guard += 1
    }
  } finally {
    loadingAllLogs.value = false
  }
}

function handleLogSearchInput() {
  if (logSearch.value.trim()) {
    void ensureAllLogsLoaded()
  }
}

async function jumpToFirstError() {
  await ensureAllLogsLoaded()
  logLevelFilter.value = 'all'
  logSearch.value = ''
  const firstErr = logs.value.find((l) => l.level === 'error')
  if (!firstErr) return
  autoFollow.value = false
  await nextTick()
  const el = logBoxRef.value?.querySelector(`[data-log-id="${firstErr.id}"]`)
  if (el && typeof el.scrollIntoView === 'function') {
    el.scrollIntoView({ block: 'center' })
  }
}

// 使用带 execCommand 退路的 copyText，支持 HTTP 局域网 IP 访问
async function copyLogs() {
  const text = filteredLogs.value
    .map((l) => `${formatTimeOnly(l.time)} [${logLevelLabel(l.level)}] ${l.message}`)
    .join('\n')
  if (!text) {
    notifyError('当前没有可复制的日志')
    return
  }
  const ok = await copyText(text)
  if (ok) {
    notifySuccess(`已复制 ${filteredLogs.value.length} 条日志`)
  } else {
    notifyError('复制失败，请手动选中复制')
  }
}

function applyDefaultTabForRun(detail: RunDetail) {
  if (detail.works_failed > 0 || detail.status === 'failed' || detail.status === 'partial') {
    activeTab.value = 'items'
  } else {
    activeTab.value = 'logs'
  }
}

let tabInitializedForRunId: number | null = null

async function pollTick(signal?: AbortSignal) {
  try {
    const listRes = await api.getRuns(
      { status: statusFilter.value, page: page.value, page_size: pageSize },
      signal,
    )
    runs.value = listRes.items
    total.value = listRes.total
    listError.value = null
    listLoading.value = false
    setActiveRunFlag(listRes.items.some((r) => isActiveRunStatus(r.status)))

    if (selectedRunId.value === null && listRes.items.length > 0 && listRes.items[0]) {
      selectedRunId.value = listRes.items[0].id
    }

    if (selectedRunId.value !== null) {
      const targetId = selectedRunId.value
      try {
        const detail = await api.getRun(targetId, signal)
        if (selectedRunId.value !== targetId) return
        runDetail.value = detail
        detailError.value = null
        detailLoading.value = false

        if (tabInitializedForRunId !== targetId) {
          tabInitializedForRunId = targetId
          applyDefaultTabForRun(detail)
        }

        if (detail.reason === 'cookie_invalid') {
          void refreshCookieBanner()
        }

        const prevCount = logs.value.length
        const logState = await logLoader.loadNext(targetId, signal)
        if (selectedRunId.value !== targetId) return
        logs.value = logState.logs
        if (logState.logs.length > prevCount && autoFollow.value) {
          void scrollLogsToBottom()
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') return
        if (!runDetail.value) {
          detailError.value = getErrorMessage(err, '加载任务详情失败，请稍后重试。')
        }
        detailLoading.value = false
      }
    }
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') return
    if (runs.value.length === 0) {
      listError.value = getErrorMessage(err, '加载任务列表失败，请稍后重试。')
    }
    listLoading.value = false
  }
}

const poller = createSerialPoller({
  task: (signal) => pollTick(signal),
  getIntervalMs: () => (hasActiveRun.value ? 2000 : 15000),
})

function manualRefresh() {
  poller.triggerNow()
}

function openMobileDetail() {
  if (!mobileShowDetail.value) {
    mobileShowDetail.value = true
    if (isMobile.value && !pushedMobileDetailHistory && typeof window !== 'undefined') {
      try {
        window.history.pushState({ ...(window.history.state || {}), __runDetailOpen: true }, '')
        pushedMobileDetailHistory = true
      } catch {
        pushedMobileDetailHistory = false
      }
    }
  }
}

function closeMobileDetail(fromPopstate: boolean) {
  mobileShowDetail.value = false
  if (!fromPopstate && pushedMobileDetailHistory) {
    pushedMobileDetailHistory = false
    if (typeof window !== 'undefined' && window.history.state?.__runDetailOpen) {
      window.history.back()
    }
  }
}

// 手机系统返回键先从任务详情回到任务列表
function handlePopstate() {
  if (isMobile.value && mobileShowDetail.value && pushedMobileDetailHistory) {
    pushedMobileDetailHistory = false
    closeMobileDetail(true)
  }
}

function selectRun(runId: number, showMobile = false) {
  if (showMobile && isMobile.value) {
    openMobileDetail()
  }
  if (selectedRunId.value === runId) return
  selectedRunId.value = runId
  tabInitializedForRunId = null
  runDetail.value = null
  detailError.value = null
  detailLoading.value = true
  logLevelFilter.value = 'all'
  logSearch.value = ''
  autoFollow.value = true
  logLoader.reset(runId)
  logs.value = []
  void router.replace({ name: 'runs', query: { id: String(runId) } })
  poller.triggerNow()
}

function handleStatusChange() {
  page.value = 1
  poller.triggerNow()
}

function clearStatusFilter() {
  statusFilter.value = ''
  handleStatusChange()
}

async function handleCreateRun() {
  const ok = await confirmAction({
    title: '立即下载全部订阅',
    message: '将立即检查所有已启用的订阅博主并下载新作品。确定开始吗？',
    confirmText: '开始下载',
  })
  if (!ok) return

  startingRun.value = true
  try {
    const run = await api.createRun()
    notifySuccess(`已启动下载任务 #${run.id}`)
    selectRun(run.id, true)
  } catch (err) {
    notifyError(getErrorMessage(err, '启动下载任务失败，请稍后重试。'))
  } finally {
    startingRun.value = false
  }
}

async function handleCancelRun() {
  if (!runDetail.value) return
  const ok = await confirmAction({
    title: '取消任务',
    message:
      '取消后将停止下载新文件，并中断正在进行的文件下载（已下载的临时文件会保留用于续传）。确定取消吗？',
    confirmText: '确认取消',
    cancelText: '继续运行',
    type: 'warning',
  })
  if (!ok) return

  cancelling.value = true
  try {
    const updated = await api.cancelRun(runDetail.value.id)
    runDetail.value = { ...runDetail.value, ...updated }
    notifySuccess('已发出取消指令')
    poller.triggerNow()
  } catch (err) {
    notifyError(getErrorMessage(err, '取消任务失败，请稍后重试。'))
  } finally {
    cancelling.value = false
  }
}

onMounted(() => {
  window.addEventListener('popstate', handlePopstate)
  const idParam = typeof route.query.id === 'string' ? Number(route.query.id) : NaN
  if (Number.isInteger(idParam) && idParam > 0) {
    selectedRunId.value = idParam
    detailLoading.value = true
    if (isMobile.value) openMobileDetail()
  }
  poller.start()
})

onUnmounted(() => {
  window.removeEventListener('popstate', handlePopstate)
  poller.stop()
})
</script>

<style scoped>
.runs-page {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}

.runs-page-header {
  flex-shrink: 0;
}

.runs-layout {
  flex: 1;
  min-height: 0;
  overflow: hidden;
  display: grid;
  grid-template-columns: 300px minmax(0, 1fr);
  gap: 16px;
}

.runs-list-panel,
.run-detail-panel {
  margin-top: 0 !important;
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.runs-list-panel {
  padding: 12px;
  overflow-y: auto;
}

.run-detail-panel {
  padding: 16px 20px;
}

.run-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.run-row {
  width: 100%;
  text-align: left;
  padding: 12px;
  border-radius: calc(var(--app-radius-panel) - 1.5px);
  border: 0;
  background: var(--app-surface);
  color: inherit;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 6px;
  transition: background-color var(--app-transition);
}

.run-row:hover {
  background: var(--app-surface-muted);
}

.run-row.active {
  background: var(--app-surface-muted);
  box-shadow: inset 0 0 0 1.5px var(--app-text);
}

.run-row-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.run-row-id {
  font-size: 13px;
  font-weight: 600;
}

.run-row-pills {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
}

.run-row-time {
  font-size: 12px;
}

.detail-summary-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--app-border);
  flex-shrink: 0;
}

.detail-title-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 13px;
}

.detail-run-id {
  font-size: 15px;
  color: var(--app-text);
}

.detail-metrics-inline {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  font-size: 13px;
}

.detail-alert {
  margin-top: 10px;
  flex-shrink: 0;
}

.running-banner {
  margin-top: 10px;
  padding: 12px 14px;
  border-radius: 16px;
  background: var(--app-surface-muted);
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex-shrink: 0;
}

.running-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 14px;
  font-size: 12px;
  color: var(--app-text-secondary);
}

.active-files-compact {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.active-file-row {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 12px;
  min-width: 0;
}

.active-file-progress {
  width: 110px;
  flex-shrink: 0;
}

.file-title {
  flex: 1;
  min-width: 0;
}

.file-bytes {
  flex-shrink: 0;
  font-size: 12px;
}

.detail-tabs-bar {
  display: flex;
  align-items: center;
  margin-top: 12px;
  flex-shrink: 0;
}

.logs-pane {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  padding-top: 10px;
}

.log-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 10px;
  flex-shrink: 0;
}

.log-search-input {
  width: 200px;
}

.log-toolbar-actions {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 6px;
}

.log-viewport-wrap {
  position: relative;
  flex: 1;
  min-height: 0;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.log-box {
  flex: 1;
  height: 100%;
  min-height: 0;
  overflow-y: auto;
  padding: 12px 14px;
  border-radius: 16px;
  border: 1px solid var(--app-border);
  background: var(--app-surface-muted);
  font-size: 12px;
  line-height: 1.65;
}

.log-status-tip {
  margin-bottom: 6px;
  font-size: 12px;
}

.log-empty {
  padding: 24px 0;
  text-align: center;
}

.log-line {
  display: flex;
  align-items: baseline;
  gap: 8px;
  word-break: break-word;
}

.log-time {
  flex-shrink: 0;
  color: var(--app-text-muted);
}

.log-level {
  flex-shrink: 0;
  font-weight: 600;
}

.log-info .log-level {
  color: var(--app-text-secondary);
}

.log-warning .log-level,
.log-warning .log-msg {
  color: var(--app-warning-text);
}

.log-error .log-level,
.log-error .log-msg {
  color: var(--app-danger-text);
}

.back-to-latest-btn {
  position: absolute;
  right: 14px;
  bottom: 14px;
  padding: 7px 14px;
  border-radius: 9999px;
  border: 1px solid rgba(255, 255, 255, 0.12);
  background: var(--app-float-bg);
  color: var(--app-float-fg);
  font-size: 12px;
  font-weight: 600;
  box-shadow: var(--app-dialog-shadow);
  cursor: pointer;
}

.items-pane {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding-top: 8px;
}

.compact-items-table {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
  font-size: 13px;
}

.compact-items-table th {
  height: 36px;
  text-align: left;
  font-weight: 500;
  color: var(--app-text-muted);
  border-bottom: 1px solid var(--app-border);
  padding: 0 8px;
}

.compact-items-table td {
  height: 40px;
  border-bottom: 1px solid var(--app-border);
  padding: 0 8px;
  color: var(--app-text);
}

.pagination-wrap {
  margin-top: 12px;
  display: flex;
  justify-content: center;
}

.mobile-back-bar {
  margin-bottom: 10px;
}

.mobile-back-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border: 0;
  background: transparent;
  color: var(--app-text);
  font-size: 14px;
  font-weight: 600;
  padding: 0;
  cursor: pointer;
}

@media (max-width: 767px) {
  .runs-page {
    height: auto;
  }

  .runs-layout {
    grid-template-columns: minmax(0, 1fr);
    overflow: visible;
    min-width: 0;
  }

  .runs-list-panel,
  .run-detail-panel {
    height: auto;
    overflow: visible;
    padding: 12px;
    min-width: 0;
    max-width: 100%;
  }

  .running-banner {
    min-width: 0;
    max-width: 100%;
    overflow: hidden;
  }

  .active-file-row {
    flex-wrap: wrap;
    gap: 6px 10px;
  }

  .active-file-row .file-title {
    flex: 1 1 100%;
  }

  .active-file-progress {
    flex: 1;
    width: auto;
    min-width: 0;
  }

  .log-viewport-wrap,
  .log-box {
    min-width: 0;
    max-width: 100%;
  }

  .log-line {
    flex-wrap: wrap;
    overflow-wrap: anywhere;
  }

  .log-search-input {
    width: 100%;
  }

  .log-toolbar-actions {
    margin-left: 0;
    width: 100%;
  }

  .log-box {
    min-height: 54vh;
    max-height: 62vh;
  }
}
</style>
