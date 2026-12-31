import { describe, expect, it, vi } from 'vitest'
import {
  advanceFeedQueue,
  canAdvanceQueue,
  canRetreatQueue,
  canReuseStandbySlot,
  computeProgressRatio,
  createFeedQueue,
  GALLERY_AUTO_ADVANCE_MS,
  getAutoAdvanceDelayMs,
  getCurrentWorkId,
  getNextWorkId,
  getPreloadableFirstVideoFile,
  getPrevWorkId,
  isNearScreenEdge,
  LIVE_IMAGE_AUTO_ADVANCE_MS,
  mapGestureDelta,
  nextFileIndex,
  parseStoredVolume,
  prevFileIndex,
  removeIdFromQueue,
  resolveGestureAxis,
  resolveTouchStartAction,
  resolveUnmutedVolume,
  retreatFeedQueue,
  shouldCommitSwipe,
  shouldSkipWorkOnDetailResult,
  shouldSyncVideoPauseEvent,
  shuffleIds,
  WheelGestureGate,
} from '@/utils/feedLogic'
import { FeedVideoPool } from '@/utils/feedVideoPool'

function makeDeterministicRng(seed = 1) {
  let s = seed
  return () => {
    s = (s * 16807) % 2147483647
    return (s - 1) / 2147483646
  }
}

describe('feedLogic - 洗牌与队列推进', () => {
  it('shuffleIds 返回新数组且包含相同元素不重复', () => {
    const input = [1, 2, 3, 4, 5, 6]
    const out = shuffleIds(input, makeDeterministicRng(42))
    expect(out).not.toBe(input)
    expect(input).toEqual([1, 2, 3, 4, 5, 6])
    expect([...out].sort((a, b) => a - b)).toEqual(input)
    expect(out).not.toEqual(input)
  })

  it('随机模式放完一轮后重新洗牌，且尽量避免与上一个重复', () => {
    const rng = makeDeterministicRng(7)
    let state = createFeedQueue([10, 20, 30], 'random', rng)
    expect(state.round).toBe(1)
    expect(canRetreatQueue(state)).toBe(false)
    expect(canAdvanceQueue(state)).toBe(true)

    const seenFirstRound: number[] = [getCurrentWorkId(state)!]
    let step = advanceFeedQueue(state, rng)
    state = step.state
    expect(step.wrappedRound).toBe(false)
    seenFirstRound.push(getCurrentWorkId(state)!)

    step = advanceFeedQueue(state, rng)
    state = step.state
    seenFirstRound.push(getCurrentWorkId(state)!)
    expect(new Set(seenFirstRound).size).toBe(3)

    const lastOfRound1 = getCurrentWorkId(state)
    const wrap = advanceFeedQueue(state, rng)
    expect(wrap.wrappedRound).toBe(true)
    expect(wrap.reachedEnd).toBe(false)
    expect(wrap.state.round).toBe(2)
    expect(wrap.state.index).toBe(0)
    expect(getCurrentWorkId(wrap.state)).not.toBe(lastOfRound1)
  })

  it('最新模式按原顺序播放，到底后停止且可回退', () => {
    let state = createFeedQueue([101, 102], 'latest')
    expect(getCurrentWorkId(state)).toBe(101)
    expect(getPrevWorkId(state)).toBeNull()
    expect(getNextWorkId(state)).toBe(102)

    const s1 = advanceFeedQueue(state)
    state = s1.state
    expect(getCurrentWorkId(state)).toBe(102)
    expect(canAdvanceQueue(state)).toBe(false)

    const s2 = advanceFeedQueue(state)
    expect(s2.reachedEnd).toBe(true)
    expect(getCurrentWorkId(s2.state)).toBe(102)

    const back = retreatFeedQueue(state)
    expect(back.moved).toBe(true)
    expect(getCurrentWorkId(back.state)).toBe(101)
  })

  it('removeIdFromQueue 移除失效作品时正确维护索引', () => {
    let state = createFeedQueue([1, 2, 3, 4], 'latest')
    state = advanceFeedQueue(state).state // index=1 -> id=2
    // 移除当前项 2，索引应指向 3
    state = removeIdFromQueue(state, 2)
    expect(state.queue).toEqual([1, 3, 4])
    expect(getCurrentWorkId(state)).toBe(3)

    // 移除前面项 1，当前项仍是 3
    state = removeIdFromQueue(state, 1)
    expect(state.queue).toEqual([3, 4])
    expect(getCurrentWorkId(state)).toBe(3)

    // 移除全部
    state = removeIdFromQueue(state, 3)
    state = removeIdFromQueue(state, 4)
    expect(state.queue).toEqual([])
    expect(getCurrentWorkId(state)).toBeNull()
  })

  it('shouldSkipWorkOnDetailResult 仅跳过 404 或非 completed，网络错误不跳过', () => {
    expect(shouldSkipWorkOnDetailResult({ httpStatus: 404 })).toBe(true)
    expect(shouldSkipWorkOnDetailResult({ workStatus: 'deleted' })).toBe(true)
    expect(shouldSkipWorkOnDetailResult({ workStatus: 'failed' })).toBe(true)
    expect(shouldSkipWorkOnDetailResult({ workStatus: 'completed' })).toBe(false)
    expect(shouldSkipWorkOnDetailResult({ httpStatus: 500 })).toBe(false)
    expect(shouldSkipWorkOnDetailResult({})).toBe(false)
  })
})

describe('feedLogic - 手势映射、边缘保护与进度条', () => {
  it('未旋转与顺时针旋转 90° 的手势位移映射正确', () => {
    expect(mapGestureDelta(30, -50, false)).toEqual({ vx: 30, vy: -50 })
    // 顺时针 90° 后：物理向右(+dx)对应视觉向上(-vy)，物理向下(+dy)对应视觉向右(+vx)
    expect(mapGestureDelta(80, 15, true)).toEqual({ vx: 15, vy: -80 })
    expect(mapGestureDelta(-60, -20, true)).toEqual({ vx: -20, vy: 60 })
  })

  it('isNearScreenEdge 检测左右 24px 边缘保护区', () => {
    expect(isNearScreenEdge(10, 390)).toBe(true)
    expect(isNearScreenEdge(24, 390)).toBe(true)
    expect(isNearScreenEdge(25, 390)).toBe(false)
    expect(isNearScreenEdge(366, 390)).toBe(true)
    expect(isNearScreenEdge(200, 390)).toBe(false)
  })

  it('resolveGestureAxis 与 shouldCommitSwipe 判定准确', () => {
    expect(resolveGestureAxis(3, 4)).toBe('none')
    expect(resolveGestureAxis(5, -20)).toBe('vertical')
    expect(resolveGestureAxis(24, -10)).toBe('horizontal')

    // 超过 20% 高度提交
    expect(shouldCommitSwipe(-200, -0.1, 800)).toBe(1)
    expect(shouldCommitSwipe(200, 0.1, 800)).toBe(-1)
    // 短距离但快速轻扫提交
    expect(shouldCommitSwipe(-40, -0.6, 800)).toBe(1)
    // 距离不足且速度慢 -> 回弹
    expect(shouldCommitSwipe(-50, -0.1, 800)).toBe(0)
  })

  it('computeProgressRatio 支持未旋转与旋转 90° 后的进度条坐标', () => {
    expect(
      computeProgressRatio(150, 700, { left: 50, top: 690, width: 200, height: 20 }, false),
    ).toBeCloseTo(0.5)
    // 顺时针 90° 后，进度条视觉左端在 rect.top，右端在 rect.bottom
    expect(
      computeProgressRatio(20, 250, { left: 10, top: 100, width: 24, height: 600 }, true),
    ).toBeCloseTo(0.25)
    // 越界裁剪到 [0, 1]
    expect(
      computeProgressRatio(0, 999, { left: 10, top: 100, width: 24, height: 600 }, true),
    ).toBe(1)
  })
})

describe('feedLogic - 图集与实况轮播切换', () => {
  it('nextFileIndex / prevFileIndex 循环正确', () => {
    expect(nextFileIndex(0, 3)).toBe(1)
    expect(nextFileIndex(2, 3)).toBe(0)
    expect(prevFileIndex(0, 3)).toBe(2)
    expect(nextFileIndex(0, 1)).toBe(0)
  })

  it('getAutoAdvanceDelayMs 区分图集、实况图片、实况视频和缺失文件', () => {
    expect(getAutoAdvanceDelayMs('gallery', { mime: 'image/jpeg', exists: true }, 3)).toBe(
      GALLERY_AUTO_ADVANCE_MS,
    )
    expect(getAutoAdvanceDelayMs('live_photo', { mime: 'image/jpeg', exists: true }, 2)).toBe(
      LIVE_IMAGE_AUTO_ADVANCE_MS,
    )
    expect(getAutoAdvanceDelayMs('live_photo', { mime: 'video/mp4', exists: true }, 2)).toBeNull()
    expect(getAutoAdvanceDelayMs('video', { mime: 'video/mp4', exists: true }, 1)).toBeNull()
    expect(getAutoAdvanceDelayMs('gallery', { mime: 'image/jpeg', exists: false }, 3)).toBeNull()
  })
})

describe('FeedVideoPool - 固定 2 个 video 元素复用', () => {
  it('创建固定 2 个无 controls 且带 playsinline 的 video 元素，切换不重建', () => {
    const pool = new FeedVideoPool()
    const [s0, s1] = pool.ensureCreated()
    expect(s0.el).toBeInstanceOf(HTMLVideoElement)
    expect(s1.el).toBeInstanceOf(HTMLVideoElement)
    expect(s0.el).not.toBe(s1.el)
    expect(s0.el.controls).toBe(false)
    expect(s0.el.hasAttribute('playsinline')).toBe(true)
    expect(s1.el.controls).toBe(false)

    const hostA = document.createElement('div')
    const hostB = document.createElement('div')
    pool.attachSlot(s0, hostA)
    pool.attachSlot(s1, hostB)
    expect(hostA.firstChild).toBe(s0.el)
    expect(hostB.firstChild).toBe(s1.el)

    // 绑定与交换槽位不创建新元素
    const loadSpy = vi.spyOn(s0.el, 'load').mockImplementation(() => {})
    const pauseSpy = vi.spyOn(s0.el, 'pause').mockImplementation(() => {})
    pool.bindSource(s0, 101, '/api/v1/works/101/files/0', { loop: true, preload: 'auto' })
    expect(s0.el.loop).toBe(true)
    expect(pool.getActiveSlot().el).toBe(s0.el)

    const swapped = pool.swapActiveSlot()
    expect(swapped.el).toBe(s1.el)
    expect(pool.getStandbySlot().el).toBe(s0.el)

    pool.releaseAll()
    expect(hostA.childElementCount).toBe(0)
    expect(hostB.childElementCount).toBe(0)
    loadSpy.mockRestore()
    pauseSpy.mockRestore()
  })

  it('问题9：静音不触发 play；已暂停时开声音不恢复播放；解锁备用视频同步 pause', () => {
    const pool = new FeedVideoPool()
    const [active, standby] = pool.ensureCreated()
    const load0 = vi.spyOn(active.el, 'load').mockImplementation(() => {})
    const pause0 = vi.spyOn(active.el, 'pause').mockImplementation(() => {})
    const play0 = vi.spyOn(active.el, 'play').mockResolvedValue(undefined)
    const load1 = vi.spyOn(standby.el, 'load').mockImplementation(() => {})
    const pause1 = vi.spyOn(standby.el, 'pause').mockImplementation(() => {})
    const play1 = vi.spyOn(standby.el, 'play').mockResolvedValue(undefined)

    pool.bindSource(active, 101, '/api/v1/works/101/files/0')
    pool.bindSource(standby, 102, '/api/v1/works/102/files/0')
    play0.mockClear()
    play1.mockClear()
    pause0.mockClear()
    pause1.mockClear()

    // 关闭声音：不应对当前或备用调用 play()
    pool.unlockInUserGesture({ preferMuted: true, volume: 1, isPaused: false })
    expect(active.el.muted).toBe(true)
    expect(standby.el.muted).toBe(true)
    expect(play0).not.toHaveBeenCalled()
    expect(play1).not.toHaveBeenCalled()

    // 用户处于暂停态时点开声音：当前视频不恢复播放；备用视频同步 play 后立刻同步 pause
    pool.unlockInUserGesture({ preferMuted: false, volume: 0.8, isPaused: true })
    expect(active.el.muted).toBe(false)
    expect(active.el.volume).toBeCloseTo(0.8)
    expect(play0).not.toHaveBeenCalled()
    expect(play1).toHaveBeenCalledTimes(1)
    expect(pause1).toHaveBeenCalledTimes(1)

    pool.releaseAll()
    load0.mockRestore()
    pause0.mockRestore()
    play0.mockRestore()
    load1.mockRestore()
    pause1.mockRestore()
    play1.mockRestore()
  })
})

describe('回归测试 - 验收问题 #1/#2/#4/#5/#7', () => {
  it('问题1：未存过音量时默认为 1；存过 0 后取消静音应恢复可听见音量', () => {
    expect(parseStoredVolume(null)).toBe(1)
    expect(parseStoredVolume('')).toBe(1)
    expect(parseStoredVolume('invalid')).toBe(1)
    expect(parseStoredVolume('0')).toBe(0)
    expect(parseStoredVolume('0.6')).toBeCloseTo(0.6)

    expect(resolveUnmutedVolume(0, 0)).toBe(1)
    expect(resolveUnmutedVolume(0, 0.7)).toBeCloseTo(0.7)
    expect(resolveUnmutedVolume(0.4, 0.7)).toBeCloseTo(0.4)
  })

  it('问题2：切换过程或清空 src 触发的原生 pause 不改写 isPaused，仅切后台时同步', () => {
    expect(
      shouldSyncVideoPauseEvent({ isSwitching: true, hasSrc: true, ended: false, pageHidden: false }),
    ).toBe(false)
    expect(
      shouldSyncVideoPauseEvent({ isSwitching: false, hasSrc: false, ended: false, pageHidden: false }),
    ).toBe(false)
    expect(
      shouldSyncVideoPauseEvent({ isSwitching: false, hasSrc: true, ended: false, pageHidden: false }),
    ).toBe(false)
    expect(
      shouldSyncVideoPauseEvent({ isSwitching: false, hasSrc: true, ended: false, pageHidden: true }),
    ).toBe(true)
  })

  it('问题4：滑动途中放上第二根手指应取消并回弹；切换提交动画期间忽略新手势', () => {
    expect(
      resolveTouchStartAction({
        detailOpen: false,
        isCommitting: false,
        touchCount: 2,
        clientX: 200,
        viewportWidth: 390,
        hasActiveOffset: true,
      }),
    ).toBe('cancel_and_reset')

    expect(
      resolveTouchStartAction({
        detailOpen: false,
        isCommitting: true,
        touchCount: 1,
        clientX: 200,
        viewportWidth: 390,
        hasActiveOffset: true,
      }),
    ).toBe('ignore')

    expect(
      resolveTouchStartAction({
        detailOpen: false,
        isCommitting: false,
        touchCount: 1,
        clientX: 200,
        viewportWidth: 390,
        hasActiveOffset: false,
      }),
    ).toBe('start')
  })

  it('问题5：触控板/滚轮约 1 秒内 14 次连续惯性滚动只触发 1 次切换，停稳后才接受下一次', () => {
    const gate = new WheelGestureGate(220, 6)
    const fired: number[] = []
    // 模拟 14 次间隔 75ms 的惯性滚动（持续约 1 秒）
    for (let i = 0; i < 14; i++) {
      const dir = gate.consume(25, i * 75)
      if (dir !== 0) fired.push(dir)
    }
    expect(fired).toEqual([1])

    // 停稳 250ms 后再次滚动，应正常触发下一次
    expect(gate.consume(-20, 13 * 75 + 250)).toBe(-1)
  })

  it('问题7：仅当首项 files[0] 是视频才预加载，复用时必须同时核对 workId 与 fileUrl', () => {
    const livePhotoFirstImage = {
      id: 103,
      files: [
        { index: 0, name: 'a.jpg', mime: 'image/jpeg', size_bytes: 10, url: '/api/v1/works/103/files/0', exists: true, width: null, height: null, codec: null, source: null },
        { index: 1, name: 'b.mp4', mime: 'video/mp4', size_bytes: 20, url: '/api/v1/works/103/files/1', exists: true, width: null, height: null, codec: null, source: null },
      ],
    }
    const normalVideo = {
      id: 101,
      files: [
        { index: 0, name: 'a.mp4', mime: 'video/mp4', size_bytes: 20, url: '/api/v1/works/101/files/0', exists: true, width: null, height: null, codec: null, source: null },
      ],
    }

    expect(getPreloadableFirstVideoFile(livePhotoFirstImage)).toBeNull()
    expect(getPreloadableFirstVideoFile(normalVideo)?.url).toBe('/api/v1/works/101/files/0')

    // 即使备用槽误装了 103 的第 2 项视频，也不得复用提前播放
    expect(
      canReuseStandbySlot({ workId: 103, fileUrl: '/api/v1/works/103/files/1' }, livePhotoFirstImage),
    ).toBe(false)
    // id 相同但 fileUrl 不同也不得复用
    expect(
      canReuseStandbySlot({ workId: 101, fileUrl: '/api/v1/works/101/files/1' }, normalVideo),
    ).toBe(false)
    // id 和首项视频 url 完全一致才允许复用
    expect(
      canReuseStandbySlot({ workId: 101, fileUrl: '/api/v1/works/101/files/0' }, normalVideo),
    ).toBe(true)
  })
})
