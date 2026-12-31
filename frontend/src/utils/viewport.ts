import { onMounted, onUnmounted, ref, type Ref } from 'vue'

export function useMediaQuery(query: string): Ref<boolean> {
  const matches = ref(false)
  let mql: MediaQueryList | null = null

  const update = () => {
    matches.value = mql ? mql.matches : false
  }

  onMounted(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return
    mql = window.matchMedia(query)
    update()
    mql.addEventListener('change', update)
  })

  onUnmounted(() => {
    mql?.removeEventListener('change', update)
    mql = null
  })

  return matches
}

export function useIsMobile(): Ref<boolean> {
  return useMediaQuery('(max-width: 767px)')
}

/**
 * 抖音模式专用的手机布局判定：覆盖竖屏手机及横放手机（如 844×390），
 * 不影响其他页面的 767px 断点。
 */
export const FEED_MOBILE_MEDIA_QUERY =
  '(max-width: 767px), (max-height: 500px) and (max-width: 960px)'

export function useIsFeedMobile(): Ref<boolean> {
  return useMediaQuery(FEED_MOBILE_MEDIA_QUERY)
}

export function isFeedMobileViewport(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return false
  return window.matchMedia(FEED_MOBILE_MEDIA_QUERY).matches
}
