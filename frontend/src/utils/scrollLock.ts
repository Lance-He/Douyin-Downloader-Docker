let lockCount = 0
let savedScrollY = 0

/**
 * 引用计数滚动锁：打开弹窗/抽屉/查看器时禁止外层页面滚动，全部关闭后恢复原位置。
 */
export function lockPageScroll(): () => void {
  if (typeof window === 'undefined' || typeof document === 'undefined') {
    return () => {}
  }

  let released = false
  if (lockCount === 0) {
    savedScrollY = window.scrollY || document.documentElement.scrollTop || 0
    document.body.classList.add('app-scroll-locked')
  }
  lockCount += 1

  return () => {
    if (released) return
    released = true
    lockCount = Math.max(0, lockCount - 1)
    if (lockCount === 0) {
      document.body.classList.remove('app-scroll-locked')
      // 保持原滚动位置不被浏览器意外重置
      if (Math.abs((window.scrollY || 0) - savedScrollY) > 1) {
        window.scrollTo(0, savedScrollY)
      }
    }
  }
}
