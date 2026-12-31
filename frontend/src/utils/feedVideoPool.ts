/**
 * 抖音模式固定 2 个 <video> 元素池（当前 + 下一个）。
 * 在抖音模式存续期间绝不销毁或重建这两个元素，仅切换归属槽位与 src，
 * 并在点击入口、点击开声音、切换手势等同步用户手势中解锁以保持 iOS 有声播放。
 */

export interface PooledVideoSlot {
  id: 0 | 1
  el: HTMLVideoElement
  workId: number | null
  fileUrl: string | null
  unlocked: boolean
}

function configureVideoElement(video: HTMLVideoElement): void {
  video.controls = false
  video.playsInline = true
  video.setAttribute('playsinline', '')
  video.setAttribute('webkit-playsinline', '')
  video.setAttribute('x5-playsinline', '')
  video.setAttribute('controlslist', 'nodownload nofullscreen noremoteplayback')
  video.disablePictureInPicture = true
  video.preload = 'metadata'
  video.className = 'feed-video-el'
}

export class FeedVideoPool {
  private slots: [PooledVideoSlot, PooledVideoSlot] | null = null
  private activeSlotId: 0 | 1 = 0

  ensureCreated(): [PooledVideoSlot, PooledVideoSlot] {
    if (!this.slots) {
      const v0 = document.createElement('video')
      const v1 = document.createElement('video')
      configureVideoElement(v0)
      configureVideoElement(v1)
      this.slots = [
        { id: 0, el: v0, workId: null, fileUrl: null, unlocked: false },
        { id: 1, el: v1, workId: null, fileUrl: null, unlocked: false },
      ]
      this.activeSlotId = 0
    }
    return this.slots
  }

  getActiveSlot(): PooledVideoSlot {
    const slots = this.ensureCreated()
    return slots[this.activeSlotId]
  }

  getStandbySlot(): PooledVideoSlot {
    const slots = this.ensureCreated()
    return slots[this.activeSlotId === 0 ? 1 : 0]
  }

  /** 将指定槽位挂载到目标 DOM 容器中（移动节点，不重建元素）。 */
  attachSlot(slot: PooledVideoSlot, container: HTMLElement | null): void {
    if (!container) return
    if (slot.el.parentElement !== container) {
      container.replaceChildren(slot.el)
    }
  }

  /** 交换当前槽位与备用槽位（例如滑到已预加载的下一个作品时）。 */
  swapActiveSlot(): PooledVideoSlot {
    this.activeSlotId = this.activeSlotId === 0 ? 1 : 0
    return this.getActiveSlot()
  }

  /** 绑定某个槽位的媒体源；相同 URL 不重复重载，避免播放中断。 */
  bindSource(
    slot: PooledVideoSlot,
    workId: number | null,
    fileUrl: string | null,
    options: { loop?: boolean; preload?: 'none' | 'metadata' | 'auto' } = {},
  ): boolean {
    slot.el.loop = Boolean(options.loop)
    if (options.preload) {
      slot.el.preload = options.preload
    }
    if (!fileUrl) {
      this.clearSlot(slot)
      return false
    }
    if (slot.workId === workId && slot.fileUrl === fileUrl) {
      return false
    }
    try {
      slot.el.pause()
    } catch {
      // 忽略测试环境未实现的 media 方法
    }
    slot.workId = workId
    slot.fileUrl = fileUrl
    slot.el.src = fileUrl
    try {
      slot.el.load()
    } catch {
      // 忽略
    }
    return true
  }

  clearSlot(slot: PooledVideoSlot): void {
    try {
      slot.el.pause()
      slot.el.removeAttribute('src')
      slot.el.load()
    } catch {
      // 忽略
    }
    slot.workId = null
    slot.fileUrl = null
  }

  /**
   * 在用户手势的同步回调里更新声音并解锁两个 <video> 元素：
   * - 切换静音（preferMuted=true）只改静音与音量，不对当前或备用视频调用 play()；
   * - 用户已暂停（isPaused=true）时不恢复播放当前视频；
   * - 开声音解锁备用视频时，同步 play() 后立刻同步 pause()，避免短暂泄出下一个视频的声音。
   */
  unlockInUserGesture(options: {
    preferMuted: boolean
    volume: number
    isPaused?: boolean
  }): void {
    const slots = this.ensureCreated()
    const active = this.getActiveSlot()
    const clampedVolume = Math.max(0, Math.min(1, options.volume))

    for (const slot of slots) {
      slot.el.muted = options.preferMuted
      slot.el.volume = clampedVolume

      // 关闭声音时不需要对任何槽位调用 play()
      if (options.preferMuted) continue

      const isActive = slot.id === active.id
      try {
        if (isActive) {
          // 用户主动暂停时，切换声音不恢复播放
          if (!options.isPaused && slot.fileUrl) {
            const p = slot.el.play()
            if (p && typeof p.catch === 'function') {
              void p.catch(() => {})
            }
          } else if (!slot.fileUrl) {
            slot.el.load()
          }
        } else {
          // 备用槽位：同一手势内 play() 后立刻同步 pause()，避免出声
          if (slot.fileUrl) {
            const p = slot.el.play()
            slot.el.pause()
            if (p && typeof p.catch === 'function') {
              void p.catch(() => {})
            }
          } else {
            slot.el.load()
          }
        }
        slot.unlocked = true
      } catch {
        // 忽略
      }
    }
  }

  /** 暂停两个槽位（例如页面切到后台）。 */
  pauseAll(): void {
    if (!this.slots) return
    for (const slot of this.slots) {
      try {
        slot.el.pause()
      } catch {
        // 忽略
      }
    }
  }

  /** 离开抖音模式时释放视频资源并卸载节点。 */
  releaseAll(): void {
    if (!this.slots) return
    for (const slot of this.slots) {
      this.clearSlot(slot)
      slot.el.remove()
      slot.unlocked = false
    }
    this.slots = null
    this.activeSlotId = 0
  }
}

export const sharedFeedVideoPool = new FeedVideoPool()

/** 在点击“抖音模式”入口的同步事件中预热并尝试解锁两个 video 元素。 */
export function primeFeedVideoPoolOnEntryClick(preferMuted: boolean, volume = 1): void {
  if (typeof document === 'undefined') return
  sharedFeedVideoPool.ensureCreated()
  sharedFeedVideoPool.unlockInUserGesture({ preferMuted, volume, isPaused: false })
}
