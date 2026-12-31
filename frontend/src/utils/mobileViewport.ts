/**
 * 手机端缩放拦截、独立窗口检测与安全全屏工具。
 * 仅在触屏设备上拦截双指手势，不影响桌面端缩放。
 */

export function isTouchDevice(): boolean {
  if (typeof window === 'undefined') return false
  if (typeof window.matchMedia === 'function' && window.matchMedia('(pointer: coarse)').matches) {
    return true
  }
  return 'ontouchstart' in window || (typeof navigator !== 'undefined' && navigator.maxTouchPoints > 0)
}

export function isStandaloneDisplayMode(): boolean {
  if (typeof window === 'undefined') return false
  const byMedia =
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(display-mode: standalone)').matches
  const byNavigator = Boolean((window.navigator as { standalone?: boolean }).standalone)
  return byMedia || byNavigator
}

export function initMobileZoomGuard(): () => void {
  if (typeof document === 'undefined' || !isTouchDevice()) {
    return () => {}
  }

  const preventGesture = (e: Event) => {
    e.preventDefault()
  }

  const preventMultiTouchMove = (e: TouchEvent) => {
    if (e.touches.length > 1) {
      e.preventDefault()
    }
  }

  document.addEventListener('gesturestart', preventGesture, { passive: false })
  document.addEventListener('gesturechange', preventGesture, { passive: false })
  document.addEventListener('touchmove', preventMultiTouchMove, { passive: false })

  return () => {
    document.removeEventListener('gesturestart', preventGesture)
    document.removeEventListener('gesturechange', preventGesture)
    document.removeEventListener('touchmove', preventMultiTouchMove)
  }
}

export function canUseFullscreen(): boolean {
  if (typeof document === 'undefined') return false
  const doc = document as Document & { webkitFullscreenEnabled?: boolean }
  const el = document.documentElement as HTMLElement & { webkitRequestFullscreen?: () => Promise<void> | void }
  return Boolean(
    (doc.fullscreenEnabled || doc.webkitFullscreenEnabled) &&
      (typeof el.requestFullscreen === 'function' || typeof el.webkitRequestFullscreen === 'function'),
  )
}

export function getFullscreenElement(): Element | null {
  if (typeof document === 'undefined') return null
  const doc = document as Document & { webkitFullscreenElement?: Element | null }
  return doc.fullscreenElement ?? doc.webkitFullscreenElement ?? null
}

/** 必须在用户点击的同步调用栈内触发；失败静默忽略。 */
export function requestElementFullscreen(el: HTMLElement | null): void {
  if (!el) return
  const target = el as HTMLElement & { webkitRequestFullscreen?: () => Promise<void> | void }
  try {
    if (typeof target.requestFullscreen === 'function') {
      const result = target.requestFullscreen()
      if (result && typeof result.catch === 'function') {
        void result.catch(() => {})
      }
    } else if (typeof target.webkitRequestFullscreen === 'function') {
      const result = target.webkitRequestFullscreen()
      if (result && typeof result.catch === 'function') {
        void result.catch(() => {})
      }
    }
  } catch {
    // 浏览器拒绝或不支持时保持页面内铺满，不报错
  }
}

export function exitElementFullscreen(): void {
  if (typeof document === 'undefined' || !getFullscreenElement()) return
  const doc = document as Document & { webkitExitFullscreen?: () => Promise<void> | void }
  try {
    if (typeof doc.exitFullscreen === 'function') {
      const result = doc.exitFullscreen()
      if (result && typeof result.catch === 'function') {
        void result.catch(() => {})
      }
    } else if (typeof doc.webkitExitFullscreen === 'function') {
      const result = doc.webkitExitFullscreen()
      if (result && typeof result.catch === 'function') {
        void result.catch(() => {})
      }
    }
  } catch {
    // 忽略退出全屏错误
  }
}
