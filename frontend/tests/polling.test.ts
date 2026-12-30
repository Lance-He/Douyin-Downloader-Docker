import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createSerialPoller } from '@/utils/polling'

function setDocumentHidden(hidden: boolean) {
  Object.defineProperty(document, 'hidden', {
    configurable: true,
    get: () => hidden,
  })
  document.dispatchEvent(new Event('visibilitychange'))
}

describe('createSerialPoller 轮询启停与页面可见性', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    setDocumentHidden(false)
  })

  afterEach(() => {
    vi.useRealTimers()
    setDocumentHidden(false)
  })

  it('请求进行中调用 triggerNow，结束后立即再执行一次，不等下一个周期', async () => {
    let release!: () => void
    const task = vi
      .fn<() => Promise<void>>()
      .mockImplementationOnce(() => new Promise<void>((resolve) => (release = resolve)))
      .mockResolvedValue(undefined)
    const poller = createSerialPoller({ task, getIntervalMs: () => 15000 })
    poller.start()
    poller.triggerNow()
    poller.triggerNow()
    expect(task).toHaveBeenCalledTimes(1)
    release()
    await vi.advanceTimersByTimeAsync(0)
    expect(task).toHaveBeenCalledTimes(2)
    await vi.advanceTimersByTimeAsync(14000)
    expect(task).toHaveBeenCalledTimes(2)
    poller.stop()
  })

  it('串行等待上一次请求完成后再调度下一次，避免堆积', async () => {
    let resolveFirst!: () => void
    let calls = 0
    const task = vi.fn(() => {
      calls += 1
      if (calls === 1) {
        return new Promise<void>((resolve) => {
          resolveFirst = resolve
        })
      }
      return Promise.resolve()
    })

    const poller = createSerialPoller({
      task,
      getIntervalMs: () => 2000,
    })

    poller.start()
    expect(task).toHaveBeenCalledTimes(1)

    // 即使过了 10 秒，第一次请求未完成也不应发起第二次
    await vi.advanceTimersByTimeAsync(10000)
    expect(task).toHaveBeenCalledTimes(1)

    resolveFirst()
    await Promise.resolve()

    await vi.advanceTimersByTimeAsync(1999)
    expect(task).toHaveBeenCalledTimes(1)

    await vi.advanceTimersByTimeAsync(1)
    expect(task).toHaveBeenCalledTimes(2)

    poller.stop()
  })

  it('页面不可见时暂停轮询，恢复可见后立即刷新并继续', async () => {
    const task = vi.fn().mockResolvedValue(undefined)
    const poller = createSerialPoller({
      task,
      getIntervalMs: () => 2000,
    })

    poller.start()
    await Promise.resolve()
    expect(task).toHaveBeenCalledTimes(1)

    // 切换为不可见
    setDocumentHidden(true)
    await vi.advanceTimersByTimeAsync(20000)
    expect(task).toHaveBeenCalledTimes(1)

    // 恢复可见
    setDocumentHidden(false)
    await Promise.resolve()
    expect(task).toHaveBeenCalledTimes(2)

    await vi.advanceTimersByTimeAsync(2000)
    expect(task).toHaveBeenCalledTimes(3)

    poller.stop()
  })

  it('stop 后停止后续轮询并中止进行中的请求', async () => {
    let aborted = false
    const task = vi.fn((signal: AbortSignal) => {
      signal.addEventListener('abort', () => {
        aborted = true
      })
      return new Promise<void>(() => {})
    })

    const poller = createSerialPoller({
      task,
      getIntervalMs: () => 2000,
    })

    poller.start()
    expect(poller.isRunning()).toBe(true)

    poller.stop()
    expect(poller.isRunning()).toBe(false)
    expect(aborted).toBe(true)

    await vi.advanceTimersByTimeAsync(10000)
    expect(task).toHaveBeenCalledTimes(1)
  })
})
