import { createRouter, createWebHistory } from 'vue-router'
import {
  appState,
  getSavedScrollPosition,
  loadAuthState,
  makeQuerySignature,
  refreshCookieBanner,
  saveScrollPosition,
} from '@/state/appState'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/setup',
      name: 'setup',
      component: () => import('@/views/SetupView.vue'),
      meta: { public: true, title: '首次设置' },
    },
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      meta: { public: true, title: '管理员登录' },
    },
    {
      path: '/',
      component: () => import('@/components/AppShell.vue'),
      children: [
        {
          path: '',
          name: 'dashboard',
          component: () => import('@/views/DashboardView.vue'),
          meta: { title: '概览', layout: 'standard' },
        },
        {
          path: 'subscriptions',
          name: 'subscriptions',
          component: () => import('@/views/SubscriptionsView.vue'),
          meta: { title: '博主订阅', layout: 'standard' },
        },
        {
          path: 'works',
          name: 'works',
          component: () => import('@/views/WorksView.vue'),
          meta: { title: '作品', layout: 'full' },
        },
        {
          path: 'feed',
          name: 'feed',
          component: () => import('@/views/FeedView.vue'),
          meta: { title: '抖音模式', layout: 'feed' },
        },
        {
          path: 'runs',
          name: 'runs',
          component: () => import('@/views/RunsView.vue'),
          meta: { title: '任务与日志', layout: 'fixed' },
        },
        {
          path: 'settings',
          name: 'settings',
          component: () => import('@/views/SettingsView.vue'),
          meta: { title: '系统设置', layout: 'standard' },
        },
      ],
    },
    {
      path: '/:pathMatch(.*)*',
      redirect: '/',
    },
  ],
  scrollBehavior(to, from, savedPosition) {
    if (to.name && to.name === from.name) {
      return false
    }
    if (savedPosition) {
      return savedPosition
    }
    const routeName = typeof to.name === 'string' ? to.name : ''
    if (routeName) {
      const sig = makeQuerySignature(to.query as Record<string, unknown>)
      const y = getSavedScrollPosition(routeName, sig)
      if (y > 0) {
        return { top: y }
      }
    }
    return { top: 0 }
  },
})

router.beforeEach(async (to, from) => {
  // 离开页面时连同当前筛选条件签名一起保存滚动位置
  if (typeof from.name === 'string' && from.name && from.name !== to.name) {
    const fromSig = makeQuerySignature(from.query as Record<string, unknown>)
    saveScrollPosition(from.name, window.scrollY || document.documentElement.scrollTop || 0, fromSig)
  }

  try {
    const auth = await loadAuthState()

    if (!auth.initialized) {
      if (to.name !== 'setup') {
        return { name: 'setup' }
      }
      return true
    }

    if (to.name === 'setup') {
      return auth.authenticated ? { name: 'dashboard' } : { name: 'login' }
    }

    if (!auth.authenticated) {
      if (to.name !== 'login') {
        return {
          name: 'login',
          query: to.fullPath && to.fullPath !== '/' ? { redirect: to.fullPath } : undefined,
        }
      }
      return true
    }

    if (to.name === 'login') {
      return { name: 'dashboard' }
    }

    return true
  } catch {
    return true
  }
})

router.afterEach((to, from) => {
  if (from.name && from.name !== to.name && !from.meta.public) {
    appState.hasInAppHistory = true
  }
  const pageTitle = typeof to.meta.title === 'string' ? to.meta.title : ''
  document.title = pageTitle ? `${pageTitle} - 抖音订阅下载器` : '抖音订阅下载器'

  if (!to.meta.public && appState.auth?.authenticated) {
    void refreshCookieBanner()
  }
})

export default router
