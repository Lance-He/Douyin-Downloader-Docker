<template>
  <div class="app-shell" :class="{ 'is-feed-mobile': isFeedMobileActive }">
    <!-- 桌面端 / 平板端左侧固定导航 -->
    <aside v-if="!isFeedMobileActive" class="sidebar" aria-label="主导航" @mouseleave="hideTooltip">
      <div class="brand">
        <AppLogo :size="30" />
        <span class="brand-name">抖音订阅下载器</span>
      </div>

      <nav class="nav-list">
        <RouterLink
          v-for="item in navItems"
          :key="item.to"
          :to="item.to"
          class="nav-item"
          :class="{ active: isActive(item.to) }"
          :aria-label="item.label"
          @click="handleNavClick(item.to)"
          @mouseenter="showTooltip($event, item.label)"
          @focus="showTooltip($event, item.label)"
          @blur="hideTooltip"
        >
          <span class="nav-icon-wrap">
            <el-icon class="nav-icon" aria-hidden="true"><component :is="item.icon" /></el-icon>
            <span
              v-if="item.dotType === 'running' && appState.hasActiveRun"
              class="nav-dot dot-running"
              aria-label="有任务运行中"
            />
            <span
              v-else-if="item.dotType === 'cookie' && isCookieAlert"
              class="nav-dot dot-danger"
              aria-label="Cookie 已失效"
            />
          </span>
          <span class="nav-label">{{ item.label }}</span>
          <span
            v-if="item.dotType === 'running' && appState.hasActiveRun"
            class="nav-label-dot dot-running"
            aria-hidden="true"
          />
          <span
            v-else-if="item.dotType === 'cookie' && isCookieAlert"
            class="nav-label-dot dot-danger"
            aria-hidden="true"
          />
        </RouterLink>
      </nav>

      <div class="sidebar-footer">
        <button
          type="button"
          class="logout-btn"
          aria-label="退出登录"
          @mouseenter="showTooltip($event, '退出登录')"
          @focus="showTooltip($event, '退出登录')"
          @blur="hideTooltip"
          @click="handleLogout"
        >
          <el-icon class="nav-icon" aria-hidden="true"><SwitchButton /></el-icon>
          <span class="nav-label">退出登录</span>
        </button>
      </div>
    </aside>

    <!-- 64px 紧凑导航栏流体黑色胶囊提示（参照 LeiBox fluid-tooltip） -->
    <FluidTooltip
      :visible="isCompactSidebar && tooltip.visible"
      :label="tooltip.label"
      :x="tooltip.x"
      :y="tooltip.y"
    />

    <div
      class="main-column"
      :class="{
        'has-fixed-main': route.meta.layout === 'fixed' || isFeedRoute,
        'is-feed-column': isFeedRoute,
      }"
    >
      <!-- 手机端顶栏 -->
      <header v-if="!isFeedMobileActive" class="mobile-header">
        <AppLogo :size="24" />
        <span class="mobile-page-title truncate-1">{{ currentPageTitle }}</span>
      </header>

      <!-- 全局 Cookie 失效横幅 -->
      <div
        v-if="isCookieAlert && !isFeedMobileActive"
        class="cookie-banner"
        role="alert"
      >
        <div class="cookie-banner-text">
          <strong>抖音 Cookie 已失效：</strong>
          <span>{{ appState.cookie?.message || '定时下载已暂停，请更新 Cookie 或重新检测。' }}</span>
        </div>
        <RouterLink to="/settings?tab=cookies" class="cookie-banner-link">前往处理</RouterLink>
      </div>

      <main class="page-main" :class="mainLayoutClass" tabindex="-1">
        <RouterView />
      </main>
    </div>

    <!-- 手机端底部磨砂胶囊导航（参照 LeiBox glass-tab-menu） -->
    <nav v-if="!isFeedMobileActive" class="mobile-nav-wrap" aria-label="主导航">
      <div class="mobile-nav-pill" :style="{ '--nav-count': navItems.length }">
        <span
          class="mobile-nav-slider"
          aria-hidden="true"
          :style="{ transform: `translate3d(${activeNavIndex * 100}%, 0, 0)` }"
        />
        <RouterLink
          v-for="item in navItems"
          :key="item.to"
          :to="item.to"
          class="mobile-nav-item"
          :class="{ active: isActive(item.to) }"
          :aria-label="item.label"
          @click="handleNavClick(item.to)"
        >
          <span class="nav-icon-wrap">
            <el-icon aria-hidden="true"><component :is="item.icon" /></el-icon>
            <span
              v-if="item.dotType === 'running' && appState.hasActiveRun"
              class="nav-dot dot-running"
            />
            <span
              v-else-if="item.dotType === 'cookie' && isCookieAlert"
              class="nav-dot dot-danger"
            />
          </span>
          <span>{{ item.shortLabel }}</span>
        </RouterLink>
      </div>
    </nav>
  </div>
</template>

<script setup lang="ts">
import { computed, reactive } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Odometer,
  User,
  VideoCamera,
  VideoPlay,
  List,
  Setting,
  SwitchButton,
} from '@element-plus/icons-vue'
import { api } from '@/api/endpoints'
import { getErrorMessage } from '@/api/client'
import { appState, clearAuthState } from '@/state/appState'
import { confirmAction } from '@/utils/confirm'
import { notifyError, notifySuccess } from '@/utils/feedback'
import { primeFeedVideoPoolOnEntryClick } from '@/utils/feedVideoPool'
import { requestElementFullscreen } from '@/utils/mobileViewport'
import { isFeedMobileViewport, useIsFeedMobile, useMediaQuery } from '@/utils/viewport'
import FluidTooltip from '@/components/leibox/FluidTooltip.vue'
import AppLogo from '@/components/AppLogo.vue'

const route = useRoute()
const router = useRouter()

const isCompactSidebar = useMediaQuery('(min-width: 768px) and (max-width: 1279px)')
const isFeedMobile = useIsFeedMobile()
const isFeedRoute = computed(() => route.meta.layout === 'feed')
const isFeedMobileActive = computed(() => isFeedRoute.value && isFeedMobile.value)

const navItems = [
  { to: '/', label: '概览', shortLabel: '概览', icon: Odometer, dotType: null },
  { to: '/subscriptions', label: '博主订阅', shortLabel: '订阅', icon: User, dotType: null },
  { to: '/works', label: '作品', shortLabel: '作品', icon: VideoCamera, dotType: null },
  { to: '/feed', label: '抖音模式', shortLabel: '抖音', icon: VideoPlay, dotType: null },
  { to: '/runs', label: '任务与日志', shortLabel: '任务', icon: List, dotType: 'running' as const },
  { to: '/settings', label: '系统设置', shortLabel: '设置', icon: Setting, dotType: 'cookie' as const },
]

function readFeedMutedPref(): boolean {
  if (typeof window === 'undefined') return false
  try {
    return window.localStorage.getItem('dy_feed_muted') === 'true'
  } catch {
    return false
  }
}

function handleNavClick(to: string) {
  if (to !== '/feed') return
  // 在点击入口的同步用户手势里解锁两个 video 元素；手机端同步尝试根节点全屏
  primeFeedVideoPoolOnEntryClick(readFeedMutedPref())
  if (isFeedMobileViewport() && typeof document !== 'undefined') {
    requestElementFullscreen(document.documentElement)
  }
}

const tooltip = reactive({
  visible: false,
  label: '',
  x: 72,
  y: 0,
})

function showTooltip(event: Event, label: string) {
  if (!isCompactSidebar.value) return
  const target = event.currentTarget as HTMLElement | null
  if (!target) return
  const rect = target.getBoundingClientRect()
  tooltip.label = label
  tooltip.x = rect.right + 10
  tooltip.y = rect.top + rect.height / 2
  tooltip.visible = true
}

function hideTooltip() {
  tooltip.visible = false
}

const currentPageTitle = computed(() => {
  return typeof route.meta.title === 'string' ? route.meta.title : '抖音订阅下载器'
})

const isCookieAlert = computed(() => appState.cookie?.status === 'invalid')

const mainLayoutClass = computed(() => {
  const layout = route.meta.layout
  if (layout === 'feed') return 'layout-feed'
  if (layout === 'full') return 'layout-full'
  if (layout === 'fixed') return 'layout-fixed'
  return 'layout-standard'
})

function isActive(path: string): boolean {
  if (path === '/') return route.path === '/'
  return route.path === path || route.path.startsWith(`${path}/`)
}

const activeNavIndex = computed(() => {
  const idx = navItems.findIndex((i) => isActive(i.to))
  return idx >= 0 ? idx : 0
})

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
    notifyError(getErrorMessage(err, '退出登录失败，请稍后重试。'))
    return
  }

  clearAuthState()
  notifySuccess('已退出登录')
  await router.replace({ name: 'login' })
}
</script>

<style scoped>
.app-shell {
  display: flex;
  min-height: 100vh;
  width: 100%;
}

.sidebar {
  width: var(--app-sidebar-width);
  flex-shrink: 0;
  background: var(--app-surface);
  border-right: 1px solid var(--app-border);
  display: flex;
  flex-direction: column;
  position: sticky;
  top: 0;
  height: 100vh;
  z-index: 25;
}

.brand {
  height: 60px;
  padding: 0 18px;
  display: flex;
  align-items: center;
  gap: 10px;
}

.brand-name {
  font-size: 15px;
  font-weight: 600;
  color: var(--app-text);
  letter-spacing: -0.01em;
  white-space: nowrap;
  overflow: hidden;
}

.nav-list {
  flex: 1;
  padding: 6px 12px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  overflow-x: hidden;
  overflow-y: auto;
}

.nav-item {
  display: flex;
  align-items: center;
  gap: 10px;
  height: 42px;
  padding: 0 14px;
  border-radius: var(--app-radius-pill);
  color: var(--app-text-secondary);
  font-size: 14px;
  font-weight: 500;
  text-decoration: none;
  transition: background-color var(--app-transition), color var(--app-transition);
  position: relative;
}

.nav-item:hover {
  background: var(--app-surface-muted);
  color: var(--app-text);
  text-decoration: none;
}

.nav-item.active {
  background: var(--app-primary);
  color: var(--app-primary-fg);
}

.nav-icon-wrap {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.nav-icon {
  font-size: 18px;
}

.nav-label {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.nav-dot {
  display: none;
  position: absolute;
  top: -2px;
  right: -3px;
  width: 7px;
  height: 7px;
  border-radius: 50%;
}

.nav-label-dot {
  margin-left: auto;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex-shrink: 0;
}

.dot-running {
  background: var(--app-running);
}

.nav-item.active .dot-running {
  background: #6fa3ff;
}

.dot-danger {
  background: var(--app-danger);
}

.sidebar-footer {
  padding: 12px;
}

.logout-btn {
  width: 100%;
  height: 40px;
  padding: 0 14px;
  border: 0;
  border-radius: var(--app-radius-pill);
  background: transparent;
  color: var(--app-text-muted);
  font-size: 13px;
  display: flex;
  align-items: center;
  gap: 10px;
  cursor: pointer;
  transition: background-color var(--app-transition), color var(--app-transition);
}

.logout-btn:hover {
  background: var(--app-surface-muted);
  color: var(--app-text);
}

.main-column {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.mobile-header {
  display: none;
}

.main-column.has-fixed-main {
  height: 100vh;
  max-height: 100vh;
  overflow: hidden;
}

.cookie-banner {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 10px 24px;
  background: var(--app-danger-bg);
  border-bottom: 1px solid var(--app-danger-border);
  color: var(--app-danger-text);
  font-size: 13px;
}

.cookie-banner-text {
  min-width: 0;
}

.cookie-banner-link {
  flex-shrink: 0;
  padding: 4px 12px;
  border-radius: var(--app-radius-pill);
  background: var(--app-danger);
  color: #ffffff;
  font-size: 12px;
  font-weight: 600;
  text-decoration: none;
}

.cookie-banner-link:hover {
  text-decoration: none;
  opacity: 0.92;
}

.page-main {
  flex: 1;
  width: 100%;
  margin: 0 auto;
  padding: var(--app-space-6);
}

.page-main.layout-standard {
  max-width: 1280px;
}

.page-main.layout-full {
  max-width: none;
}

.page-main.layout-fixed {
  flex: 1 1 0;
  min-height: 0;
  max-width: 1280px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.page-main.layout-feed {
  flex: 1 1 0;
  min-height: 0;
  max-width: none;
  padding: 0;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.app-shell.is-feed-mobile {
  min-height: 100dvh;
  height: 100dvh;
  overflow: hidden;
}

.app-shell.is-feed-mobile .main-column.is-feed-column {
  height: 100dvh;
  max-height: 100dvh;
  overflow: hidden;
}

.mobile-nav-wrap {
  display: none;
}

/* 768–1279：左侧固定 64px 图标栏 */
@media (min-width: 768px) and (max-width: 1279px) {
  .sidebar {
    width: var(--app-sidebar-compact);
  }

  .brand {
    justify-content: center;
    padding: 0;
  }

  .brand-name,
  .nav-label,
  .nav-label-dot {
    display: none;
  }

  .nav-list {
    padding: 8px 10px;
    align-items: center;
  }

  .nav-item,
  .logout-btn {
    width: 44px;
    height: 44px;
    justify-content: center;
    padding: 0;
  }

  .sidebar-footer {
    display: flex;
    justify-content: center;
    padding: 10px;
  }

  .nav-dot {
    display: block;
  }

  .page-main {
    padding: 20px;
  }
}

/* <768：顶栏 48px + 悬浮磨砂胶囊底栏 */
@media (max-width: 767px) {
  .sidebar {
    display: none;
  }

  .mobile-header {
    display: flex;
    align-items: center;
    gap: 8px;
    height: calc(var(--app-mobile-header-height) + env(safe-area-inset-top, 0px));
    padding: env(safe-area-inset-top, 0px) calc(16px + env(safe-area-inset-right, 0px)) 0
      calc(16px + env(safe-area-inset-left, 0px));
    background: var(--app-glass-solid);
    border-bottom: 1px solid var(--app-border);
    position: sticky;
    top: 0;
    z-index: 20;
  }

  @supports (backdrop-filter: blur(12px)) {
    .mobile-header {
      background: var(--app-glass-bg);
      backdrop-filter: blur(16px);
      -webkit-backdrop-filter: blur(16px);
    }
  }

  .mobile-page-title {
    font-size: 16px;
    font-weight: 600;
    color: var(--app-text);
  }

  .cookie-banner {
    padding: 10px calc(14px + env(safe-area-inset-right, 0px)) 10px
      calc(14px + env(safe-area-inset-left, 0px));
  }

  .main-column.has-fixed-main:not(.is-feed-column) {
    height: auto;
    max-height: none;
    overflow: visible;
  }

  .page-main,
  .page-main.layout-standard,
  .page-main.layout-full,
  .page-main.layout-fixed {
    max-width: none;
    height: auto;
    max-height: none;
    overflow: visible;
    padding: 12px calc(12px + env(safe-area-inset-right, 0px))
      calc(var(--app-mobile-nav-height) + env(safe-area-inset-bottom, 0px) + 22px)
      calc(12px + env(safe-area-inset-left, 0px));
  }

  .page-main.layout-feed {
    padding: 0;
    height: 100dvh;
    max-height: 100dvh;
    overflow: hidden;
  }

  .mobile-nav-wrap {
    display: block;
    position: fixed;
    left: calc(8px + env(safe-area-inset-left, 0px));
    right: calc(8px + env(safe-area-inset-right, 0px));
    bottom: calc(8px + env(safe-area-inset-bottom, 0px));
    z-index: 30;
  }

  .mobile-nav-pill {
    position: relative;
    display: grid;
    grid-template-columns: repeat(var(--nav-count, 6), minmax(0, 1fr));
    padding: 4px;
    border-radius: var(--app-radius-pill);
    background: var(--app-glass-solid);
    border: 1px solid var(--app-border);
    box-shadow: var(--app-dialog-shadow);
  }

  @supports (backdrop-filter: blur(12px)) {
    .mobile-nav-pill {
      background: var(--app-glass-bg);
      backdrop-filter: blur(18px);
      -webkit-backdrop-filter: blur(18px);
    }
  }

  .mobile-nav-slider {
    position: absolute;
    top: 4px;
    left: 4px;
    width: calc((100% - 8px) / var(--nav-count, 6));
    height: calc(100% - 8px);
    border-radius: var(--app-radius-pill);
    background: var(--app-primary);
    transition: transform var(--app-spring);
    pointer-events: none;
    z-index: 0;
  }

  .mobile-nav-item {
    position: relative;
    z-index: 1;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 2px;
    min-width: 0;
    min-height: 46px;
    padding: 0 2px;
    color: var(--app-text-muted);
    font-size: 10.5px;
    font-weight: 500;
    white-space: nowrap;
    text-decoration: none;
    transition: color var(--app-transition);
  }

  .mobile-nav-item .el-icon {
    font-size: 17px;
  }

  .mobile-nav-item .nav-dot {
    display: block;
  }

  .mobile-nav-item.active {
    color: var(--app-primary-fg);
    font-weight: 600;
  }
}
</style>
