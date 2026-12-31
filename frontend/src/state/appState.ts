import { reactive } from 'vue'
import { api } from '@/api/endpoints'
import type { AuthState, CookieList, CookieSummary } from '@/api/types'
import { isActiveRunStatus } from '@/utils/format'

export type ThemeMode = 'system' | 'light' | 'dark'

const THEME_STORAGE_KEY = 'dy_theme_mode'

function readStoredThemeMode(): ThemeMode {
  if (typeof window === 'undefined') return 'system'
  try {
    const val = window.localStorage.getItem(THEME_STORAGE_KEY)
    if (val === 'light' || val === 'dark' || val === 'system') return val
  } catch {
    // 忽略存储限制
  }
  return 'system'
}

export const appState = reactive<{
  auth: AuthState | null
  authLoaded: boolean
  cookie: CookieSummary | null
  hasActiveRun: boolean
  themeMode: ThemeMode
  isDark: boolean
  hasInAppHistory: boolean
}>({
  auth: null,
  authLoaded: false,
  cookie: null,
  hasActiveRun: false,
  themeMode: readStoredThemeMode(),
  isDark: false,
  hasInAppHistory: false,
})

// 页面滚动位置与筛选条件记忆（按筛选条件签名区分）
interface SavedScrollEntry {
  y: number
  filterSig: string
}

const scrollPositions = new Map<string, SavedScrollEntry>()
const savedRouteQueries = new Map<string, Record<string, string>>()

export function makeQuerySignature(query: Record<string, unknown>): string {
  const keys = Object.keys(query)
    .filter((k) => query[k] !== undefined && query[k] !== null && query[k] !== '')
    .sort()
  return keys.map((k) => `${k}=${String(query[k])}`).join('&')
}

export function saveScrollPosition(routeName: string, y: number, filterSig = ''): void {
  scrollPositions.set(routeName, {
    y: Math.max(0, Math.round(y)),
    filterSig,
  })
}

export function getSavedScrollPosition(routeName: string, currentFilterSig?: string): number {
  const entry = scrollPositions.get(routeName)
  if (!entry) return 0
  // 只有筛选条件与离开时相同才恢复，否则回顶部
  if (currentFilterSig !== undefined && entry.filterSig !== currentFilterSig) {
    return 0
  }
  return entry.y
}

export function saveRouteQuery(routeName: string, query: Record<string, string>): void {
  savedRouteQueries.set(routeName, { ...query })
}

export function getSavedRouteQuery(routeName: string): Record<string, string> | null {
  const found = savedRouteQueries.get(routeName)
  return found ? { ...found } : null
}

export function summarizeCookieList(list: CookieList): CookieSummary {
  const items = list.items
  const enabledItems = items.filter((c) => c.enabled)
  const invalidCount = enabledItems.filter((c) => c.status === 'invalid').length
  const activeItem = items.find((c) => c.active) || enabledItems[0] || null

  let status: CookieSummary['status']
  if (enabledItems.length === 0) {
    status = 'missing'
  } else if (invalidCount === enabledItems.length) {
    status = 'invalid'
  } else {
    status = activeItem?.status ?? 'unverified'
  }

  return {
    status,
    total: items.length,
    enabled: enabledItems.length,
    invalid: invalidCount,
    active: activeItem ? { id: activeItem.id, name: activeItem.name } : null,
    message: activeItem?.message ?? null,
  }
}

export async function loadAuthState(force = false): Promise<AuthState> {
  if (!force && appState.authLoaded && appState.auth) {
    return appState.auth
  }
  const state = await api.getAuthState()
  appState.auth = state
  appState.authLoaded = true
  return state
}

export function clearAuthState(): void {
  if (appState.auth) {
    appState.auth = { ...appState.auth, authenticated: false }
  }
  appState.cookie = null
  appState.hasActiveRun = false
}

export async function refreshCookieBanner(): Promise<CookieSummary | null> {
  if (!appState.auth?.authenticated) return null
  try {
    const dash = await api.getDashboard()
    appState.cookie = dash.cookie
    appState.hasActiveRun = Boolean(dash.current_run && isActiveRunStatus(dash.current_run.status))
    return dash.cookie
  } catch {
    return null
  }
}

export function setCookieBanner(info: CookieSummary): void {
  appState.cookie = info
}

export function setActiveRunFlag(active: boolean): void {
  appState.hasActiveRun = active
}

function applyTheme() {
  if (typeof window === 'undefined') return
  const prefersDark = Boolean(
    window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches,
  )
  const dark =
    appState.themeMode === 'dark'
      ? true
      : appState.themeMode === 'light'
        ? false
        : prefersDark
  appState.isDark = dark
  document.documentElement.classList.toggle('dark', dark)
  document.documentElement.style.colorScheme = dark ? 'dark' : 'light'
}

export function setThemeMode(mode: ThemeMode): void {
  appState.themeMode = mode
  try {
    window.localStorage.setItem(THEME_STORAGE_KEY, mode)
  } catch {
    // 忽略存储限制
  }
  applyTheme()
}

export function initSystemThemeSync(): () => void {
  applyTheme()
  if (typeof window === 'undefined' || !window.matchMedia) {
    return () => {}
  }
  const media = window.matchMedia('(prefers-color-scheme: dark)')
  const listener = () => {
    if (appState.themeMode === 'system') {
      applyTheme()
    }
  }
  media.addEventListener('change', listener)
  return () => media.removeEventListener('change', listener)
}
