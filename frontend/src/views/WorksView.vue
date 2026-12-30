<template>
  <div class="works-page" :class="{ 'has-batch-bar': selectedIds.length > 0 }">
    <div class="page-header">
      <div class="page-header-main">
        <h1 class="page-title">作品</h1>
        <p class="page-summary num-tabular">
          共 {{ total }} 个作品
          <template v-if="filters.run_id">· 任务 #{{ filters.run_id }}</template>
        </p>
      </div>
      <div class="page-actions">
        <el-button @click="fetchWorks(true)">刷新</el-button>
      </div>
    </div>

    <!-- 固定在顶部的磨砂胶囊筛选栏 -->
    <section class="filter-sticky" aria-label="筛选作品">
      <div class="mobile-filter-bar">
        <el-input
          v-model="searchInput"
          placeholder="搜索标题或作者"
          clearable
          class="mobile-search-input"
          aria-label="搜索标题或作者"
          @keydown.enter.prevent="commitSearchNow"
          @clear="commitSearchNow"
        />
        <el-button
          class="touch-target"
          :type="activeFilterChips.length > 0 ? 'primary' : 'default'"
          @click="mobileFilterSheetOpen = true"
        >
          筛选<template v-if="activeFilterChips.length > 0"> ({{ activeFilterChips.length }})</template>
        </el-button>
      </div>

      <div class="desktop-filter-bar">
        <el-select
          v-model="filters.subscription_id"
          placeholder="全部博主"
          clearable
          filterable
          aria-label="按博主筛选"
          class="filter-select-sub"
          @change="applyFilter"
        >
          <el-option
            v-for="opt in subOptions"
            :key="opt.id"
            :label="optionLabel(opt)"
            :value="opt.id"
          />
        </el-select>

        <el-select
          v-model="filters.status"
          placeholder="全部状态"
          aria-label="按状态筛选"
          class="filter-select-sm"
          @change="applyFilter"
        >
          <el-option label="全部状态" value="" />
          <el-option label="已下载" value="completed" />
          <el-option label="待下载" value="pending" />
          <el-option label="下载中" value="downloading" />
          <el-option label="失败" value="failed" />
          <el-option label="已删除" value="deleted" />
        </el-select>

        <el-select
          v-model="timePreset"
          placeholder="全部时间"
          aria-label="按时间筛选"
          class="filter-select-sm"
          @change="applyTimePreset"
        >
          <el-option label="全部时间" value="" />
          <el-option label="今天下载" value="downloaded_today" />
          <el-option label="近 7 天下载" value="downloaded_7d" />
          <el-option label="近 30 天发布" value="published_30d" />
          <el-option v-if="timePreset === 'custom'" label="自定义日期" value="custom" />
        </el-select>

        <el-select
          v-model="sortPreset"
          aria-label="排序方式"
          class="filter-select-sort"
          @change="applySortPreset"
        >
          <el-option label="最新发布" value="published_at:desc" />
          <el-option label="最早发布" value="published_at:asc" />
          <el-option label="最近下载" value="downloaded_at:desc" />
          <el-option label="文件最大" value="size_bytes:desc" />
          <el-option label="文件最小" value="size_bytes:asc" />
        </el-select>

        <el-popover placement="bottom-start" :width="320" trigger="click">
          <template #reference>
            <el-button :type="moreFilterCount > 0 ? 'primary' : 'default'">
              更多<template v-if="moreFilterCount > 0"> ({{ moreFilterCount }})</template>
            </el-button>
          </template>
          <div class="more-popover">
            <div class="more-field">
              <label for="works-type-pop" class="more-label">作品类型</label>
              <el-select
                id="works-type-pop"
                v-model="filters.type"
                style="width: 100%"
                @change="applyFilter"
              >
                <el-option label="全部类型" value="" />
                <el-option label="视频" value="video" />
                <el-option label="图集" value="gallery" />
                <el-option label="实况" value="live_photo" />
              </el-select>
            </div>
            <div class="more-field">
              <span class="more-label">发布日期</span>
              <div class="date-pair">
                <el-input
                  v-model="filters.published_from"
                  type="date"
                  aria-label="发布开始日期"
                  @change="applyFilter"
                />
                <span class="muted-text">至</span>
                <el-input
                  v-model="filters.published_to"
                  type="date"
                  aria-label="发布结束日期"
                  @change="applyFilter"
                />
              </div>
            </div>
            <div class="more-field">
              <span class="more-label">下载日期</span>
              <div class="date-pair">
                <el-input
                  v-model="filters.downloaded_from"
                  type="date"
                  aria-label="下载开始日期"
                  @change="applyFilter"
                />
                <span class="muted-text">至</span>
                <el-input
                  v-model="filters.downloaded_to"
                  type="date"
                  aria-label="下载结束日期"
                  @change="applyFilter"
                />
              </div>
            </div>
          </div>
        </el-popover>

        <el-input
          v-model="searchInput"
          placeholder="搜索标题或作者"
          clearable
          aria-label="搜索标题或作者"
          class="filter-search-input"
          @keydown.enter.prevent="commitSearchNow"
          @clear="commitSearchNow"
        />
      </div>

      <!-- 已选筛选条件标签 -->
      <div v-if="activeFilterChips.length > 0" class="filter-chips">
        <el-tag
          v-for="chip in activeFilterChips"
          :key="chip.key"
          size="small"
          closable
          disable-transitions
          type="info"
          @close="removeFilterChip(chip.key)"
        >
          {{ chip.label }}
        </el-tag>
        <el-button link type="primary" size="small" @click="resetFilters">清除全部</el-button>
      </div>
    </section>

    <!-- 部分失败反馈 -->
    <el-alert
      v-if="partialFailures.length > 0"
      type="warning"
      show-icon
      closable
      class="partial-alert"
      :title="partialFailureTitle"
      @close="partialFailures = []"
    >
      <template #default>
        <ul class="failure-list">
          <li v-for="fail in partialFailures" :key="fail.id">
            作品 #{{ fail.id }}：{{ fail.message }}
          </li>
        </ul>
      </template>
    </el-alert>

    <!-- 作品网格 -->
    <section aria-label="作品列表">
      <div v-if="initialLoading" class="works-grid" role="status" aria-label="加载作品中">
        <div v-for="n in 10" :key="n" class="work-card skeleton-card">
          <div class="card-cover-wrap">
            <DotMatrixLoader :active="n <= 5" />
          </div>
          <div class="card-body">
            <div class="skeleton-line" />
            <div class="skeleton-line short" />
          </div>
        </div>
      </div>

      <StateView
        v-else
        :loading="false"
        :error="loadError"
        error-title="加载作品列表失败"
        :empty="items.length === 0"
        :empty-title="hasFilters ? '没有符合条件的作品' : '还没有已保存的作品'"
        :empty-description="
          hasFilters
            ? '试试放宽或清除当前筛选条件。'
            : '前往“博主订阅”添加博主并开始下载，作品会自动出现在这里。'
        "
        @retry="fetchWorks(true)"
      >
        <template #action>
          <el-button v-if="hasFilters" type="primary" @click="resetFilters">
            清除筛选
          </el-button>
          <RouterLink v-else to="/subscriptions" class="el-button el-button--primary">
            前往添加订阅
          </RouterLink>
        </template>

        <div class="works-grid">
          <article
            v-for="work in items"
            :key="work.id"
            :data-work-id="work.id"
            class="work-card"
            :class="{
              selected: isSelected(work.id),
              'viewer-focused': lastViewedWorkId === work.id,
            }"
          >
            <div class="card-cover-wrap">
              <label
                class="select-overlay"
                :class="{ visible: isSelected(work.id) || selectedIds.length > 0 }"
                @click.stop
              >
                <el-checkbox
                  :model-value="isSelected(work.id)"
                  :aria-label="`选择作品 ${work.title || work.id}`"
                  @change="() => toggleSelect(work.id)"
                />
              </label>

              <button
                type="button"
                class="cover-btn"
                :aria-label="`查看作品 ${work.title || work.id}`"
                @click="openViewer(work.id)"
              >
                <DotMatrixLoader
                  v-if="work.status === 'downloading'"
                  caption="下载中"
                />
                <img
                  v-else-if="work.cover_url"
                  :src="work.cover_url"
                  :alt="work.title || work.author_name"
                  loading="lazy"
                />
                <div v-else class="cover-placeholder">{{ workTypeLabel(work.type) }}</div>

                <span
                  v-if="work.status !== 'completed'"
                  class="status-pill"
                  :class="`status-${work.status}`"
                >
                  {{ workStatusLabel(work.status) }}
                </span>

                <span class="badge-left">{{ workTypeLabel(work.type) }}</span>
                <span v-if="work.duration" class="badge-right num-tabular">
                  {{ formatDuration(work.duration) }}
                </span>
                <span v-else-if="work.file_count > 1" class="badge-right num-tabular">
                  {{ work.file_count }} 项
                </span>
              </button>
            </div>

            <div class="card-body">
              <button
                type="button"
                class="title-btn truncate-2"
                @click="openViewer(work.id)"
              >
                {{ work.title || '无标题作品' }}
              </button>

              <div class="card-meta truncate-1">
                <span>{{ work.author_name }}</span>
                <span>·</span>
                <span class="num-tabular">{{ formatDate(work.published_at) }}</span>
              </div>

              <!-- 仅失败和待下载带按钮；普通卡片不预留按钮空白 -->
              <div
                v-if="work.status === 'failed' || work.status === 'pending'"
                class="card-quick-action"
              >
                <el-button
                  size="small"
                  :type="work.status === 'failed' ? 'danger' : 'primary'"
                  plain
                  style="width: 100%"
                  @click="retrySingle(work)"
                >
                  {{ work.status === 'failed' ? '重试' : '立即下载' }}
                </el-button>
              </div>
            </div>
          </article>
        </div>

        <div v-if="total > filters.page_size" class="pagination-wrap">
          <el-pagination
            v-model:current-page="filters.page"
            :page-size="filters.page_size"
            :total="total"
            layout="total, prev, pager, next"
            @current-change="handlePageChange"
          />
        </div>
      </StateView>
    </section>

    <!-- 深色悬浮胶囊批量操作条（参照 LeiBox bouncy-access） -->
    <FloatingBar :visible="selectedIds.length > 0" aria-label="批量操作">
      <div class="batch-left">
        <strong class="num-tabular">已选 {{ selectedIds.length }}</strong>
        <button type="button" class="float-link-btn" @click="toggleSelectAll">
          {{ allSelected ? '取消全选' : '全选本页' }}
        </button>
      </div>
      <div class="batch-right">
        <button
          type="button"
          class="float-pill-btn primary"
          :disabled="batchLoading"
          @click="handleBatchRetry"
        >
          下载 / 重试
        </button>
        <button
          type="button"
          class="float-pill-btn danger"
          :disabled="batchLoading"
          @click="handleBatchDelete"
        >
          删除
        </button>
        <button type="button" class="float-pill-btn" @click="selectedIds = []">
          取消
        </button>
      </div>
    </FloatingBar>

    <!-- 手机端筛选底部面板 -->
    <AppBottomSheet v-model="mobileFilterSheetOpen" title="筛选作品">
      <div class="mobile-filter-form">
        <div class="more-field">
          <label class="more-label">博主</label>
          <el-select
            v-model="filters.subscription_id"
            placeholder="全部博主"
            clearable
            filterable
            style="width: 100%"
          >
            <el-option
              v-for="opt in subOptions"
              :key="opt.id"
              :label="optionLabel(opt)"
              :value="opt.id"
            />
          </el-select>
        </div>

        <div class="more-field">
          <label class="more-label">状态</label>
          <el-select v-model="filters.status" style="width: 100%">
            <el-option label="全部状态" value="" />
            <el-option label="已下载" value="completed" />
            <el-option label="待下载" value="pending" />
            <el-option label="下载中" value="downloading" />
            <el-option label="失败" value="failed" />
            <el-option label="已删除" value="deleted" />
          </el-select>
        </div>

        <div class="more-field">
          <label class="more-label">类型</label>
          <el-select v-model="filters.type" style="width: 100%">
            <el-option label="全部类型" value="" />
            <el-option label="视频" value="video" />
            <el-option label="图集" value="gallery" />
            <el-option label="实况" value="live_photo" />
          </el-select>
        </div>

        <div class="more-field">
          <label class="more-label">排序</label>
          <el-select v-model="sortPreset" style="width: 100%" @change="syncSortFromPreset">
            <el-option label="最新发布" value="published_at:desc" />
            <el-option label="最早发布" value="published_at:asc" />
            <el-option label="最近下载" value="downloaded_at:desc" />
            <el-option label="文件最大" value="size_bytes:desc" />
            <el-option label="文件最小" value="size_bytes:asc" />
          </el-select>
        </div>

        <div class="more-field">
          <span class="more-label">下载日期</span>
          <div class="date-pair">
            <el-input v-model="filters.downloaded_from" type="date" aria-label="下载开始日期" />
            <span class="muted-text">至</span>
            <el-input v-model="filters.downloaded_to" type="date" aria-label="下载结束日期" />
          </div>
        </div>

        <div class="more-field">
          <span class="more-label">发布日期</span>
          <div class="date-pair">
            <el-input v-model="filters.published_from" type="date" aria-label="发布开始日期" />
            <span class="muted-text">至</span>
            <el-input v-model="filters.published_to" type="date" aria-label="发布结束日期" />
          </div>
        </div>
      </div>

      <template #footer>
        <el-button @click="resetFiltersAndCloseSheet">重置</el-button>
        <el-button type="primary" @click="applyFiltersAndCloseSheet">应用</el-button>
      </template>
    </AppBottomSheet>

    <!-- 全屏作品查看器 -->
    <WorkViewer
      :visible="viewerVisible"
      :work-id="viewerWorkId"
      :current-position="viewerGlobalPosition"
      :total-count="total"
      :can-prev="viewerCanPrev"
      :can-next="viewerCanNext"
      :navigating="viewerNavigating"
      :original-quality="originalQualityEnabled"
      @update:visible="onViewerVisibleChange"
      @prev="handleViewerPrev"
      @next="handleViewerNext"
      @changed="handleViewerChanged"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import { api } from '@/api/endpoints'
import { getErrorMessage } from '@/api/client'
import type { SubscriptionOption, Work } from '@/api/types'
import {
  getSavedRouteQuery,
  getSavedScrollPosition,
  makeQuerySignature,
  saveRouteQuery,
} from '@/state/appState'
import {
  defaultWorksFilter,
  hasAnyWorkFilter,
  parseWorksFilterFromQuery,
  serializeWorksFilterToQuery,
  type WorksFilterState,
  type WorkSortField,
  type SortOrder,
} from '@/utils/worksFilter'
import {
  formatDate,
  formatDuration,
  getTodayDateString,
  workStatusLabel,
  workTypeLabel,
} from '@/utils/format'
import { confirmAction, confirmDanger } from '@/utils/confirm'
import { notifyError, notifySuccess } from '@/utils/feedback'
import StateView from '@/components/StateView.vue'
import AppBottomSheet from '@/components/AppBottomSheet.vue'
import WorkViewer from '@/components/WorkViewer.vue'
import FloatingBar from '@/components/leibox/FloatingBar.vue'
import DotMatrixLoader from '@/components/leibox/DotMatrixLoader.vue'

const route = useRoute()
const router = useRouter()

const filters = reactive<WorksFilterState>(parseWorksFilterFromQuery(route.query))
const searchInput = ref(filters.q)
const subOptions = ref<SubscriptionOption[]>([])
const items = ref<Work[]>([])
const total = ref(0)
const initialLoading = ref(true)
const loadError = ref<string | null>(null)
const mobileFilterSheetOpen = ref(false)
const originalQualityEnabled = ref(true)

const selectedIds = ref<number[]>([])
const batchLoading = ref(false)
const partialFailureTitle = ref('')
const partialFailures = ref<{ id: number; message: string }[]>([])

// 查看器状态（记住位置，作品移出列表后仍可前后切换）
const viewerVisible = ref(false)
const viewerWorkId = ref<number | null>(null)
const lastViewedWorkId = ref<number | null>(null)
const viewerLastKnownLocalIndex = ref(0)
const viewerLastKnownGlobalPos = ref(0)
let closingViewerRestoreQuery: Record<string, string> | null = null
let closingViewerRestoreTimer: ReturnType<typeof setTimeout> | null = null

function getCurrentSerializedQuery(): Record<string, string> {
  const serialized = serializeWorksFilterToQuery(filters)
  const record: Record<string, string> = {}
  for (const [k, v] of Object.entries(serialized)) {
    if (typeof v === 'string') record[k] = v
  }
  return record
}

function clearClosingViewerRestore() {
  closingViewerRestoreQuery = null
  if (closingViewerRestoreTimer) {
    clearTimeout(closingViewerRestoreTimer)
    closingViewerRestoreTimer = null
  }
}

function onViewerVisibleChange(nextVisible: boolean) {
  if (!nextVisible && viewerVisible.value) {
    // 联调修复 #1：跨页浏览后无论 Esc / × / 系统返回关闭，均保留当前页与筛选参数
    closingViewerRestoreQuery = getCurrentSerializedQuery()
    if (closingViewerRestoreTimer) clearTimeout(closingViewerRestoreTimer)
    closingViewerRestoreTimer = setTimeout(() => {
      closingViewerRestoreQuery = null
      closingViewerRestoreTimer = null
    }, 500)
  }
  viewerVisible.value = nextVisible
}

onBeforeRouteUpdate((to) => {
  if (!viewerVisible.value && !closingViewerRestoreQuery) return
  const targetQuery = closingViewerRestoreQuery ?? getCurrentSerializedQuery()
  const incomingSig = makeQuerySignature(to.query)
  const targetSig = makeQuerySignature(targetQuery)
  if (incomingSig !== targetSig) {
    clearClosingViewerRestore()
    return { name: 'works', query: targetQuery, replace: true }
  }
  if (!viewerVisible.value) {
    clearClosingViewerRestore()
  }
})
const viewerNavigating = ref(false)

let searchDebounceTimer: ReturnType<typeof setTimeout> | null = null
let listFetchSeq = 0
let lastFetchedQuerySig = ''
let pendingRestoreScrollY: number | null = null

const hasFilters = computed(() => hasAnyWorkFilter(filters))

const allSelected = computed(
  () => items.value.length > 0 && items.value.every((w) => selectedIds.value.includes(w.id)),
)

const sortPreset = ref(`${filters.sort}:${filters.order}`)
const timePreset = ref('')

// 精确还原今天下载 / 近 7 天下载 / 近 30 天发布，不再误判为自定义
function syncPresetsFromFilters() {
  sortPreset.value = `${filters.sort}:${filters.order}`
  const now = new Date()
  const today = getTodayDateString(now)
  const sevenDaysAgo = getTodayDateString(new Date(now.getTime() - 6 * 86400 * 1000))
  const thirtyDaysAgo = getTodayDateString(new Date(now.getTime() - 29 * 86400 * 1000))

  if (
    filters.downloaded_from === today &&
    filters.downloaded_to === today &&
    !filters.published_from &&
    !filters.published_to
  ) {
    timePreset.value = 'downloaded_today'
  } else if (
    filters.downloaded_from === sevenDaysAgo &&
    filters.downloaded_to === today &&
    !filters.published_from &&
    !filters.published_to
  ) {
    timePreset.value = 'downloaded_7d'
  } else if (
    filters.published_from === thirtyDaysAgo &&
    filters.published_to === today &&
    !filters.downloaded_from &&
    !filters.downloaded_to
  ) {
    timePreset.value = 'published_30d'
  } else if (
    filters.downloaded_from ||
    filters.downloaded_to ||
    filters.published_from ||
    filters.published_to
  ) {
    timePreset.value = 'custom'
  } else {
    timePreset.value = ''
  }
}

syncPresetsFromFilters()

const moreFilterCount = computed(() => {
  let n = 0
  if (filters.type) n += 1
  if (filters.published_from || filters.published_to) n += 1
  if (filters.downloaded_from || filters.downloaded_to) n += 1
  return n
})

interface FilterChip {
  key: string
  label: string
}

const activeFilterChips = computed<FilterChip[]>(() => {
  const chips: FilterChip[] = []
  if (filters.subscription_id !== null) {
    const opt = subOptions.value.find((o) => o.id === filters.subscription_id)
    chips.push({
      key: 'subscription_id',
      label: `博主：${opt ? optionLabel(opt) : `#${filters.subscription_id}`}`,
    })
  }
  if (filters.status) {
    chips.push({ key: 'status', label: `状态：${workStatusLabel(filters.status)}` })
  }
  if (filters.type) {
    chips.push({ key: 'type', label: `类型：${workTypeLabel(filters.type)}` })
  }
  if (filters.downloaded_from || filters.downloaded_to) {
    if (timePreset.value === 'downloaded_today') {
      chips.push({ key: 'downloaded', label: '今天下载' })
    } else if (timePreset.value === 'downloaded_7d') {
      chips.push({ key: 'downloaded', label: '近 7 天下载' })
    } else {
      chips.push({
        key: 'downloaded',
        label: `下载日期：${filters.downloaded_from || '不限'} ~ ${filters.downloaded_to || '不限'}`,
      })
    }
  }
  if (filters.published_from || filters.published_to) {
    if (timePreset.value === 'published_30d') {
      chips.push({ key: 'published', label: '近 30 天发布' })
    } else {
      chips.push({
        key: 'published',
        label: `发布日期：${filters.published_from || '不限'} ~ ${filters.published_to || '不限'}`,
      })
    }
  }
  if (filters.run_id !== null) {
    chips.push({ key: 'run_id', label: `任务 #${filters.run_id}` })
  }
  if (filters.q.trim()) {
    chips.push({ key: 'q', label: `搜索：${filters.q.trim()}` })
  }
  return chips
})

function optionLabel(opt: SubscriptionOption): string {
  const name = opt.nickname || '待获取'
  return opt.remark ? `${name}（${opt.remark}）` : name
}

function isSelected(id: number): boolean {
  return selectedIds.value.includes(id)
}

function toggleSelect(id: number) {
  if (selectedIds.value.includes(id)) {
    selectedIds.value = selectedIds.value.filter((x) => x !== id)
  } else {
    selectedIds.value = [...selectedIds.value, id]
  }
}

function toggleSelectAll() {
  if (allSelected.value) {
    selectedIds.value = []
  } else {
    selectedIds.value = items.value.map((w) => w.id)
  }
}

function currentQueryRecord(): Record<string, string> {
  const serialized = serializeWorksFilterToQuery(filters)
  const record: Record<string, string> = {}
  for (const [k, v] of Object.entries(serialized)) {
    if (typeof v === 'string') record[k] = v
  }
  return record
}

async function fetchOptions() {
  try {
    const [opts, settings] = await Promise.all([
      api.getSubscriptionOptions(),
      api.getSettings().catch(() => null),
    ])
    subOptions.value = opts
    if (settings) {
      originalQualityEnabled.value = settings.download.original_quality
    }
  } catch {
    // 忽略
  }
}

// 返回是否成功，并记录已拉取的 query 签名避免重复请求与脆弱布尔标记
async function fetchWorks(preserveSelection = false): Promise<boolean> {
  const seq = ++listFetchSeq
  const querySig = makeQuerySignature(currentQueryRecord())
  loadError.value = null
  if (!preserveSelection) {
    selectedIds.value = []
  }
  try {
    const res = await api.getWorks({
      subscription_id: filters.subscription_id ?? undefined,
      type: filters.type,
      status: filters.status,
      q: filters.q.trim() || undefined,
      published_from: filters.published_from || undefined,
      published_to: filters.published_to || undefined,
      downloaded_from: filters.downloaded_from || undefined,
      downloaded_to: filters.downloaded_to || undefined,
      run_id: filters.run_id ?? undefined,
      sort: filters.sort,
      order: filters.order,
      page: filters.page,
      page_size: filters.page_size,
    })
    if (seq !== listFetchSeq) return false
    lastFetchedQuerySig = querySig
    items.value = res.items
    total.value = res.total
    if (preserveSelection) {
      const validIds = new Set(res.items.map((w) => w.id))
      selectedIds.value = selectedIds.value.filter((id) => validIds.has(id))
    }
    return true
  } catch (err) {
    if (seq !== listFetchSeq) return false
    if (items.value.length === 0) {
      loadError.value = getErrorMessage(err, '加载作品列表失败，请稍后重试。')
    } else {
      notifyError(getErrorMessage(err, '刷新作品列表失败'))
    }
    return false
  } finally {
    if (seq === listFetchSeq) {
      initialLoading.value = false
      if (pendingRestoreScrollY !== null) {
        const targetY = pendingRestoreScrollY
        pendingRestoreScrollY = null
        await nextTick()
        requestAnimationFrame(() => {
          window.scrollTo(0, targetY)
        })
      }
    }
  }
}

function syncUrlOnly() {
  const record = currentQueryRecord()
  saveRouteQuery('works', record)
  const currentRouteSig = makeQuerySignature(route.query as Record<string, unknown>)
  const nextSig = makeQuerySignature(record)
  if (currentRouteSig !== nextSig) {
    void router.replace({ name: 'works', query: record })
  }
}

function syncUrlAndFetch() {
  const record = currentQueryRecord()
  saveRouteQuery('works', record)
  const currentRouteSig = makeQuerySignature(route.query as Record<string, unknown>)
  const nextSig = makeQuerySignature(record)
  if (currentRouteSig === nextSig) {
    void fetchWorks()
  } else {
    void router.replace({ name: 'works', query: record })
  }
}

function applyFilter() {
  filters.page = 1
  syncPresetsFromFilters()
  syncUrlAndFetch()
}

function applyTimePreset(val: string) {
  const today = new Date()
  const todayStr = getTodayDateString(today)
  filters.downloaded_from = ''
  filters.downloaded_to = ''
  filters.published_from = ''
  filters.published_to = ''

  if (val === 'downloaded_today') {
    filters.downloaded_from = todayStr
    filters.downloaded_to = todayStr
  } else if (val === 'downloaded_7d') {
    const start = new Date(today.getTime() - 6 * 86400 * 1000)
    filters.downloaded_from = getTodayDateString(start)
    filters.downloaded_to = todayStr
  } else if (val === 'published_30d') {
    const start = new Date(today.getTime() - 29 * 86400 * 1000)
    filters.published_from = getTodayDateString(start)
    filters.published_to = todayStr
  }
  applyFilter()
}

function syncSortFromPreset() {
  const [sortField, sortOrder] = sortPreset.value.split(':') as [WorkSortField, SortOrder]
  if (sortField) filters.sort = sortField
  if (sortOrder) filters.order = sortOrder
}

function applySortPreset() {
  syncSortFromPreset()
  applyFilter()
}

function removeFilterChip(key: string) {
  if (key === 'subscription_id') filters.subscription_id = null
  else if (key === 'status') filters.status = ''
  else if (key === 'type') filters.type = ''
  else if (key === 'downloaded') {
    filters.downloaded_from = ''
    filters.downloaded_to = ''
  } else if (key === 'published') {
    filters.published_from = ''
    filters.published_to = ''
  } else if (key === 'run_id') filters.run_id = null
  else if (key === 'q') {
    filters.q = ''
    searchInput.value = ''
  }
  applyFilter()
}

function resetFilters() {
  Object.assign(filters, defaultWorksFilter())
  searchInput.value = ''
  syncPresetsFromFilters()
  syncUrlAndFetch()
}

function resetFiltersAndCloseSheet() {
  mobileFilterSheetOpen.value = false
  resetFilters()
}

function applyFiltersAndCloseSheet() {
  mobileFilterSheetOpen.value = false
  applyFilter()
}

function commitSearchNow() {
  if (searchDebounceTimer) {
    clearTimeout(searchDebounceTimer)
    searchDebounceTimer = null
  }
  if (filters.q !== searchInput.value.trim()) {
    filters.q = searchInput.value.trim()
    applyFilter()
  }
}

watch(searchInput, (val) => {
  if (searchDebounceTimer) clearTimeout(searchDebounceTimer)
  searchDebounceTimer = setTimeout(() => {
    const trimmed = val.trim()
    if (filters.q !== trimmed) {
      filters.q = trimmed
      applyFilter()
    }
  }, 300)
})

function handlePageChange(page: number) {
  filters.page = page
  syncUrlAndFetch()
}

watch(
  () => route.query,
  (q) => {
    const parsed = parseWorksFilterFromQuery(q)
    const serialized = serializeWorksFilterToQuery(parsed)
    const record: Record<string, string> = {}
    for (const [k, v] of Object.entries(serialized)) {
      if (typeof v === 'string') record[k] = v
    }
    saveRouteQuery('works', record)
    const nextSig = makeQuerySignature(record)
    // 用已拉取签名精确去重，不依赖脆弱一次性布尔标记
    if (nextSig === lastFetchedQuerySig) {
      return
    }
    Object.assign(filters, parsed)
    searchInput.value = parsed.q
    syncPresetsFromFilters()
    void fetchWorks()
  },
)

// 查看器位置与跨页切换逻辑
const viewerLocalIndex = computed(() => {
  if (viewerWorkId.value === null) return -1
  return items.value.findIndex((w) => w.id === viewerWorkId.value)
})

watch(viewerLocalIndex, (idx) => {
  if (idx >= 0) {
    viewerLastKnownLocalIndex.value = idx
    viewerLastKnownGlobalPos.value = (filters.page - 1) * filters.page_size + idx + 1
  }
})

const viewerGlobalPosition = computed(() => {
  if (viewerLocalIndex.value >= 0) {
    return (filters.page - 1) * filters.page_size + viewerLocalIndex.value + 1
  }
  // 当前作品移出当前筛选列表时保留最近位置
  if (total.value === 0) return 0
  return Math.min(Math.max(1, viewerLastKnownGlobalPos.value), total.value)
})

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / filters.page_size)))

const viewerCanPrev = computed(() => {
  const idx = viewerLocalIndex.value >= 0 ? viewerLocalIndex.value : viewerLastKnownLocalIndex.value
  if (idx > 0 && items.value.length > 0) return true
  return filters.page > 1
})

const viewerCanNext = computed(() => {
  if (viewerLocalIndex.value >= 0) {
    if (viewerLocalIndex.value < items.value.length - 1) return true
    return filters.page < totalPages.value
  }
  // 当前作品已不在列表时，原索引位置的新元素即为“下一个”
  if (viewerLastKnownLocalIndex.value < items.value.length) return true
  return filters.page < totalPages.value
})

function openViewer(workId: number) {
  const idx = items.value.findIndex((w) => w.id === workId)
  if (idx >= 0) {
    viewerLastKnownLocalIndex.value = idx
    viewerLastKnownGlobalPos.value = (filters.page - 1) * filters.page_size + idx + 1
  }
  viewerWorkId.value = workId
  lastViewedWorkId.value = workId
  viewerVisible.value = true
}

async function handleViewerPrev() {
  if (viewerNavigating.value) return
  const idx = viewerLocalIndex.value >= 0 ? viewerLocalIndex.value : viewerLastKnownLocalIndex.value
  if (idx > 0 && items.value[idx - 1]) {
    viewerWorkId.value = items.value[idx - 1]!.id
    lastViewedWorkId.value = viewerWorkId.value
    return
  }
  if (filters.page > 1) {
    viewerNavigating.value = true
    const prevPage = filters.page
    try {
      filters.page -= 1
      const ok = await fetchWorks()
      if (!ok) {
        // 跨页失败回滚页码，停在原作品
        filters.page = prevPage
        return
      }
      syncUrlOnly()
      const last = items.value[items.value.length - 1]
      if (last) {
        viewerWorkId.value = last.id
        lastViewedWorkId.value = last.id
      }
    } finally {
      viewerNavigating.value = false
    }
  }
}

async function handleViewerNext() {
  if (viewerNavigating.value) return
  if (viewerLocalIndex.value >= 0) {
    const nextItem = items.value[viewerLocalIndex.value + 1]
    if (nextItem) {
      viewerWorkId.value = nextItem.id
      lastViewedWorkId.value = nextItem.id
      return
    }
  } else {
    // 当前作品已不在列表：原索引位置现在就是下一个作品
    const nextItem = items.value[viewerLastKnownLocalIndex.value]
    if (nextItem) {
      viewerWorkId.value = nextItem.id
      lastViewedWorkId.value = nextItem.id
      return
    }
  }

  if (filters.page < totalPages.value) {
    viewerNavigating.value = true
    const prevPage = filters.page
    try {
      filters.page += 1
      const ok = await fetchWorks()
      if (!ok) {
        filters.page = prevPage
        return
      }
      syncUrlOnly()
      const first = items.value[0]
      if (first) {
        viewerWorkId.value = first.id
        lastViewedWorkId.value = first.id
      }
    } finally {
      viewerNavigating.value = false
    }
  }
}

async function handleViewerChanged(payload: { action: 'deleted' | 'retried'; workId: number }) {
  const prevIdx =
    viewerLocalIndex.value >= 0 ? viewerLocalIndex.value : viewerLastKnownLocalIndex.value
  const ok = await fetchWorks(true)
  if (!ok) return

  if (payload.action === 'deleted') {
    if (items.value.length === 0 && filters.page > 1) {
      // 删除最后一页唯一作品，安全回退到上一页最后一个
      filters.page -= 1
      const backOk = await fetchWorks(true)
      if (backOk) {
        syncUrlOnly()
        const last = items.value[items.value.length - 1]
        if (last) {
          viewerWorkId.value = last.id
          lastViewedWorkId.value = last.id
          return
        }
      }
    }
    const nextCandidate = items.value[Math.min(prevIdx, items.value.length - 1)]
    if (nextCandidate) {
      viewerWorkId.value = nextCandidate.id
      lastViewedWorkId.value = nextCandidate.id
    } else {
      viewerVisible.value = false
    }
  }
}

watch(viewerVisible, (open) => {
  if (!open && lastViewedWorkId.value !== null) {
    void nextTick(() => {
      const el = document.querySelector(`[data-work-id="${lastViewedWorkId.value}"]`)
      if (el && typeof el.scrollIntoView === 'function') {
        el.scrollIntoView({ block: 'nearest' })
      }
    })
  }
})

async function retrySingle(work: Work) {
  if (work.status === 'completed') {
    const qualityHint = originalQualityEnabled.value
      ? '当前已开启原画开关，将按原画下载，文件会明显变大。'
      : ''
    const ok = await confirmAction({
      title: '重新下载',
      message: `重新下载会重新获取全部文件，新文件完整下好后才替换旧文件。${qualityHint}确定继续吗？`,
      confirmText: '确定重新下载',
    })
    if (!ok) return
  }

  try {
    const res = await api.retryWorks([work.id])
    if (res.succeeded.length > 0) {
      notifySuccess('已加入下载队列')
      await fetchWorks(true)
    } else if (res.failed[0]) {
      notifyError(res.failed[0].message || '提交重试失败')
    }
  } catch (err) {
    notifyError(getErrorMessage(err, '提交重试失败，请稍后重试。'))
  }
}

// 批量下载/重试明确说明对已完成作品和原画开关的影响
async function handleBatchRetry() {
  if (selectedIds.value.length === 0) return
  const selectedWorks = items.value.filter((w) => selectedIds.value.includes(w.id))
  const completedCount = selectedWorks.filter((w) => w.status === 'completed').length

  const parts = [`确定对选中的 ${selectedIds.value.length} 个作品提交下载或重试吗？`]
  if (completedCount > 0) {
    parts.push(`其中 ${completedCount} 个已下载的会重新下载，新文件完整下好后才替换旧文件。`)
  }
  if (originalQualityEnabled.value) {
    parts.push('按原画下载，文件会明显变大。')
  }

  const ok = await confirmAction({
    title: '批量下载 / 重试',
    message: parts.join(' '),
    confirmText: '确定提交',
  })
  if (!ok) return

  batchLoading.value = true
  partialFailures.value = []
  try {
    const res = await api.retryWorks(selectedIds.value)
    if (res.failed.length > 0) {
      partialFailureTitle.value = `已提交 ${res.succeeded.length} 个，以下 ${res.failed.length} 个未能提交：`
      partialFailures.value = res.failed
    } else {
      notifySuccess(`已提交 ${res.succeeded.length} 个作品进入下载队列`)
    }
    await fetchWorks()
  } catch (err) {
    notifyError(getErrorMessage(err, '批量提交失败，请稍后重试。'))
  } finally {
    batchLoading.value = false
  }
}

async function handleBatchDelete() {
  if (selectedIds.value.length === 0) return
  const ok = await confirmDanger({
    title: '批量删除作品',
    message: `确定删除选中的 ${selectedIds.value.length} 个作品吗？删除后将移除本地文件并保留记录，以后不会自动下载。`,
    confirmText: `删除 ${selectedIds.value.length} 个作品`,
  })
  if (!ok) return

  batchLoading.value = true
  partialFailures.value = []
  try {
    const res = await api.deleteWorks(selectedIds.value)
    if (res.failed.length > 0) {
      partialFailureTitle.value = `已删除 ${res.succeeded.length} 个，以下 ${res.failed.length} 个未能删除：`
      partialFailures.value = res.failed
    } else {
      notifySuccess(`已删除 ${res.succeeded.length} 个作品，以后不会自动下载`)
    }
    await fetchWorks()
  } catch (err) {
    notifyError(getErrorMessage(err, '批量删除失败，请稍后重试。'))
  } finally {
    batchLoading.value = false
  }
}

onMounted(() => {
  // 只有筛选条件与离开时一致才恢复滚动位置
  const hasExplicitQuery = Object.keys(route.query).length > 0
  if (!hasExplicitQuery) {
    const saved = getSavedRouteQuery('works')
    if (saved && Object.keys(saved).length > 0) {
      const savedSig = makeQuerySignature(saved)
      const savedY = getSavedScrollPosition('works', savedSig)
      if (savedY > 0) pendingRestoreScrollY = savedY
      void router.replace({ name: 'works', query: saved })
      void fetchOptions()
      return
    }
  }

  const record = currentQueryRecord()
  saveRouteQuery('works', record)
  const currentSig = makeQuerySignature(record)
  const savedY = getSavedScrollPosition('works', currentSig)
  if (savedY > 0) {
    pendingRestoreScrollY = savedY
  }
  void fetchOptions()
  void fetchWorks()
})

onUnmounted(() => {
  if (searchDebounceTimer) clearTimeout(searchDebounceTimer)
})
</script>

<style scoped>
.works-page.has-batch-bar {
  padding-bottom: 84px;
}

.filter-sticky {
  position: sticky;
  top: 0;
  z-index: 15;
  background: var(--app-bg);
  padding: 10px 0 12px;
  margin-bottom: 10px;
}

@supports (backdrop-filter: blur(12px)) {
  .filter-sticky {
    background: color-mix(in srgb, var(--app-bg) 82%, transparent);
    backdrop-filter: blur(14px);
    -webkit-backdrop-filter: blur(14px);
  }
}

.mobile-filter-bar {
  display: none;
}

.desktop-filter-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.filter-select-sub {
  width: 168px;
}

.filter-select-sm {
  width: 122px;
}

.filter-select-sort {
  width: 126px;
}

.filter-search-input {
  margin-left: auto;
  width: 220px;
}

.filter-chips {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}

.more-popover,
.mobile-filter-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.more-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.more-label {
  font-size: 12px;
  color: var(--app-text-muted);
}

.date-pair {
  display: flex;
  align-items: center;
  gap: 6px;
}

.partial-alert {
  margin-bottom: 12px;
}

.failure-list {
  margin: 6px 0 0;
  padding-left: 18px;
  font-size: 12px;
}

/* 响应式列数：≥1600 6列，1280-1599 5列，1024-1279 4列，768-1023 3列，手机 2列 */
/* 上轮修复：align-items: start，无按钮的卡片底部不再预留按钮空白 */
.works-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 16px;
  align-items: start;
}

@media (max-width: 1599px) {
  .works-grid {
    grid-template-columns: repeat(5, minmax(0, 1fr));
  }
}

@media (max-width: 1279px) {
  .works-grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}

@media (max-width: 1023px) {
  .works-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

.work-card {
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-panel);
  overflow: hidden;
  background: var(--app-surface);
  box-shadow: var(--app-panel-shadow);
  display: flex;
  flex-direction: column;
  transition: border-color var(--app-transition), transform var(--app-transition);
}

.work-card:hover {
  border-color: var(--app-input-border);
  transform: translateY(-2px);
}

.work-card.selected,
.work-card.viewer-focused {
  border-color: var(--app-text);
}

/* 3:4 竖版封面 + 14px 圆角 */
.card-cover-wrap {
  position: relative;
  aspect-ratio: 3 / 4;
  background: var(--app-surface-muted);
  overflow: hidden;
  border-radius: var(--app-radius-cover);
  margin: 8px 8px 0;
}

.select-overlay {
  position: absolute;
  top: 6px;
  left: 6px;
  z-index: 3;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.92);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  line-height: 1;
  cursor: pointer;
  opacity: 0;
  transition: opacity var(--app-transition);
}

.select-overlay :deep(.el-checkbox) {
  height: auto;
  margin: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.select-overlay :deep(.el-checkbox__input) {
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.select-overlay :deep(.el-checkbox__inner) {
  width: 16px;
  height: 16px;
  border-radius: 50%;
}

html.dark .select-overlay {
  background: rgba(27, 27, 29, 0.9);
}

.work-card:hover .select-overlay,
.select-overlay.visible,
.select-overlay:focus-within {
  opacity: 1;
}

.cover-btn {
  display: block;
  width: 100%;
  height: 100%;
  padding: 0;
  border: 0;
  background: transparent;
  cursor: pointer;
  position: absolute;
  inset: 0;
}

.cover-btn img {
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
  font-size: 13px;
}

.status-pill {
  position: absolute;
  top: 8px;
  right: 8px;
  padding: 3px 9px;
  border-radius: 9999px;
  font-size: 11px;
  font-weight: 600;
  color: #fff;
}

.status-failed {
  background: rgba(200, 30, 30, 0.92);
}

.status-pending {
  background: rgba(26, 26, 28, 0.84);
}

.status-downloading {
  background: rgba(31, 85, 208, 0.92);
}

.status-deleted {
  background: rgba(168, 75, 8, 0.92);
}

.badge-left,
.badge-right {
  position: absolute;
  bottom: 8px;
  padding: 2px 8px;
  border-radius: 9999px;
  background: rgba(17, 17, 18, 0.74);
  color: #f1f1ef;
  font-size: 11px;
  line-height: 1.4;
}

.badge-left {
  left: 8px;
}

.badge-right {
  right: 8px;
}

.card-body {
  padding: 10px 12px 12px;
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.title-btn {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--app-text);
  font-size: 13px;
  font-weight: 500;
  line-height: 1.4;
  text-align: left;
  cursor: pointer;
  width: 100%;
  min-height: 36px;
}

.title-btn:hover {
  text-decoration: underline;
}

.card-meta {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  color: var(--app-text-muted);
}

.card-quick-action {
  padding-top: 6px;
}

.pagination-wrap {
  margin-top: 22px;
  display: flex;
  justify-content: center;
}

/* 悬浮条内按钮样式 */
.batch-left {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 13px;
  white-space: nowrap;
}

.batch-right {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.float-link-btn {
  border: 0;
  background: transparent;
  color: #c2c2c7;
  font-size: 12px;
  cursor: pointer;
  text-decoration: underline;
  padding: 4px;
}

.float-link-btn:hover {
  color: #ffffff;
}

.float-pill-btn {
  height: 32px;
  padding: 0 14px;
  border-radius: 9999px;
  border: 1px solid rgba(255, 255, 255, 0.16);
  background: rgba(255, 255, 255, 0.08);
  color: #f1f1ef;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color var(--app-transition);
}

.float-pill-btn:hover:not(:disabled) {
  background: rgba(255, 255, 255, 0.18);
}

.float-pill-btn.primary {
  background: #f1f1ef;
  border-color: #f1f1ef;
  color: #1a1a1c;
  font-weight: 600;
}

.float-pill-btn.danger {
  background: rgba(255, 123, 123, 0.18);
  border-color: rgba(255, 123, 123, 0.4);
  color: #ff9c9c;
}

.skeleton-line {
  height: 13px;
  border-radius: 9999px;
  background: var(--app-surface-muted);
}

.skeleton-line.short {
  width: 60%;
  height: 11px;
}

@media (max-width: 767px) {
  .works-page.has-batch-bar {
    padding-bottom: 130px;
  }

  .filter-sticky {
    top: var(--app-mobile-header-height);
    padding: 8px 0 10px;
  }

  .desktop-filter-bar {
    display: none;
  }

  .mobile-filter-bar {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .mobile-search-input {
    flex: 1;
  }

  .works-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
  }

  .card-cover-wrap {
    margin: 6px 6px 0;
  }

  .select-overlay {
    top: 0;
    left: 0;
    width: 44px;
    height: 44px;
    border-radius: 0;
    background: transparent !important;
    opacity: 1;
  }

  .select-overlay :deep(.el-checkbox) {
    width: 28px;
    height: 28px;
    border-radius: 50%;
    background: rgba(255, 255, 255, 0.92);
    box-shadow: 0 1px 4px rgba(0, 0, 0, 0.14);
  }

  html.dark .select-overlay :deep(.el-checkbox) {
    background: rgba(27, 27, 29, 0.9);
  }
}
</style>
