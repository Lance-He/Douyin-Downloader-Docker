<template>
  <div class="subscriptions-page">
    <div class="page-header">
      <div class="page-header-main">
        <h1 class="page-title">博主订阅</h1>
        <p class="page-summary num-tabular">
          共 {{ total }} 位博主 · 已启用 {{ enabledCount }} 位
        </p>
      </div>
      <div class="page-actions">
        <el-button type="primary" @click="openDrawer('add')">添加博主</el-button>

        <el-button
          v-if="isMobile"
          class="touch-target"
          aria-label="更多操作"
          @click="headerMoreSheetOpen = true"
        >
          <el-icon><MoreFilled /></el-icon>
        </el-button>

        <el-dropdown v-else trigger="click" @command="handleHeaderCommand">
          <el-button aria-label="更多操作">
            <el-icon><MoreFilled /></el-icon>
          </el-button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="run_all">全部立即下载</el-dropdown-item>
              <el-dropdown-item command="import" divided>导入订阅清单</el-dropdown-item>
              <el-dropdown-item command="export">导出订阅清单 (CSV)</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
    </div>

    <!-- 胶囊筛选栏 -->
    <section class="panel filter-panel" aria-label="筛选订阅">
      <div class="filter-bar">
        <el-input
          v-model="searchInput"
          placeholder="搜索昵称或备注"
          clearable
          aria-label="搜索昵称或备注"
          class="filter-search"
          @keydown.enter.prevent="commitSearchNow"
          @clear="commitSearchNow"
        />

        <el-select
          v-model="filters.enabled"
          placeholder="全部状态"
          aria-label="按启用状态筛选"
          class="filter-select-sm"
          @change="applySearch"
        >
          <el-option label="全部状态" value="" />
          <el-option label="已启用" :value="true" />
          <el-option label="已停用" :value="false" />
        </el-select>

        <el-select
          v-model="sortPreset"
          aria-label="排序方式"
          class="filter-select-md"
          @change="applySortPreset"
        >
          <el-option label="最新添加" value="created_at:desc" />
          <el-option label="最早添加" value="created_at:asc" />
          <el-option label="按昵称 A–Z" value="nickname:asc" />
          <el-option label="最近检查" value="last_checked_at:desc" />
        </el-select>
      </div>
    </section>

    <!-- 列表区 -->
    <section class="panel list-panel" aria-label="订阅列表">
      <StateView
        :loading="initialLoading"
        :error="loadError"
        error-title="加载订阅列表失败"
        :empty="items.length === 0"
        :empty-title="hasFilters ? '没有匹配的博主' : '还没有订阅任何博主'"
        :empty-description="
          hasFilters
            ? '试试更换关键词或清除筛选条件。'
            : '点击右上角“添加博主”，粘贴主页链接或导入清单即可开始。'
        "
        @retry="fetchList"
      >
        <template #action>
          <el-button v-if="hasFilters" type="primary" @click="resetFilters">
            清除筛选
          </el-button>
          <el-button v-else type="primary" @click="openDrawer('add')">添加博主</el-button>
        </template>

        <!-- 桌面端表格（1024px 下全部列和操作完全可见） -->
        <div class="desktop-table">
          <el-table :data="items" style="width: 100%" row-key="id">
            <el-table-column label="博主" min-width="220">
              <template #default="{ row }">
                <div class="author-cell">
                  <div class="avatar-box">
                    <img
                      v-if="row.avatar_url"
                      :src="row.avatar_url"
                      :alt="row.nickname || '博主头像'"
                    />
                    <span v-else>{{ avatarInitial(row.nickname) }}</span>
                  </div>
                  <div class="author-info">
                    <div class="author-name-row">
                      <a
                        :href="row.url"
                        target="_blank"
                        rel="noopener noreferrer"
                        class="author-name truncate-1"
                      >
                        {{ row.nickname || '待获取' }}
                      </a>
                      <MetaPill
                        v-if="row.state !== 'synced'"
                        :tone="row.state === 'backfilling' ? 'warning' : 'neutral'"
                      >
                        {{ subscriptionStateLabel(row.state) }}
                      </MetaPill>
                    </div>
                    <div v-if="row.remark" class="muted-text truncate-1">{{ row.remark }}</div>
                    <div v-if="row.last_error" class="error-inline truncate-1" :title="row.last_error">
                      {{ row.last_error }}
                    </div>
                  </div>
                </div>
              </template>
            </el-table-column>

            <el-table-column label="已下载 / 主页" width="210">
              <template #default="{ row }">
                <div class="counts-cell num-tabular">
                  <span>已下载 {{ row.counts.completed }}</span>
                  <template v-if="row.remote_count !== null">
                    <span class="muted-text"> · 主页 {{ row.remote_count }}</span>
                    <el-tooltip
                      v-if="row.counts.completed > row.remote_count"
                      content="主页作品数取自抖音主页，博主删除或隐藏作品后可能小于本地已下载数"
                      placement="top"
                    >
                      <span class="info-mark" aria-label="数量说明">?</span>
                    </el-tooltip>
                  </template>
                </div>
                <div class="meta-pills-row">
                  <MetaPill>{{ formatBytes(row.size_bytes) }}</MetaPill>
                  <MetaPill v-if="row.counts.pending > 0">待下载 {{ row.counts.pending }}</MetaPill>
                  <MetaPill v-if="row.counts.failed > 0" tone="danger">
                    失败 {{ row.counts.failed }}
                  </MetaPill>
                </div>
              </template>
            </el-table-column>

            <el-table-column label="最近检查" width="106">
              <template #default="{ row }">
                <span class="muted-text num-tabular" :title="formatDateTime(row.last_checked_at)">
                  {{ formatRelativeTime(row.last_checked_at) }}
                </span>
              </template>
            </el-table-column>

            <el-table-column label="启用" width="68" align="center">
              <template #default="{ row }">
                <el-switch
                  :model-value="row.enabled"
                  :loading="togglingId === row.id"
                  :aria-label="`切换 ${row.nickname || '博主'} 启用状态`"
                  @change="(val: string | number | boolean) => handleToggleEnabled(row as Subscription, Boolean(val))"
                />
              </template>
            </el-table-column>

            <el-table-column label="操作" width="112" align="right">
              <template #default="{ row }">
                <div class="row-actions">
                  <el-button link type="primary" @click="goToWorks(row.id)">作品</el-button>
                  <el-dropdown
                    trigger="click"
                    @command="(cmd: string) => handleRowCommand(cmd, row as Subscription)"
                  >
                    <el-button
                      link
                      class="row-more-btn"
                      :aria-label="`${row.nickname || '博主'} 更多操作`"
                    >
                      <el-icon><MoreFilled /></el-icon>
                    </el-button>
                    <template #dropdown>
                      <el-dropdown-menu>
                        <el-dropdown-item command="run">单独运行</el-dropdown-item>
                        <el-dropdown-item command="remark">编辑备注</el-dropdown-item>
                        <el-dropdown-item command="delete" divided>
                          <span class="danger-text">删除订阅</span>
                        </el-dropdown-item>
                      </el-dropdown-menu>
                    </template>
                  </el-dropdown>
                </div>
              </template>
            </el-table-column>
          </el-table>
        </div>

        <!-- 手机端卡片 -->
        <div class="mobile-cards">
          <article
            v-for="row in items"
            :key="row.id"
            class="sub-card"
            @click="goToWorks(row.id)"
          >
            <div class="sub-card-top">
              <div class="author-cell">
                <div class="avatar-box">
                  <img
                    v-if="row.avatar_url"
                    :src="row.avatar_url"
                    :alt="row.nickname || '博主头像'"
                  />
                  <span v-else>{{ avatarInitial(row.nickname) }}</span>
                </div>
                <div class="author-info">
                  <div class="author-name-row">
                    <span class="author-name truncate-1">{{ row.nickname || '待获取' }}</span>
                    <MetaPill
                      v-if="row.state !== 'synced'"
                      :tone="row.state === 'backfilling' ? 'warning' : 'neutral'"
                    >
                      {{ subscriptionStateLabel(row.state) }}
                    </MetaPill>
                  </div>
                  <div v-if="row.remark" class="muted-text truncate-1">{{ row.remark }}</div>
                </div>
              </div>

              <div class="sub-card-controls" @click.stop>
                <el-switch
                  :model-value="row.enabled"
                  :loading="togglingId === row.id"
                  :aria-label="`切换 ${row.nickname || '博主'} 启用状态`"
                  @change="(val: string | number | boolean) => handleToggleEnabled(row, Boolean(val))"
                />
                <button
                  type="button"
                  class="icon-action-btn touch-target"
                  :aria-label="`${row.nickname || '博主'} 更多操作`"
                  @click="openMobileRowSheet(row)"
                >
                  <el-icon><MoreFilled /></el-icon>
                </button>
              </div>
            </div>

            <div v-if="row.last_error" class="error-inline">{{ row.last_error }}</div>

            <div class="meta-pills-row">
              <MetaPill>
                已下载 {{ row.counts.completed }}
                <template v-if="row.remote_count !== null"> · 主页 {{ row.remote_count }}</template>
              </MetaPill>
              <MetaPill>{{ formatBytes(row.size_bytes) }}</MetaPill>
              <MetaPill v-if="row.counts.pending > 0">待下载 {{ row.counts.pending }}</MetaPill>
              <MetaPill v-if="row.counts.failed > 0" tone="danger">
                失败 {{ row.counts.failed }}
              </MetaPill>
            </div>
          </article>
        </div>

        <div v-if="total > filters.page_size" class="pagination-wrap">
          <el-pagination
            v-model:current-page="filters.page"
            :page-size="filters.page_size"
            :total="total"
            layout="total, prev, pager, next"
            @current-change="fetchList"
          />
        </div>
      </StateView>
    </section>

    <ImportSubscriptionsDrawer
      v-model="drawerVisible"
      :mode="drawerMode"
      @imported="fetchList"
    />

    <AppDialog v-model="editVisible" title="编辑备注" :dirty="editDirty">
      <el-form label-position="top" @submit.prevent="submitEditRemark">
        <el-form-item label="博主">
          <el-input :model-value="editingSub?.nickname || '待获取'" disabled />
        </el-form-item>
        <el-form-item label="备注">
          <el-input
            v-model="editRemark"
            maxlength="100"
            show-word-limit
            placeholder="可填写便于辨认的备注名"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="editSubmitting" @click="submitEditRemark">
          保存
        </el-button>
      </template>
    </AppDialog>

    <AppDialog v-model="deleteVisible" title="删除订阅">
      <p class="delete-prompt">
        确定要删除博主「<strong>{{ deletingSub?.nickname || '待获取' }}</strong>」的订阅吗？
      </p>
      <p class="muted-text delete-note">
        默认保留已下载的本地文件和作品记录；若勾选下方选项，将同时清除本地文件且无法恢复。
      </p>
      <el-checkbox v-model="deleteWithFiles">
        同时删除已下载的文件和作品记录（{{ formatBytes(deletingSub?.size_bytes ?? 0) }}）
      </el-checkbox>
      <template #footer>
        <el-button @click="deleteVisible = false">取消</el-button>
        <el-button type="danger" :loading="deleteSubmitting" @click="confirmDelete">
          {{ deleteButtonText }}
        </el-button>
      </template>
    </AppDialog>

    <AppBottomSheet v-model="headerMoreSheetOpen" title="更多操作">
      <div class="sheet-menu">
        <button type="button" class="sheet-menu-item touch-target" @click="handleHeaderCommand('run_all')">
          全部立即下载
        </button>
        <button type="button" class="sheet-menu-item touch-target" @click="handleHeaderCommand('import')">
          导入订阅清单
        </button>
        <button type="button" class="sheet-menu-item touch-target" @click="handleHeaderCommand('export')">
          导出订阅清单 (CSV)
        </button>
      </div>
    </AppBottomSheet>

    <AppBottomSheet
      v-model="rowSheetOpen"
      :title="activeRowSub?.nickname || '博主操作'"
    >
      <div v-if="activeRowSub" class="sheet-menu">
        <button type="button" class="sheet-menu-item touch-target" @click="runMobileRowAction('works')">
          查看作品
        </button>
        <button type="button" class="sheet-menu-item touch-target" @click="runMobileRowAction('run')">
          单独运行
        </button>
        <button type="button" class="sheet-menu-item touch-target" @click="runMobileRowAction('remark')">
          编辑备注
        </button>
        <a
          :href="activeRowSub.url"
          target="_blank"
          rel="noopener noreferrer"
          class="sheet-menu-item touch-target"
          @click="rowSheetOpen = false"
        >
          打开抖音主页 ↗
        </a>
        <button
          type="button"
          class="sheet-menu-item touch-target danger-text"
          @click="runMobileRowAction('delete')"
        >
          删除订阅
        </button>
      </div>
    </AppBottomSheet>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { MoreFilled } from '@element-plus/icons-vue'
import { api } from '@/api/endpoints'
import { getErrorMessage } from '@/api/client'
import type { Subscription } from '@/api/types'
import {
  getSavedRouteQuery,
  getSavedScrollPosition,
  makeQuerySignature,
  saveRouteQuery,
} from '@/state/appState'
import {
  formatBytes,
  formatDateTime,
  formatRelativeTime,
  subscriptionStateLabel,
} from '@/utils/format'
import { confirmAction } from '@/utils/confirm'
import { notifyAction, notifyError, notifySuccess } from '@/utils/feedback'
import { useIsMobile } from '@/utils/viewport'
import StateView from '@/components/StateView.vue'
import AppDialog from '@/components/AppDialog.vue'
import AppBottomSheet from '@/components/AppBottomSheet.vue'
import ImportSubscriptionsDrawer from '@/components/ImportSubscriptionsDrawer.vue'
import MetaPill from '@/components/leibox/MetaPill.vue'

const router = useRouter()
const isMobile = useIsMobile()

const filters = reactive<{
  q: string
  enabled: boolean | ''
  sort: 'created_at' | 'nickname' | 'last_checked_at'
  order: 'asc' | 'desc'
  page: number
  page_size: number
}>({
  q: '',
  enabled: '',
  sort: 'created_at',
  order: 'desc',
  page: 1,
  page_size: 20,
})

const searchInput = ref('')
const sortPreset = ref('created_at:desc')
let searchTimer: ReturnType<typeof setTimeout> | null = null
// 递增序列号防过期响应覆盖新搜索结果
let listFetchSeq = 0
let pendingRestoreScrollY: number | null = null

const items = ref<Subscription[]>([])
const total = ref(0)
const initialLoading = ref(true)
const loadError = ref<string | null>(null)
const togglingId = ref<number | null>(null)

const drawerVisible = ref(false)
const drawerMode = ref<'add' | 'import'>('add')
const headerMoreSheetOpen = ref(false)

const rowSheetOpen = ref(false)
const activeRowSub = ref<Subscription | null>(null)

const editVisible = ref(false)
const editingSub = ref<Subscription | null>(null)
const editRemark = ref('')
const editSubmitting = ref(false)
const editDirty = computed(
  () => editVisible.value && editRemark.value.trim() !== (editingSub.value?.remark || ''),
)

const deleteVisible = ref(false)
const deletingSub = ref<Subscription | null>(null)
const deleteWithFiles = ref(false)
const deleteSubmitting = ref(false)

const enabledCount = computed(() => items.value.filter((s) => s.enabled).length)
const hasFilters = computed(() => Boolean(filters.q.trim() || filters.enabled !== ''))

const deleteButtonText = computed(() => {
  if (!deleteWithFiles.value) return '删除订阅'
  const size = deletingSub.value?.size_bytes ?? 0
  return size > 0 ? `删除订阅和 ${formatBytes(size)} 文件` : '删除订阅和文件'
})

function avatarInitial(nickname: string | null): string {
  if (!nickname) return '待'
  return nickname.trim().slice(0, 1) || '博'
}

function currentFilterRecord(): Record<string, string> {
  return {
    q: filters.q,
    enabled: filters.enabled === '' ? '' : String(filters.enabled),
    sort: filters.sort,
    order: filters.order,
  }
}

function persistFilterMemory() {
  saveRouteQuery('subscriptions', currentFilterRecord())
}

async function fetchList() {
  const seq = ++listFetchSeq
  loadError.value = null
  try {
    const res = await api.getSubscriptions({
      q: filters.q.trim() || undefined,
      enabled: filters.enabled,
      sort: filters.sort,
      order: filters.order,
      page: filters.page,
      page_size: filters.page_size,
    })
    if (seq !== listFetchSeq) return
    items.value = res.items
    total.value = res.total
  } catch (err) {
    if (seq !== listFetchSeq) return
    if (items.value.length === 0) {
      loadError.value = getErrorMessage(err, '加载订阅列表失败，请稍后重试。')
    } else {
      notifyError(getErrorMessage(err, '刷新订阅列表失败'))
    }
  } finally {
    if (seq === listFetchSeq) {
      initialLoading.value = false
      if (pendingRestoreScrollY !== null) {
        const y = pendingRestoreScrollY
        pendingRestoreScrollY = null
        await nextTick()
        requestAnimationFrame(() => window.scrollTo(0, y))
      }
    }
  }
}

function applySearch() {
  filters.page = 1
  persistFilterMemory()
  void fetchList()
}

function applySortPreset() {
  const [sort, order] = sortPreset.value.split(':') as [
    'created_at' | 'nickname' | 'last_checked_at',
    'asc' | 'desc',
  ]
  if (sort) filters.sort = sort
  if (order) filters.order = order
  applySearch()
}

function commitSearchNow() {
  if (searchTimer) {
    clearTimeout(searchTimer)
    searchTimer = null
  }
  if (filters.q !== searchInput.value.trim()) {
    filters.q = searchInput.value.trim()
    applySearch()
  }
}

watch(searchInput, (val) => {
  if (searchTimer) clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    const trimmed = val.trim()
    if (filters.q !== trimmed) {
      filters.q = trimmed
      applySearch()
    }
  }, 300)
})

function resetFilters() {
  filters.q = ''
  searchInput.value = ''
  filters.enabled = ''
  filters.sort = 'created_at'
  filters.order = 'desc'
  sortPreset.value = 'created_at:desc'
  applySearch()
}

function openDrawer(mode: 'add' | 'import') {
  drawerMode.value = mode
  drawerVisible.value = true
}

function triggerExport() {
  const a = document.createElement('a')
  a.href = api.exportSubscriptionsUrl()
  a.download = ''
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  notifySuccess('已开始导出订阅清单')
}

async function handleRunAll() {
  const ok = await confirmAction({
    title: '全部立即下载',
    message: '将立即检查全部已启用的订阅博主并下载新作品。确定开始吗？',
    confirmText: '开始下载',
  })
  if (!ok) return

  try {
    const run = await api.createRun()
    notifySuccess(`已启动下载任务 #${run.id}`)
    await router.push({ name: 'runs', query: { id: String(run.id) } })
  } catch (err) {
    notifyError(getErrorMessage(err, '启动下载任务失败，请稍后重试。'))
  }
}

function handleHeaderCommand(command: string) {
  headerMoreSheetOpen.value = false
  if (command === 'run_all') void handleRunAll()
  else if (command === 'import') openDrawer('import')
  else if (command === 'export') triggerExport()
}

async function handleToggleEnabled(sub: Subscription, enabled: boolean) {
  togglingId.value = sub.id
  try {
    const updated = await api.updateSubscription(sub.id, { enabled })
    const idx = items.value.findIndex((i) => i.id === sub.id)
    if (idx !== -1) items.value[idx] = updated

    if (!enabled) {
      notifyAction({
        message: `已停用「${sub.nickname || '该博主'}」`,
        actionText: '撤销',
        duration: 5000,
        type: 'info',
        onAction: () => {
          void handleToggleEnabled(updated, true)
        },
      })
    } else {
      notifySuccess('已启用该订阅')
    }
  } catch (err) {
    notifyError(getErrorMessage(err, '更新订阅状态失败，请稍后重试。'))
  } finally {
    togglingId.value = null
  }
}

async function handleRunSingle(sub: Subscription) {
  try {
    const run = await api.createRun([sub.id])
    notifyAction({
      message: `已为「${sub.nickname || '该博主'}」创建任务 #${run.id}`,
      actionText: '查看任务',
      duration: 5000,
      type: 'success',
      onAction: () => {
        void router.push({ name: 'runs', query: { id: String(run.id) } })
      },
    })
  } catch (err) {
    notifyError(getErrorMessage(err, '启动下载任务失败，请稍后重试。'))
  }
}

function goToWorks(subscriptionId: number) {
  void router.push({ name: 'works', query: { subscription_id: String(subscriptionId) } })
}

function handleRowCommand(cmd: string, sub: Subscription) {
  if (cmd === 'run') void handleRunSingle(sub)
  else if (cmd === 'remark') openEditDialog(sub)
  else if (cmd === 'delete') openDeleteDialog(sub)
}

function openMobileRowSheet(sub: Subscription) {
  activeRowSub.value = sub
  rowSheetOpen.value = true
}

function runMobileRowAction(action: 'works' | 'run' | 'remark' | 'delete') {
  const sub = activeRowSub.value
  rowSheetOpen.value = false
  if (!sub) return
  if (action === 'works') goToWorks(sub.id)
  else if (action === 'run') void handleRunSingle(sub)
  else if (action === 'remark') openEditDialog(sub)
  else if (action === 'delete') openDeleteDialog(sub)
}

function openEditDialog(sub: Subscription) {
  editingSub.value = sub
  editRemark.value = sub.remark || ''
  editVisible.value = true
}

async function submitEditRemark() {
  if (!editingSub.value) return
  editSubmitting.value = true
  try {
    const updated = await api.updateSubscription(editingSub.value.id, {
      remark: editRemark.value.trim(),
    })
    const idx = items.value.findIndex((i) => i.id === updated.id)
    if (idx !== -1) items.value[idx] = updated
    editVisible.value = false
    notifySuccess('备注已保存')
  } catch (err) {
    notifyError(getErrorMessage(err, '保存备注失败，请稍后重试。'))
  } finally {
    editSubmitting.value = false
  }
}

function openDeleteDialog(sub: Subscription) {
  deletingSub.value = sub
  deleteWithFiles.value = false
  deleteVisible.value = true
}

async function confirmDelete() {
  if (!deletingSub.value) return
  deleteSubmitting.value = true
  try {
    await api.deleteSubscription(deletingSub.value.id, deleteWithFiles.value)
    deleteVisible.value = false
    notifySuccess(deleteWithFiles.value ? '已删除订阅及相关文件' : '已删除订阅（保留本地文件）')
    await fetchList()
  } catch (err) {
    notifyError(getErrorMessage(err, '删除订阅失败，请稍后重试。'))
  } finally {
    deleteSubmitting.value = false
  }
}

onMounted(() => {
  const saved = getSavedRouteQuery('subscriptions')
  if (saved) {
    if (saved.q) {
      filters.q = saved.q
      searchInput.value = saved.q
    }
    if (saved.enabled === 'true') filters.enabled = true
    else if (saved.enabled === 'false') filters.enabled = false
    if (
      saved.sort === 'created_at' ||
      saved.sort === 'nickname' ||
      saved.sort === 'last_checked_at'
    ) {
      filters.sort = saved.sort
    }
    if (saved.order === 'asc' || saved.order === 'desc') {
      filters.order = saved.order
    }
    sortPreset.value = `${filters.sort}:${filters.order}`
  }

  // 仅筛选签名一致时恢复滚动位置
  const sig = makeQuerySignature({})
  const savedY = getSavedScrollPosition('subscriptions', sig)
  if (savedY > 0) pendingRestoreScrollY = savedY
  void fetchList()
})

onUnmounted(() => {
  if (searchTimer) clearTimeout(searchTimer)
})
</script>

<style scoped>
.filter-panel {
  margin-bottom: 16px;
  padding: 12px 16px;
}

.filter-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.filter-search {
  flex: 1 1 220px;
  min-width: 180px;
}

.filter-select-sm {
  width: 120px;
}

.filter-select-md {
  width: 136px;
}

.list-panel {
  padding: 0;
  overflow: hidden;
}

.author-cell {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.avatar-box {
  width: 38px;
  height: 38px;
  border-radius: 50%;
  background: var(--app-surface-muted);
  border: 1px solid var(--app-border);
  overflow: hidden;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 14px;
  font-weight: 600;
  color: var(--app-text-secondary);
}

.avatar-box img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.author-info {
  min-width: 0;
  flex: 1;
}

.author-name-row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.author-name {
  font-weight: 600;
  color: var(--app-text);
  max-width: 220px;
}

.error-inline {
  margin-top: 2px;
  font-size: 12px;
  color: var(--app-danger-text);
}

.counts-cell {
  font-size: 13px;
  display: flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}

.info-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  border: 1px solid var(--app-input-border);
  font-size: 11px;
  color: var(--app-text-muted);
  cursor: help;
}

.meta-pills-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
  margin-top: 4px;
}

.row-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
}

.row-more-btn {
  padding: 4px 6px;
}

.mobile-cards {
  display: none;
}

.pagination-wrap {
  padding: 14px 16px;
  display: flex;
  justify-content: flex-end;
  border-top: 1px solid var(--app-border);
}

.delete-prompt {
  margin: 0 0 8px;
  font-size: 14px;
}

.delete-note {
  margin: 0 0 14px;
  line-height: 1.6;
}

.sheet-menu {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.sheet-menu-item {
  width: 100%;
  text-align: left;
  padding: 12px 12px;
  border: 0;
  border-radius: 14px;
  background: transparent;
  color: var(--app-text);
  font-size: 15px;
  cursor: pointer;
  text-decoration: none;
  display: flex;
  align-items: center;
}

.sheet-menu-item:hover {
  background: var(--app-surface-muted);
  text-decoration: none;
}

.sheet-menu-item.danger-text {
  color: var(--app-danger-text);
}

@media (max-width: 767px) {
  .filter-panel {
    padding: 12px;
  }

  .filter-search {
    flex: 1 1 100%;
    min-width: 0;
  }

  .filter-select-sm,
  .filter-select-md {
    flex: 1 1 calc(50% - 6px);
    min-width: 0;
    width: auto;
  }

  .list-panel {
    background: transparent;
    border: 0;
    box-shadow: none;
  }

  .desktop-table {
    display: none;
  }

  .mobile-cards {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  .sub-card {
    background: var(--app-surface);
    border: 1px solid var(--app-border);
    border-radius: var(--app-radius-panel);
    box-shadow: var(--app-panel-shadow);
    padding: 14px;
    display: flex;
    flex-direction: column;
    gap: 8px;
    cursor: pointer;
  }

  .sub-card-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }

  .sub-card-controls {
    display: flex;
    align-items: center;
    gap: 4px;
    flex-shrink: 0;
  }

  .icon-action-btn {
    border: 0;
    background: transparent;
    color: var(--app-text-secondary);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    border-radius: 9999px;
    cursor: pointer;
  }
}
</style>
