import { createApp } from 'vue'
import { ElMessage } from 'element-plus'
import 'element-plus/es/components/message/style/css'
import 'element-plus/es/components/message-box/style/css'
import 'element-plus/theme-chalk/dark/css-vars.css'
import '@/styles/main.css'
import App from './App.vue'
import router from './router'
import { setAuthRedirectHandler } from '@/api/client'
import { clearAuthState, initSystemThemeSync, appState } from '@/state/appState'
import { initMobileZoomGuard } from '@/utils/mobileViewport'

initSystemThemeSync()
initMobileZoomGuard()

let redirecting = false
setAuthRedirectHandler((reason) => {
  if (redirecting) return
  if (reason === 'not_initialized') {
    appState.auth = { initialized: false, authenticated: false, disclaimer: appState.auth?.disclaimer || '' }
    appState.authLoaded = true
    if (router.currentRoute.value.name !== 'setup') {
      redirecting = true
      void router.replace({ name: 'setup' }).finally(() => {
        redirecting = false
      })
    }
    return
  }

  if (reason === 'unauthorized') {
    clearAuthState()
    const current = router.currentRoute.value
    if (current.name !== 'login' && current.name !== 'setup') {
      redirecting = true
      ElMessage.warning('登录状态已过期，请重新登录。')
      const redirect = current.fullPath && current.fullPath !== '/' ? current.fullPath : undefined
      void router
        .replace({ name: 'login', query: redirect ? { redirect } : undefined })
        .finally(() => {
          redirecting = false
        })
    }
  }
})

const app = createApp(App)
app.use(router)
app.mount('#app')
