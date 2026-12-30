export interface SerialPollerOptions {
  /** 返回下一次轮询的等待毫秒数，或直接由 getInterval 决定 */
  task: (signal: AbortSignal) => Promise<void> | void
  getIntervalMs: () => number
  /** 启动时是否立即执行一次，默认 true */
  immediate?: boolean
}

export interface SerialPoller {
  start: () => void
  stop: () => void
  triggerNow: () => void
  isRunning: () => boolean
}

/**
 * 串行 setTimeout 轮询器：
 * - 永远等上一次请求结束后再安排下一次，避免请求堆积
 * - 页面不可见（document.hidden）时暂停，回到可见时立即刷新一次并恢复调度
 * - 调用 stop() 时取消定时器并中止正在进行的请求
 */
export function createSerialPoller(options: SerialPollerOptions): SerialPoller {
  let active = false
  let timerId: ReturnType<typeof setTimeout> | null = null
  let inFlight = false
  let rerunRequested = false
  let controller: AbortController | null = null
  let visibilityBound = false

  const clearTimer = () => {
    if (timerId !== null) {
      clearTimeout(timerId)
      timerId = null
    }
  }

  const scheduleNext = () => {
    if (!active) return
    if (typeof document !== 'undefined' && document.hidden) return
    clearTimer()
    const delay = Math.max(500, options.getIntervalMs())
    timerId = setTimeout(() => {
      timerId = null
      void runOnce()
    }, delay)
  }

  const runOnce = async () => {
    if (!active || inFlight) return
    if (typeof document !== 'undefined' && document.hidden) return

    inFlight = true
    controller = new AbortController()
    try {
      await options.task(controller.signal)
    } catch {
      // 错误由调用方自行处理，不中断后续轮询
    } finally {
      inFlight = false
      controller = null
      if (active && !(typeof document !== 'undefined' && document.hidden)) {
        if (rerunRequested) {
          rerunRequested = false
          void runOnce()
        } else {
          scheduleNext()
        }
      }
    }
  }

  const handleVisibilityChange = () => {
    if (!active) return
    if (document.hidden) {
      clearTimer()
      controller?.abort()
    } else {
      clearTimer()
      void runOnce()
    }
  }

  const bindVisibility = () => {
    if (!visibilityBound && typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', handleVisibilityChange)
      visibilityBound = true
    }
  }

  const unbindVisibility = () => {
    if (visibilityBound && typeof document !== 'undefined') {
      document.removeEventListener('visibilitychange', handleVisibilityChange)
      visibilityBound = false
    }
  }

  return {
    start() {
      if (active) return
      active = true
      bindVisibility()
      if (typeof document !== 'undefined' && document.hidden) {
        return
      }
      if (options.immediate !== false) {
        void runOnce()
      } else {
        scheduleNext()
      }
    },
    stop() {
      active = false
      rerunRequested = false
      clearTimer()
      controller?.abort()
      controller = null
      unbindVisibility()
    },
    triggerNow() {
      if (!active) return
      if (typeof document !== 'undefined' && document.hidden) return
      clearTimer()
      if (inFlight) {
        // 正在请求旧内容：结束后立即再执行一次，而不是等下一个周期（空闲时长达 15 秒）
        rerunRequested = true
      } else {
        void runOnce()
      }
    },
    isRunning() {
      return active
    },
  }
}
