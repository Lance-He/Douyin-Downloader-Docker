<template>
  <div class="settings-page">
    <div class="page-header">
      <div class="page-header-main">
        <h1 class="page-title">系统设置</h1>
      </div>
    </div>

    <StateView
      :loading="initialLoading"
      :error="loadError"
      error-title="加载系统设置失败"
      @retry="loadAll"
    >
      <div class="settings-layout">
        <!-- 电脑左侧 / 手机顶部：统一使用 SegmentedPill（参照 LeiBox glass-tab-menu） -->
        <nav class="settings-tabs-nav" aria-label="设置分组">
          <SegmentedPill
            :model-value="activeTab"
            :items="tabItems"
            :vertical="!isNarrowSettings"
            :block="isNarrowSettings"
            role="tablist"
            aria-label="设置分组"
            @change="(val) => switchTab(val as SettingsTab)"
          />
        </nav>

        <!-- 右侧内容区（最宽 720px） -->
        <div class="settings-content">
          <!-- 1. 定时下载 -->
          <section
            v-show="activeTab === 'schedule'"
            class="panel settings-card"
            aria-label="定时下载设置"
          >
            <div class="panel-header">
              <h2 class="panel-title">定时下载</h2>
              <MetaPill v-if="scheduleDirty" tone="warning">未保存</MetaPill>
            </div>

            <el-form label-position="top" @submit.prevent="saveScheduleGroup">
              <el-form-item label="自动定时下载">
                <div class="switch-row">
                  <el-switch
                    v-model="scheduleDraft.enabled"
                    aria-label="开启或关闭定时下载"
                  />
                  <span class="secondary-text">
                    {{ scheduleDraft.enabled ? '已开启' : '已关闭' }}
                  </span>
                </div>
              </el-form-item>

              <el-alert
                type="info"
                show-icon
                :closable="false"
                class="inline-alert"
                title="时段只决定任务何时开始，开始后会一直下载到全部完成，不会因时段结束而中断。"
              />

              <div class="time-grid">
                <el-form-item label="开始时间" :error="scheduleErrors.window">
                  <TimePickerInput
                    v-model="scheduleDraft.window_start"
                    aria-label="开始时间"
                  />
                </el-form-item>

                <el-form-item label="结束时间">
                  <TimePickerInput
                    v-model="scheduleDraft.window_end"
                    aria-label="结束时间"
                  />
                </el-form-item>
              </div>

              <p v-if="scheduleCheck.isOvernight" class="overnight-tip">
                当前时段跨零点：{{
                  formatScheduleWindowSummary(scheduleDraft.window_start, scheduleDraft.window_end)
                }}（归属于开始当天，星期按开始当天判断）。
              </p>

              <el-form-item label="运行星期" :error="scheduleErrors.weekdays">
                <div class="weekday-pills" role="group" aria-label="选择运行星期">
                  <button
                    v-for="day in WEEKDAY_OPTIONS"
                    :key="day.value"
                    type="button"
                    class="weekday-pill touch-target"
                    :class="{ active: scheduleDraft.weekdays.includes(day.value) }"
                    :aria-pressed="scheduleDraft.weekdays.includes(day.value)"
                    @click="toggleWeekday(day.value)"
                  >
                    {{ day.short }}
                  </button>
                </div>
              </el-form-item>

              <div class="next-run-box">
                <span class="muted-text">下次运行时间：</span>
                <strong v-if="!scheduleDraft.enabled" class="muted-text">定时已关闭</strong>
                <strong v-else-if="nextRunLoading" class="muted-text">计算中…</strong>
                <strong v-else-if="nextRunAt" class="num-tabular">
                  {{ formatNextRunLabel(nextRunAt) }}
                </strong>
                <strong v-else class="muted-text">请检查时段与星期</strong>
              </div>
            </el-form>
          </section>

          <!-- 2. 抖音账号（参照 LeiBox share-invite 成员式列表行） -->
          <section
            v-show="activeTab === 'cookies'"
            class="panel settings-card"
            aria-label="抖音账号 Cookie 管理"
          >
            <div class="panel-header">
              <div>
                <h2 class="panel-title">抖音账号</h2>
                <p class="muted-text section-sub">
                  可保存最多 10 个 Cookie。同一时间只使用一个，失效或被限制时自动按顺序切换到下一个。
                </p>
              </div>
              <el-button
                type="primary"
                :disabled="cookieList.items.length >= 10"
                @click="openCookieDrawer()"
              >
                添加 Cookie
              </el-button>
            </div>

            <el-alert
              v-if="cookieList.pending_apply"
              type="warning"
              show-icon
              :closable="false"
              class="inline-alert"
              title="当前有任务正在运行，对正在使用 Cookie 的修改将在任务结束后生效。"
            />

            <div v-if="cookieList.items.length === 0" class="empty-cookies">
              <p class="muted-text">还没有保存任何抖音 Cookie，添加后即可开始下载。</p>
              <el-button type="primary" @click="openCookieDrawer()">添加第一个 Cookie</el-button>
            </div>

            <ul v-else class="cookie-list">
              <li
                v-for="(item, idx) in cookieList.items"
                :key="item.id"
                class="cookie-card"
                :class="{ 'is-active': item.active, 'is-disabled': !item.enabled }"
              >
                <div class="cookie-card-top">
                  <div class="cookie-title-row">
                    <span class="cookie-rank num-tabular">{{ idx + 1 }}</span>
                    <strong class="cookie-name">{{ item.name }}</strong>
                    <MetaPill v-if="item.active" tone="running">正在使用</MetaPill>
                    <MetaPill :tone="cookieItemTone(item.status)">
                      {{ cookieStatusLabel(item.status) }}
                    </MetaPill>
                    <MetaPill v-if="isCooldownActive(item.cooldown_until)" tone="warning">
                      冷却至 {{ formatTimeOnly(item.cooldown_until).slice(0, 5) }}
                    </MetaPill>
                  </div>

                  <el-switch
                    :model-value="item.enabled"
                    :loading="cookieBusyId === item.id"
                    :aria-label="`启用或停用 ${item.name}`"
                    @change="(val: string | number | boolean) => handleToggleCookie(item, Boolean(val))"
                  />
                </div>

                <div class="cookie-meta">
                  <span class="mono-text">{{ item.masked }}</span>
                  <span class="muted-text">
                    · {{ item.logged_in ? '含登录态' : '未含登录态' }}
                  </span>
                  <span v-if="item.checked_at" class="muted-text num-tabular">
                    · 最近检测 {{ formatRelativeTime(item.checked_at) }}
                  </span>
                </div>

                <p
                  v-if="item.message"
                  class="cookie-msg"
                  :class="item.status === 'invalid' ? 'danger-text' : 'muted-text'"
                >
                  {{ item.message }}
                </p>

                <div class="cookie-actions">
                  <el-button
                    size="small"
                    :loading="checkingCookieId === item.id"
                    @click="handleCheckCookie(item)"
                  >
                    检测
                  </el-button>
                  <el-button size="small" @click="openCookieDrawer(item)">编辑</el-button>
                  <el-button
                    size="small"
                    :disabled="idx === 0 || reorderingCookies"
                    aria-label="上移优先级"
                    @click="moveCookie(idx, -1)"
                  >
                    上移
                  </el-button>
                  <el-button
                    size="small"
                    :disabled="idx === cookieList.items.length - 1 || reorderingCookies"
                    aria-label="下移优先级"
                    @click="moveCookie(idx, 1)"
                  >
                    下移
                  </el-button>
                  <el-button
                    size="small"
                    type="danger"
                    plain
                    :loading="cookieBusyId === item.id"
                    @click="handleDeleteCookie(item)"
                  >
                    删除
                  </el-button>
                </div>
              </li>
            </ul>
          </section>

          <!-- 3. 下载与画质 -->
          <section
            v-show="activeTab === 'download'"
            class="panel settings-card"
            aria-label="下载与画质设置"
          >
            <div class="panel-header">
              <h2 class="panel-title">下载与画质</h2>
              <MetaPill v-if="downloadDirty" tone="warning">未保存</MetaPill>
            </div>

            <el-form label-position="top" @submit.prevent="saveDownloadGroup">
              <el-form-item label="优先原画（最高清晰度）">
                <div class="switch-row">
                  <el-switch
                    v-model="downloadDraft.original_quality"
                    aria-label="优先原画开关"
                  />
                  <span class="secondary-text">
                    {{ downloadDraft.original_quality ? '已开启' : '已关闭' }}
                  </span>
                </div>
                <p class="muted-text field-help">
                  打开后会把原画纳入比较，取更清晰的版本；请求会更多、文件可能更大。对下一个任务生效，不影响已下载作品。
                </p>
              </el-form-item>

              <div class="download-grid">
                <el-form-item label="同时下载文件数（1–4）" :error="downloadErrors.concurrency">
                  <el-input-number
                    v-model="downloadDraft.concurrency"
                    :min="1"
                    :max="4"
                    :step="1"
                  />
                </el-form-item>

                <el-form-item label="磁盘剩余空间保护下限（GB）" :error="downloadErrors.min_free_gb">
                  <div class="disk-input-row">
                    <el-input-number
                      v-model="downloadDraft.min_free_gb"
                      :min="1"
                      :max="1000"
                      :step="1"
                    />
                    <MetaPill v-if="diskFreeBytes !== null" :tone="diskIsLow ? 'danger' : 'neutral'">
                      当前可用 {{ formatBytes(diskFreeBytes) }}
                    </MetaPill>
                  </div>
                </el-form-item>
              </div>
            </el-form>
          </section>

          <!-- 4. 系统 -->
          <section
            v-show="activeTab === 'system'"
            class="panel settings-card"
            aria-label="系统与外观设置"
          >
            <div class="panel-header">
              <h2 class="panel-title">系统</h2>
            </div>

            <div class="system-block">
              <div class="block-label">外观主题（即时生效）</div>
              <SegmentedPill
                :model-value="appState.themeMode"
                :items="themeItems"
                role="radiogroup"
                aria-label="外观主题"
                @change="(val) => setThemeMode(val as ThemeMode)"
              />
            </div>

            <el-divider />

            <div class="system-block">
              <div class="block-head-row">
                <div>
                  <div class="block-label">管理员密码</div>
                  <p class="muted-text field-help">
                    修改密码后，其他设备上的登录会话会自动失效。
                  </p>
                </div>
                <el-button @click="passwordExpanded = !passwordExpanded">
                  {{ passwordExpanded ? '收起' : '修改密码' }}
                </el-button>
              </div>

              <el-form
                v-if="passwordExpanded"
                ref="pwdFormRef"
                :model="pwdForm"
                :rules="pwdRules"
                label-position="top"
                class="password-form"
                @submit.prevent="handleChangePassword"
              >
                <el-form-item label="当前密码" prop="oldPassword" :error="pwdFieldErrors.old_password">
                  <el-input
                    v-model="pwdForm.oldPassword"
                    type="password"
                    show-password
                    autocomplete="current-password"
                    placeholder="请输入当前管理员密码"
                  />
                </el-form-item>
                <el-form-item label="新密码" prop="newPassword" :error="pwdFieldErrors.new_password">
                  <el-input
                    v-model="pwdForm.newPassword"
                    type="password"
                    show-password
                    autocomplete="new-password"
                    placeholder="请输入 8–128 位新密码"
                  />
                </el-form-item>
                <el-form-item label="确认新密码" prop="confirmPassword">
                  <el-input
                    v-model="pwdForm.confirmPassword"
                    type="password"
                    show-password
                    autocomplete="new-password"
                    placeholder="请再次输入新密码"
                  />
                </el-form-item>

                <el-alert
                  v-if="pwdSubmitError"
                  type="error"
                  show-icon
                  :closable="false"
                  :title="pwdSubmitError"
                  class="inline-alert"
                />

                <ActionFeedbackButton
                  :state="pwdBtnState"
                  :block="false"
                  loading-text="更新中…"
                  success-text="已更新"
                  error-text="更新失败"
                >
                  更新密码
                </ActionFeedbackButton>
              </el-form>
            </div>

            <el-divider />

            <div class="system-block">
              <div class="block-head-row">
                <div>
                  <div class="block-label">当前会话</div>
                  <p class="muted-text field-help">退出后需重新输入管理员密码登录。</p>
                </div>
                <el-button type="danger" plain @click="handleLogout">退出登录</el-button>
              </div>
            </div>

            <el-divider />

            <div class="about-rows">
              <div class="about-brand">
                <AppLogo :size="36" />
                <div>
                  <div class="about-brand-name">抖音订阅下载器</div>
                  <div class="muted-text about-brand-sub">局域网自托管抖音博主订阅归档工具</div>
                </div>
              </div>
              <div class="kv-row">
                <span class="muted-text">当前版本</span>
                <span class="num-tabular">{{ health?.version || '1.2.2' }}</span>
              </div>
              <div class="kv-row">
                <span class="muted-text">服务端时区</span>
                <span>{{ health?.timezone || 'Asia/Shanghai' }}</span>
              </div>
              <div class="kv-row">
                <span class="muted-text">项目源码</span>
                <span>
                  <a
                    href="https://github.com/Lance-He/Douyin-Downloader-Docker"
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    Douyin-Downloader-Docker
                  </a>
                  （GPL-3.0）
                </span>
              </div>
              <div class="kv-row">
                <span class="muted-text">开源致谢</span>
                <span>
                  基于 GPL-3.0 开源项目 DouK-Downloader 构建：
                  <a
                    href="https://github.com/JoeanAmier/TikTokDownloader"
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    TikTokDownloader
                  </a>
                </span>
              </div>
            </div>
          </section>

          <!-- 底部深色悬浮胶囊保存条（参照 LeiBox bouncy-access） -->
          <FloatingBar :visible="currentGroupDirty" sticky aria-label="未保存的修改">
            <span class="save-bar-text">有未保存的修改</span>
            <div class="save-bar-actions">
              <button type="button" class="float-pill-btn" @click="discardCurrentGroup">
                放弃
              </button>
              <button
                type="button"
                class="float-pill-btn primary"
                :disabled="savingSettings"
                @click="saveCurrentGroup"
              >
                {{ savingSettings ? '保存中…' : '保存' }}
              </button>
            </div>
          </FloatingBar>
        </div>
      </div>
    </StateView>

    <!-- 添加 / 编辑 Cookie 抽屉 -->
    <AppDrawer
      v-model="cookieDrawerVisible"
      :title="editingCookie ? '编辑 Cookie' : '添加 Cookie'"
      :dirty="cookieDrawerDirty"
    >
      <el-form label-position="top" @submit.prevent="submitCookieDrawer">
        <el-form-item label="名称（1–30 字，可选）" :error="cookieDrawerErrors.name">
          <el-input
            v-model="cookieForm.name"
            maxlength="30"
            show-word-limit
            placeholder="例如：主账号 / 备用小号"
          />
        </el-form-item>

        <el-form-item
          :label="editingCookie ? '更换 Cookie 内容（留空则不修改原内容）' : 'Cookie 内容'"
          :error="cookieDrawerErrors.cookie"
        >
          <el-input
            v-model="cookieForm.cookie"
            type="textarea"
            :rows="5"
            placeholder="从浏览器开发者工具复制抖音网页版的完整 Cookie 字符串并粘贴到此处"
          />
        </el-form-item>
        <p class="muted-text field-help">
          保存后仅显示脱敏前缀，完整内容不会再返回给浏览器或写入日志。更换内容后状态会重置为“待验证”并清除冷却。
        </p>
      </el-form>

      <template #footer>
        <el-button @click="cookieDrawerVisible = false">取消</el-button>
        <el-button type="primary" :loading="savingCookieDrawer" @click="submitCookieDrawer">
          保存
        </el-button>
      </template>
    </AppDrawer>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import type { FormInstance, FormRules } from 'element-plus'
import { api } from '@/api/endpoints'
import { ApiRequestError, getErrorMessage } from '@/api/client'
import type {
  CookieItem,
  CookieItemStatus,
  CookieList,
  DownloadSettings,
  HealthInfo,
  ScheduleSettings,
  Settings,
} from '@/api/types'
import {
  appState,
  clearAuthState,
  setCookieBanner,
  setThemeMode,
  summarizeCookieList,
  type ThemeMode,
} from '@/state/appState'
import {
  cookieStatusLabel,
  formatBytes,
  formatNextRunLabel,
  formatRelativeTime,
  formatTimeOnly,
  isCooldownActive,
} from '@/utils/format'
import {
  formatScheduleWindowSummary,
  validateSchedule,
  WEEKDAY_OPTIONS,
} from '@/utils/schedule'
import {
  isDownloadDirty,
  isScheduleDirty,
  mergeDownloadSettings,
  mergeScheduleSettings,
} from '@/utils/settingsMerge'
import AppLogo from '@/components/AppLogo.vue'
import { confirmAction, confirmDanger, confirmDiscardChanges } from '@/utils/confirm'
import { notifyError, notifyInfo, notifySuccess } from '@/utils/feedback'
import { useMediaQuery } from '@/utils/viewport'
import StateView from '@/components/StateView.vue'
import AppDrawer from '@/components/AppDrawer.vue'
import TimePickerInput from '@/components/TimePickerInput.vue'
import SegmentedPill, { type SegmentedPillItem } from '@/components/leibox/SegmentedPill.vue'
import FloatingBar from '@/components/leibox/FloatingBar.vue'
import MetaPill from '@/components/leibox/MetaPill.vue'
import ActionFeedbackButton, {
  type FeedbackButtonState,
} from '@/components/leibox/ActionFeedbackButton.vue'

type SettingsTab = 'schedule' | 'cookies' | 'download' | 'system'

const VALID_TABS = new Set<SettingsTab>(['schedule', 'cookies', 'download', 'system'])

const route = useRoute()
const router = useRouter()
const isNarrowSettings = useMediaQuery('(max-width: 900px)')

function parseTabQuery(raw: unknown): SettingsTab {
  if (typeof raw === 'string' && VALID_TABS.has(raw as SettingsTab)) {
    return raw as SettingsTab
  }
  return 'schedule'
}

const activeTab = ref<SettingsTab>(parseTabQuery(route.query.tab))
const initialLoading = ref(true)
const loadError = ref<string | null>(null)

const health = ref<HealthInfo | null>(null)
const diskFreeBytes = ref<number | null>(null)
const diskIsLow = ref(false)

const savedSettings = ref<Settings>({
  schedule: {
    enabled: false,
    window_start: '04:00',
    window_end: '07:00',
    weekdays: [1, 2, 3, 4, 5, 6, 7],
  },
  download: {
    concurrency: 3,
    min_free_gb: 10,
    original_quality: true,
  },
})

const scheduleDraft = reactive<ScheduleSettings>({
  enabled: false,
  window_start: '04:00',
  window_end: '07:00',
  weekdays: [1, 2, 3, 4, 5, 6, 7],
})

const downloadDraft = reactive<DownloadSettings>({
  concurrency: 3,
  min_free_gb: 10,
  original_quality: true,
})

const scheduleErrors = reactive<{ window?: string; weekdays?: string }>({})
const downloadErrors = reactive<{ concurrency?: string; min_free_gb?: string }>({})
const savingSettings = ref(false)

const scheduleCheck = computed(() => validateSchedule(scheduleDraft))
const scheduleDirty = computed(() => isScheduleDirty(savedSettings.value, scheduleDraft))
const downloadDirty = computed(() => isDownloadDirty(savedSettings.value, downloadDraft))
const anySettingsDirty = computed(() => scheduleDirty.value || downloadDirty.value)
const hasCookieAlert = computed(() => appState.cookie?.status === 'invalid')

const tabItems = computed<SegmentedPillItem[]>(() => [
  { value: 'schedule', label: '定时下载', dot: scheduleDirty.value ? 'warning' : null },
  { value: 'cookies', label: '抖音账号', dot: hasCookieAlert.value ? 'danger' : null },
  { value: 'download', label: '下载与画质', dot: downloadDirty.value ? 'warning' : null },
  { value: 'system', label: '系统' },
])

const themeItems: SegmentedPillItem[] = [
  { value: 'system', label: '跟随系统' },
  { value: 'light', label: '浅色' },
  { value: 'dark', label: '深色' },
]

const currentGroupDirty = computed(() => {
  if (activeTab.value === 'schedule') return scheduleDirty.value
  if (activeTab.value === 'download') return downloadDirty.value
  return false
})

// 下次运行时间实时预览
const nextRunAt = ref<string | null>(null)
const nextRunLoading = ref(false)
let nextRunTimer: ReturnType<typeof setTimeout> | null = null
let nextRunController: AbortController | null = null

function scheduleNextRunFetch() {
  if (nextRunTimer) clearTimeout(nextRunTimer)
  if (!scheduleDraft.enabled) {
    nextRunAt.value = null
    return
  }
  const check = validateSchedule(scheduleDraft)
  if (!check.valid) {
    nextRunAt.value = null
    return
  }
  nextRunTimer = setTimeout(async () => {
    nextRunController?.abort()
    const controller = new AbortController()
    nextRunController = controller
    nextRunLoading.value = true
    try {
      const res = await api.getNextRunPreview(
        {
          window_start: scheduleDraft.window_start,
          window_end: scheduleDraft.window_end,
          weekdays: scheduleDraft.weekdays,
        },
        controller.signal,
      )
      nextRunAt.value = res.next_run_at
    } catch {
      // 忽略
    } finally {
      if (nextRunController === controller) {
        nextRunController = null
        nextRunLoading.value = false
      }
    }
  }, 180)
}

watch(
  () => [
    scheduleDraft.enabled,
    scheduleDraft.window_start,
    scheduleDraft.window_end,
    scheduleDraft.weekdays.join(','),
  ],
  () => {
    if (!initialLoading.value) scheduleNextRunFetch()
  },
)

// 多 Cookie 状态
const cookieList = ref<CookieList>({ items: [], pending_apply: false })
const cookieBusyId = ref<number | null>(null)
const checkingCookieId = ref<number | null>(null)
const reorderingCookies = ref(false)

const cookieDrawerVisible = ref(false)
const editingCookie = ref<CookieItem | null>(null)
const cookieForm = reactive({ name: '', cookie: '' })
const cookieDrawerErrors = reactive<{ name?: string; cookie?: string }>({})
const savingCookieDrawer = ref(false)

const cookieDrawerDirty = computed(() => {
  if (!cookieDrawerVisible.value) return false
  if (editingCookie.value) {
    return (
      cookieForm.name.trim() !== editingCookie.value.name ||
      cookieForm.cookie.trim().length > 0
    )
  }
  return cookieForm.name.trim().length > 0 || cookieForm.cookie.trim().length > 0
})

function cookieItemTone(status: CookieItemStatus): 'success' | 'warning' | 'danger' {
  if (status === 'valid') return 'success'
  if (status === 'invalid') return 'danger'
  return 'warning'
}

// 修改密码
const passwordExpanded = ref(false)
const pwdFormRef = ref<FormInstance>()
const pwdForm = reactive({
  oldPassword: '',
  newPassword: '',
  confirmPassword: '',
})
const pwdFieldErrors = reactive<{ old_password?: string; new_password?: string }>({})
const pwdSubmitError = ref('')
const pwdBtnState = ref<FeedbackButtonState>('idle')

const pwdRules: FormRules<typeof pwdForm> = {
  oldPassword: [{ required: true, message: '请输入当前密码', trigger: 'blur' }],
  newPassword: [
    { required: true, message: '请输入新密码', trigger: 'blur' },
    { min: 8, max: 128, message: '新密码长度需在 8 到 128 位之间', trigger: 'blur' },
  ],
  confirmPassword: [
    { required: true, message: '请再次输入新密码', trigger: 'blur' },
    {
      validator: (_rule, value: string, callback) => {
        if (value !== pwdForm.newPassword) {
          callback(new Error('两次输入的新密码不一致'))
        } else {
          callback()
        }
      },
      trigger: 'blur',
    },
  ],
}

function syncDraftsFromSaved(settings: Settings) {
  savedSettings.value = {
    schedule: { ...settings.schedule, weekdays: [...settings.schedule.weekdays] },
    download: { ...settings.download },
  }
  scheduleDraft.enabled = settings.schedule.enabled
  scheduleDraft.window_start = settings.schedule.window_start
  scheduleDraft.window_end = settings.schedule.window_end
  scheduleDraft.weekdays = [...settings.schedule.weekdays]
  downloadDraft.concurrency = settings.download.concurrency
  downloadDraft.min_free_gb = settings.download.min_free_gb
  downloadDraft.original_quality = settings.download.original_quality
}

async function loadAll() {
  initialLoading.value = true
  loadError.value = null
  try {
    const [cookiesRes, settingsRes, healthRes, dashRes] = await Promise.all([
      api.getCookies(),
      api.getSettings(),
      api.getHealth().catch(() => null),
      api.getDashboard().catch(() => null),
    ])
    cookieList.value = cookiesRes
    setCookieBanner(summarizeCookieList(cookiesRes))
    syncDraftsFromSaved(settingsRes)
    health.value = healthRes
    if (dashRes) {
      diskFreeBytes.value = dashRes.disk.free
      diskIsLow.value = dashRes.disk.low
      nextRunAt.value = dashRes.schedule.next_run_at
    }
  } catch (err) {
    loadError.value = getErrorMessage(err, '加载系统设置失败，请稍后重试。')
  } finally {
    initialLoading.value = false
    scheduleNextRunFetch()
  }
}

async function switchTab(next: SettingsTab) {
  if (next === activeTab.value) return
  if (currentGroupDirty.value) {
    const ok = await confirmDiscardChanges('当前分组有未保存的修改，切换分组将丢失这些修改。确定切换吗？')
    if (!ok) return
    discardCurrentGroup()
  }
  activeTab.value = next
  void router.replace({ name: 'settings', query: { tab: next } })
}

watch(
  () => route.query.tab,
  (tabRaw) => {
    const parsed = parseTabQuery(tabRaw)
    if (parsed !== activeTab.value) {
      activeTab.value = parsed
    }
  },
)

function toggleWeekday(day: number) {
  if (scheduleDraft.weekdays.includes(day)) {
    scheduleDraft.weekdays = scheduleDraft.weekdays.filter((d) => d !== day)
  } else {
    scheduleDraft.weekdays = [...scheduleDraft.weekdays, day].sort((a, b) => a - b)
  }
}

function discardCurrentGroup() {
  if (activeTab.value === 'schedule') {
    scheduleDraft.enabled = savedSettings.value.schedule.enabled
    scheduleDraft.window_start = savedSettings.value.schedule.window_start
    scheduleDraft.window_end = savedSettings.value.schedule.window_end
    scheduleDraft.weekdays = [...savedSettings.value.schedule.weekdays]
    scheduleErrors.window = undefined
    scheduleErrors.weekdays = undefined
  } else if (activeTab.value === 'download') {
    downloadDraft.concurrency = savedSettings.value.download.concurrency
    downloadDraft.min_free_gb = savedSettings.value.download.min_free_gb
    downloadDraft.original_quality = savedSettings.value.download.original_quality
    downloadErrors.concurrency = undefined
    downloadErrors.min_free_gb = undefined
  }
}

async function saveScheduleGroup() {
  scheduleErrors.window = undefined
  scheduleErrors.weekdays = undefined
  const check = validateSchedule(scheduleDraft)
  if (!check.valid) {
    scheduleErrors.window = check.errors.window
    scheduleErrors.weekdays = check.errors.weekdays
    return
  }

  savingSettings.value = true
  try {
    const payload = mergeScheduleSettings(savedSettings.value, scheduleDraft)
    const saved = await api.updateSettings(payload)
    savedSettings.value = {
      schedule: { ...saved.schedule, weekdays: [...saved.schedule.weekdays] },
      download: { ...saved.download },
    }
    scheduleDraft.enabled = saved.schedule.enabled
    scheduleDraft.window_start = saved.schedule.window_start
    scheduleDraft.window_end = saved.schedule.window_end
    scheduleDraft.weekdays = [...saved.schedule.weekdays]
    notifySuccess('定时下载设置已保存')
    scheduleNextRunFetch()
  } catch (err) {
    if (err instanceof ApiRequestError && err.fields) {
      scheduleErrors.window =
        err.fields['schedule.window_start'] || err.fields['schedule.window_end']
      scheduleErrors.weekdays = err.fields['schedule.weekdays']
    }
    notifyError(getErrorMessage(err, '保存定时设置失败，请检查表单后重试。'))
  } finally {
    savingSettings.value = false
  }
}

async function saveDownloadGroup() {
  downloadErrors.concurrency = undefined
  downloadErrors.min_free_gb = undefined

  savingSettings.value = true
  try {
    const payload = mergeDownloadSettings(savedSettings.value, downloadDraft)
    const saved = await api.updateSettings(payload)
    savedSettings.value = {
      schedule: { ...saved.schedule, weekdays: [...saved.schedule.weekdays] },
      download: { ...saved.download },
    }
    downloadDraft.concurrency = saved.download.concurrency
    downloadDraft.min_free_gb = saved.download.min_free_gb
    downloadDraft.original_quality = saved.download.original_quality
    notifySuccess('下载与画质设置已保存')
  } catch (err) {
    if (err instanceof ApiRequestError && err.fields) {
      downloadErrors.concurrency = err.fields['download.concurrency']
      downloadErrors.min_free_gb = err.fields['download.min_free_gb']
    }
    notifyError(getErrorMessage(err, '保存下载设置失败，请稍后重试。'))
  } finally {
    savingSettings.value = false
  }
}

function saveCurrentGroup() {
  if (activeTab.value === 'schedule') void saveScheduleGroup()
  else if (activeTab.value === 'download') void saveDownloadGroup()
}

async function refreshCookies() {
  const list = await api.getCookies()
  cookieList.value = list
  setCookieBanner(summarizeCookieList(list))
}

function openCookieDrawer(item?: CookieItem) {
  editingCookie.value = item ?? null
  cookieForm.name = item ? item.name : ''
  cookieForm.cookie = ''
  cookieDrawerErrors.name = undefined
  cookieDrawerErrors.cookie = undefined
  cookieDrawerVisible.value = true
}

async function submitCookieDrawer() {
  cookieDrawerErrors.name = undefined
  cookieDrawerErrors.cookie = undefined
  const trimmedName = cookieForm.name.trim()
  const trimmedCookie = cookieForm.cookie.trim()

  if (!editingCookie.value && !trimmedCookie) {
    cookieDrawerErrors.cookie = '请粘贴完整的抖音 Cookie 字符串。'
    return
  }

  savingCookieDrawer.value = true
  try {
    if (editingCookie.value) {
      const patch: { name?: string; cookie?: string } = {}
      if (trimmedName && trimmedName !== editingCookie.value.name) patch.name = trimmedName
      if (trimmedCookie) patch.cookie = trimmedCookie
      if (Object.keys(patch).length === 0) {
        cookieDrawerVisible.value = false
        return
      }
      await api.updateCookie(editingCookie.value.id, patch)
      notifySuccess('Cookie 已更新')
    } else {
      await api.createCookie({
        name: trimmedName || undefined,
        cookie: trimmedCookie,
      })
      notifySuccess('Cookie 已添加')
    }
    cookieDrawerVisible.value = false
    await refreshCookies()
  } catch (err) {
    if (err instanceof ApiRequestError && err.fields) {
      cookieDrawerErrors.name = err.fields.name
      cookieDrawerErrors.cookie = err.fields.cookie
    } else {
      cookieDrawerErrors.cookie = getErrorMessage(err, '保存 Cookie 失败，请检查内容后重试。')
    }
  } finally {
    savingCookieDrawer.value = false
  }
}

async function handleToggleCookie(item: CookieItem, enabled: boolean) {
  cookieBusyId.value = item.id
  try {
    await api.updateCookie(item.id, { enabled })
    await refreshCookies()
    notifySuccess(enabled ? `已启用「${item.name}」` : `已停用「${item.name}」`)
  } catch (err) {
    notifyError(getErrorMessage(err, '更新 Cookie 状态失败'))
  } finally {
    cookieBusyId.value = null
  }
}

async function moveCookie(index: number, delta: -1 | 1) {
  const targetIdx = index + delta
  if (targetIdx < 0 || targetIdx >= cookieList.value.items.length) return
  const ids = cookieList.value.items.map((c) => c.id)
  const [moved] = ids.splice(index, 1)
  if (moved === undefined) return
  ids.splice(targetIdx, 0, moved)

  reorderingCookies.value = true
  try {
    const res = await api.reorderCookies(ids)
    cookieList.value = res
    setCookieBanner(summarizeCookieList(res))
    notifySuccess('优先级已调整')
  } catch (err) {
    notifyError(getErrorMessage(err, '调整排序失败'))
  } finally {
    reorderingCookies.value = false
  }
}

async function handleCheckCookie(item: CookieItem) {
  checkingCookieId.value = item.id
  try {
    const checked = await api.checkCookie(item.id)
    await refreshCookies()
    if (checked.status === 'valid') notifySuccess(`「${checked.name}」检测通过`)
    else if (checked.status === 'invalid') notifyError(checked.message || `「${checked.name}」已失效`)
    else notifyInfo(checked.message || '尚未验证')
  } catch (err) {
    notifyError(getErrorMessage(err, '检测 Cookie 失败，请稍后重试。'))
  } finally {
    checkingCookieId.value = null
  }
}

async function handleDeleteCookie(item: CookieItem) {
  const ok = await confirmDanger({
    title: '删除 Cookie',
    message: `确定删除「${item.name}」吗？如果没有其他可用 Cookie，定时下载将会暂停。`,
    confirmText: '删除 Cookie',
  })
  if (!ok) return

  cookieBusyId.value = item.id
  try {
    await api.deleteCookie(item.id)
    await refreshCookies()
    notifySuccess('Cookie 已删除')
  } catch (err) {
    notifyError(getErrorMessage(err, '删除 Cookie 失败'))
  } finally {
    cookieBusyId.value = null
  }
}

async function handleChangePassword() {
  pwdSubmitError.value = ''
  pwdFieldErrors.old_password = undefined
  pwdFieldErrors.new_password = undefined

  const valid = await pwdFormRef.value?.validate().catch(() => false)
  if (!valid) return

  pwdBtnState.value = 'loading'
  try {
    await api.changePassword(pwdForm.oldPassword, pwdForm.newPassword)
    pwdBtnState.value = 'success'
    pwdForm.oldPassword = ''
    pwdForm.newPassword = ''
    pwdForm.confirmPassword = ''
    notifySuccess('密码修改成功')
    setTimeout(() => {
      pwdBtnState.value = 'idle'
      passwordExpanded.value = false
    }, 600)
  } catch (err) {
    pwdBtnState.value = 'error'
    if (err instanceof ApiRequestError && err.fields) {
      pwdFieldErrors.old_password = err.fields.old_password
      pwdFieldErrors.new_password = err.fields.new_password
    }
    pwdSubmitError.value = getErrorMessage(err, '修改密码失败，请稍后重试。')
    setTimeout(() => {
      pwdBtnState.value = 'idle'
    }, 1000)
  }
}

async function handleLogout() {
  const ok = await confirmAction({
    title: '退出登录',
    message: '确认退出当前登录状态吗？',
    confirmText: '退出登录',
    type: 'warning',
  })
  if (!ok) return

  try {
    await api.logout()
  } catch (err) {
    notifyError(getErrorMessage(err, '退出登录失败'))
    return
  }
  clearAuthState()
  notifySuccess('已退出登录')
  await router.replace({ name: 'login' })
}

onBeforeRouteLeave(async () => {
  if (!anySettingsDirty.value) return true
  return confirmDiscardChanges('系统设置中有未保存的修改，离开页面将会丢失。确定离开吗？')
})

function handleBeforeUnload(e: BeforeUnloadEvent) {
  if (!anySettingsDirty.value) return
  e.preventDefault()
  e.returnValue = ''
}

onMounted(() => {
  window.addEventListener('beforeunload', handleBeforeUnload)
  void loadAll()
})

onUnmounted(() => {
  window.removeEventListener('beforeunload', handleBeforeUnload)
  if (nextRunTimer) clearTimeout(nextRunTimer)
  nextRunController?.abort()
})
</script>

<style scoped>
.settings-layout {
  display: grid;
  grid-template-columns: 192px minmax(0, 720px);
  gap: 20px;
  align-items: start;
}

.settings-tabs-nav {
  position: sticky;
  top: 20px;
}

.settings-content {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.settings-card {
  margin-top: 0 !important;
}

.section-sub {
  margin: 4px 0 0;
  font-size: 13px;
}

.inline-alert {
  margin-bottom: 14px;
}

.switch-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.time-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 180px));
  gap: 12px;
}

.overnight-tip {
  margin: -4px 0 14px;
  padding: 10px 14px;
  border-radius: 14px;
  background: var(--app-warning-bg);
  border: 1px solid var(--app-warning-border);
  color: var(--app-warning-text);
  font-size: 13px;
}

.weekday-pills {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.weekday-pill {
  width: 40px;
  height: 40px;
  border-radius: 9999px;
  border: 1px solid transparent;
  background: var(--app-surface-muted);
  color: var(--app-text-secondary);
  font-size: 14px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color var(--app-transition), color var(--app-transition);
}

.weekday-pill.active {
  background: var(--app-primary);
  color: var(--app-primary-fg);
  font-weight: 600;
}

.next-run-box {
  margin-top: 6px;
  padding: 10px 14px;
  border-radius: 14px;
  background: var(--app-surface-muted);
  font-size: 13px;
}

.empty-cookies {
  padding: 24px 0;
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
}

.cookie-list {
  list-style: none;
  margin: 0;
  padding: 6px;
  border-radius: 18px;
  background: var(--app-surface-muted);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.cookie-card {
  padding: 14px 16px;
  border-radius: 14px;
  border: 1px solid var(--app-border);
  background: var(--app-surface);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.cookie-card.is-active {
  border-color: var(--app-text);
}

.cookie-card.is-disabled {
  opacity: 0.7;
}

.cookie-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.cookie-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  min-width: 0;
}

.cookie-rank {
  width: 22px;
  height: 22px;
  border-radius: 9999px;
  background: var(--app-surface-muted);
  color: var(--app-text-secondary);
  font-size: 11px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.cookie-name {
  font-size: 14px;
  color: var(--app-text);
}

.cookie-meta {
  font-size: 12px;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.cookie-msg {
  margin: 0;
  font-size: 12px;
}

.cookie-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  padding-top: 4px;
}

.cookie-actions .el-button + .el-button {
  margin-left: 0;
}

.download-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}

.disk-input-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.field-help {
  margin: 6px 0 0;
  font-size: 12px;
  line-height: 1.5;
}

.system-block {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 10px;
}

.block-head-row {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.block-label {
  font-size: 14px;
  font-weight: 600;
  color: var(--app-text);
}

.password-form {
  width: 100%;
  max-width: 400px;
  margin-top: 6px;
}

.about-rows {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.about-brand {
  display: flex;
  align-items: center;
  gap: 12px;
  padding-bottom: 8px;
}

.about-brand-name {
  font-size: 15px;
  font-weight: 600;
  color: var(--app-text);
}

.about-brand-sub {
  font-size: 12px;
  margin-top: 2px;
}

.kv-row {
  display: flex;
  align-items: baseline;
  gap: 12px;
  flex-wrap: wrap;
  font-size: 13px;
}

.kv-row > :first-child {
  width: 80px;
  flex-shrink: 0;
}

/* 悬浮保存条按钮 */
.save-bar-text {
  font-size: 13px;
  font-weight: 500;
}

.save-bar-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.float-pill-btn {
  height: 32px;
  padding: 0 16px;
  border-radius: 9999px;
  border: 1px solid rgba(255, 255, 255, 0.16);
  background: rgba(255, 255, 255, 0.08);
  color: #f1f1ef;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
}

.float-pill-btn.primary {
  background: #f1f1ef;
  border-color: #f1f1ef;
  color: #1a1a1c;
  font-weight: 600;
}

@media (max-width: 900px) {
  .settings-layout {
    grid-template-columns: 1fr;
    gap: 12px;
  }

  .settings-tabs-nav {
    position: static;
    overflow-x: auto;
  }
}

@media (max-width: 767px) {
  .time-grid,
  .download-grid {
    grid-template-columns: 1fr;
  }

  .weekday-pills {
    display: grid;
    grid-template-columns: repeat(7, minmax(0, 1fr));
    gap: 4px;
    width: 100%;
  }

  .weekday-pill {
    width: 38px;
    height: 38px;
    min-width: 38px;
    min-height: 38px;
    padding: 0;
    justify-self: center;
    font-size: 13px;
  }
}
</style>
