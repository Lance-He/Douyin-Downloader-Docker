import type { WorkDetail, WorkFile, WorkStatus } from '@/api/types'

export type FeedSortMode = 'random' | 'latest'

export interface FeedQueueState {
  order: FeedSortMode
  rawIds: number[]
  queue: number[]
  index: number
  round: number
}

export interface LogicalDelta {
  vx: number
  vy: number
}

export type GestureAxis = 'none' | 'vertical' | 'horizontal'

export const GALLERY_AUTO_ADVANCE_MS = 4000
export const LIVE_IMAGE_AUTO_ADVANCE_MS = 4000
export const EDGE_GUARD_PX = 24
export const WHEEL_GESTURE_QUIET_MS = 220

/** 解析持久化音量；未存过或无效时返回默认 1，避免 Number(null) 变成 0。 */
export function parseStoredVolume(raw: string | null | undefined): number {
  if (raw === null || raw === undefined || raw.trim() === '') return 1
  const val = Number(raw)
  if (!Number.isFinite(val) || val < 0 || val > 1) return 1
  return val
}

/** 取消静音时恢复到可听见的音量（若当前为 0，优先恢复上次有效音量，否则回退为 1）。 */
export function resolveUnmutedVolume(currentVolume: number, lastAudibleVolume: number): number {
  if (Number.isFinite(currentVolume) && currentVolume > 0 && currentVolume <= 1) {
    return currentVolume
  }
  if (Number.isFinite(lastAudibleVolume) && lastAudibleVolume > 0 && lastAudibleVolume <= 1) {
    return lastAudibleVolume
  }
  return 1
}

/**
 * 判断原生 video 的 pause 事件是否应同步到 UI 暂停态。
 * 切换作品、释放/重绑 src、视频结束或无 src 时的内部暂停不应改写用户暂停态。
 */
export function shouldSyncVideoPauseEvent(params: {
  isSwitching: boolean
  hasSrc: boolean
  ended: boolean
  pageHidden: boolean
}): boolean {
  if (params.isSwitching || !params.hasSrc || params.ended) return false
  return params.pageHidden
}

/**
 * 触屏手势开始时的状态决策：
 * - 正在执行切换动画时忽略新手势；
 * - 出现多指（如滑到一半放上第二根手指）时立即取消并回弹；
 * - 落在屏幕边缘保护区时忽略；
 * - 否则正常开始跟踪。
 */
export type TouchStartAction = 'ignore' | 'cancel_and_reset' | 'start'

export function resolveTouchStartAction(params: {
  detailOpen: boolean
  isCommitting: boolean
  touchCount: number
  clientX: number
  viewportWidth: number
  hasActiveOffset: boolean
}): TouchStartAction {
  if (params.detailOpen || params.isCommitting) return 'ignore'
  if (params.touchCount > 1) {
    return params.hasActiveOffset ? 'cancel_and_reset' : 'ignore'
  }
  if (params.touchCount !== 1) return 'ignore'
  if (isNearScreenEdge(params.clientX, params.viewportWidth)) return 'ignore'
  return 'start'
}

/**
 * 电脑滚轮 / 触控板惯性门控：
 * 一段连续滚动（含惯性小事件）只触发一次切换；
 * 仅当滚动停止超过 quietMs 后，才接受下一次切换。
 */
export class WheelGestureGate {
  private active = false
  private lastEventAt = 0

  constructor(
    private readonly quietMs = WHEEL_GESTURE_QUIET_MS,
    private readonly minDelta = 6,
  ) {}

  consume(deltaY: number, now: number): -1 | 0 | 1 {
    if (Math.abs(deltaY) < this.minDelta) return 0
    if (this.active) {
      if (now - this.lastEventAt < this.quietMs) {
        // 仍在同一次滚动/惯性流内：刷新静默计时但不再次触发
        this.lastEventAt = now
        return 0
      }
      // 已静默超过阈值，结束上一段滚动
      this.active = false
    }
    this.active = true
    this.lastEventAt = now
    return deltaY > 0 ? 1 : -1
  }

  reset(): void {
    this.active = false
    this.lastEventAt = 0
  }
}

/** Fisher-Yates 洗牌，返回新数组，不修改原数组。 */
export function shuffleIds(ids: readonly number[], rng: () => number = Math.random): number[] {
  const arr = [...ids]
  for (let i = arr.length - 1; i > 0; i--) {
    const j = Math.floor(rng() * (i + 1))
    const tmp = arr[i]!
    arr[i] = arr[j]!
    arr[j] = tmp
  }
  return arr
}

/** 创建播放队列。随机模式洗牌；最新模式保持后端返回顺序。 */
export function createFeedQueue(
  rawIds: readonly number[],
  order: FeedSortMode,
  rng: () => number = Math.random,
): FeedQueueState {
  const deduped = Array.from(new Set(rawIds))
  const queue = order === 'random' ? shuffleIds(deduped, rng) : [...deduped]
  return {
    order,
    rawIds: deduped,
    queue,
    index: 0,
    round: 1,
  }
}

export function getCurrentWorkId(state: FeedQueueState): number | null {
  return state.queue[state.index] ?? null
}

export function getPrevWorkId(state: FeedQueueState): number | null {
  if (state.index <= 0) return null
  return state.queue[state.index - 1] ?? null
}

export function getNextWorkId(state: FeedQueueState): number | null {
  if (state.queue.length === 0) return null
  if (state.index + 1 < state.queue.length) {
    return state.queue[state.index + 1] ?? null
  }
  return null
}

export function canRetreatQueue(state: FeedQueueState): boolean {
  return state.index > 0
}

export function canAdvanceQueue(state: FeedQueueState): boolean {
  if (state.queue.length === 0) return false
  if (state.index + 1 < state.queue.length) return true
  return state.order === 'random' && state.rawIds.length > 0
}

/** 推进到下一个作品。随机模式放完一轮后重新洗牌，尽量避免与刚看完的重复。 */
export function advanceFeedQueue(
  state: FeedQueueState,
  rng: () => number = Math.random,
): { state: FeedQueueState; wrappedRound: boolean; reachedEnd: boolean } {
  if (state.queue.length === 0) {
    return { state, wrappedRound: false, reachedEnd: true }
  }
  if (state.index + 1 < state.queue.length) {
    return {
      state: { ...state, index: state.index + 1 },
      wrappedRound: false,
      reachedEnd: false,
    }
  }
  if (state.order === 'random') {
    const lastId = state.queue[state.index]
    const nextQueue = shuffleIds(state.rawIds, rng)
    if (nextQueue.length > 1 && nextQueue[0] === lastId) {
      const swapIdx = 1 + Math.floor(rng() * (nextQueue.length - 1))
      const tmp = nextQueue[0]!
      nextQueue[0] = nextQueue[swapIdx]!
      nextQueue[swapIdx] = tmp
    }
    return {
      state: {
        ...state,
        queue: nextQueue,
        index: 0,
        round: state.round + 1,
      },
      wrappedRound: true,
      reachedEnd: false,
    }
  }
  return { state, wrappedRound: false, reachedEnd: true }
}

export function retreatFeedQueue(state: FeedQueueState): {
  state: FeedQueueState
  moved: boolean
} {
  if (state.index <= 0) {
    return { state, moved: false }
  }
  return {
    state: { ...state, index: state.index - 1 },
    moved: true,
  }
}

/**
 * 从当前队列与原始列表移除失效作品（404 / 已删除 / 非 completed）。
 * 保持 index 指向紧随其后的有效作品，不跳项。
 */
export function removeIdFromQueue(state: FeedQueueState, workId: number): FeedQueueState {
  const nextRaw = state.rawIds.filter((id) => id !== workId)
  const removedPos = state.queue.indexOf(workId)
  if (removedPos === -1) {
    return { ...state, rawIds: nextRaw }
  }
  const nextQueue = state.queue.filter((id) => id !== workId)
  let nextIndex = state.index
  if (removedPos < state.index) {
    nextIndex = Math.max(0, state.index - 1)
  } else if (nextIndex >= nextQueue.length) {
    nextIndex = Math.max(0, nextQueue.length - 1)
  }
  return {
    ...state,
    rawIds: nextRaw,
    queue: nextQueue,
    index: nextIndex,
  }
}

/** 判断某次详情加载失败是否应该自动跳过该作品（404 或非 completed）；网络错误不跳过。 */
export function shouldSkipWorkOnDetailResult(params: {
  httpStatus?: number
  workStatus?: WorkStatus
}): boolean {
  if (params.httpStatus === 404) return true
  if (params.workStatus && params.workStatus !== 'completed') return true
  return false
}

/**
 * 只有作品第一项（files[0]）本身就是存在且可播放的视频时，才允许预加载到备用 video 槽。
 * 实况或图集若首项为图片，禁止预加载后面的短视频，避免未显示图片就提前出声。
 */
export function getPreloadableFirstVideoFile(
  work: Pick<WorkDetail, 'files'> | null,
): WorkFile | null {
  if (!work || work.files.length === 0) return null
  const first = work.files[0]
  if (!first || !first.exists || !isVideoMime(first.mime)) return null
  return first
}

/** 核对备用槽位是否与目标作品的 id 及首项视频 URL 完全匹配，才允许直接复用并提前起播。 */
export function canReuseStandbySlot(
  standby: { workId: number | null; fileUrl: string | null },
  targetWork: Pick<WorkDetail, 'id' | 'files'> | null,
): boolean {
  if (!targetWork) return false
  const firstVideo = getPreloadableFirstVideoFile(targetWork)
  if (!firstVideo) return false
  return standby.workId === targetWork.id && standby.fileUrl === firstVideo.url
}

/**
 * 屏幕物理手势位移 -> 逻辑舞台位移。
 * rotated=true 表示舞台顺时针 CSS rotate(90deg)：
 * 视觉向右 (+vx) = 物理向下 (+dy)；视觉向下 (+vy) = 物理向左 (-dx)。
 */
export function mapGestureDelta(dx: number, dy: number, rotated: boolean): LogicalDelta {
  if (!rotated) {
    return { vx: dx, vy: dy }
  }
  return { vx: dy, vy: -dx }
}

/** 起点是否落在屏幕左右边缘保护区内（避免触发 iOS Chrome 边缘返回手势）。 */
export function isNearScreenEdge(
  clientX: number,
  viewportWidth: number,
  margin = EDGE_GUARD_PX,
): boolean {
  if (viewportWidth <= 0) return false
  return clientX <= margin || clientX >= viewportWidth - margin
}

/** 判定手势主轴方向。 */
export function resolveGestureAxis(vx: number, vy: number, threshold = 8): GestureAxis {
  const ax = Math.abs(vx)
  const ay = Math.abs(vy)
  if (ax < threshold && ay < threshold) return 'none'
  return ay >= ax ? 'vertical' : 'horizontal'
}

/**
 * 松手后是否提交切换：
 * 返回 1（切下一个）、-1（切上一个）、0（回弹）。
 * 约定：逻辑向上滑（offset < 0）切下一个，向下滑（offset > 0）切上一个。
 */
export function shouldCommitSwipe(
  logicalOffset: number,
  velocityPxPerMs: number,
  stageSpan: number,
): -1 | 0 | 1 {
  const span = Math.max(1, stageSpan)
  const distanceRatio = Math.abs(logicalOffset) / span
  const fastEnough = Math.abs(velocityPxPerMs) >= 0.45 && Math.abs(logicalOffset) >= 24
  if (distanceRatio >= 0.2 || fastEnough) {
    if (logicalOffset < 0) return 1
    if (logicalOffset > 0) return -1
  }
  return 0
}

/**
 * 进度条拖动比例计算（兼容页面内顺时针 90° 旋转后的 getBoundingClientRect）。
 */
export function computeProgressRatio(
  clientX: number,
  clientY: number,
  rect: { left: number; top: number; width: number; height: number },
  rotated: boolean,
): number {
  const raw = rotated
    ? rect.height > 0
      ? (clientY - rect.top) / rect.height
      : 0
    : rect.width > 0
      ? (clientX - rect.left) / rect.width
      : 0
  return Math.max(0, Math.min(1, raw))
}

export function isVideoMime(mime: string): boolean {
  return mime.toLowerCase().startsWith('video/')
}

export function isImageMime(mime: string): boolean {
  return mime.toLowerCase().startsWith('image/')
}

/** 计算多文件作品（图集/实况）的下一项索引（循环）。 */
export function nextFileIndex(current: number, total: number): number {
  if (total <= 1) return 0
  return (current + 1) % total
}

/** 计算多文件作品（图集/实况）的上一项索引（循环）。 */
export function prevFileIndex(current: number, total: number): number {
  if (total <= 1) return 0
  return (current - 1 + total) % total
}

/** 返回当前文件是否应通过定时器自动切下一项，以及等待毫秒数（视频靠 ended 事件，返回 null）。 */
export function getAutoAdvanceDelayMs(
  workType: 'video' | 'gallery' | 'live_photo',
  file: Pick<WorkFile, 'mime' | 'exists'> | null,
  totalFiles: number,
): number | null {
  if (!file || !file.exists || totalFiles <= 1) return null
  if (workType === 'gallery') {
    return isImageMime(file.mime) ? GALLERY_AUTO_ADVANCE_MS : null
  }
  if (workType === 'live_photo') {
    return isImageMime(file.mime) ? LIVE_IMAGE_AUTO_ADVANCE_MS : null
  }
  return null
}
