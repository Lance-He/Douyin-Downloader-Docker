import type {
  CookieItemStatus,
  CookieSummaryStatus,
  RunItemStatus,
  RunReason,
  RunStatus,
  RunTrigger,
  SubscriptionState,
  WorkFile,
  WorkStatus,
  WorkType,
} from '@/api/types'

export function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined || Number.isNaN(bytes) || bytes < 0) {
    return '0 B'
  }
  if (bytes === 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let value = bytes
  let idx = 0
  while (value >= 1024 && idx < units.length - 1) {
    value /= 1024
    idx += 1
  }
  const decimals = idx === 0 ? 0 : value >= 100 ? 0 : value >= 10 ? 1 : 2
  return `${value.toFixed(decimals)} ${units[idx]}`
}

export function formatSpeed(bps: number | null | undefined): string {
  if (!bps || bps <= 0) return '0 B/s'
  return `${formatBytes(bps)}/s`
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || Number.isNaN(seconds) || seconds < 0) {
    return ''
  }
  const total = Math.round(seconds)
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  const pad = (n: number) => String(n).padStart(2, '0')
  if (h > 0) {
    return `${h}:${pad(m)}:${pad(s)}`
  }
  return `${pad(m)}:${pad(s)}`
}

export function formatElapsed(startIso: string | null | undefined, endIso: string | null | undefined): string {
  if (!startIso) return '—'
  const start = new Date(startIso).getTime()
  const end = endIso ? new Date(endIso).getTime() : Date.now()
  if (Number.isNaN(start) || Number.isNaN(end) || end < start) return '—'
  const sec = Math.floor((end - start) / 1000)
  if (sec < 60) return `${sec} 秒`
  const min = Math.floor(sec / 60)
  const remSec = sec % 60
  if (min < 60) return remSec > 0 ? `${min} 分 ${remSec} 秒` : `${min} 分钟`
  const hr = Math.floor(min / 60)
  const remMin = min % 60
  return remMin > 0 ? `${hr} 小时 ${remMin} 分` : `${hr} 小时`
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  const y = date.getFullYear()
  const mo = String(date.getMonth() + 1).padStart(2, '0')
  const d = String(date.getDate()).padStart(2, '0')
  const h = String(date.getHours()).padStart(2, '0')
  const mi = String(date.getMinutes()).padStart(2, '0')
  return `${y}-${mo}-${d} ${h}:${mi}`
}

export function formatShortDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  const mo = String(date.getMonth() + 1).padStart(2, '0')
  const d = String(date.getDate()).padStart(2, '0')
  const h = String(date.getHours()).padStart(2, '0')
  const mi = String(date.getMinutes()).padStart(2, '0')
  return `${mo}-${d} ${h}:${mi}`
}

export function formatNextRunLabel(iso: string | null | undefined): string {
  if (!iso) return '未安排'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  const weekNames = ['周日', '周一', '周二', '周三', '周四', '周五', '周六']
  const mo = String(date.getMonth() + 1).padStart(2, '0')
  const d = String(date.getDate()).padStart(2, '0')
  const h = String(date.getHours()).padStart(2, '0')
  const mi = String(date.getMinutes()).padStart(2, '0')
  return `${mo}-${d}（${weekNames[date.getDay()]}）${h}:${mi}`
}

export function formatDateTimeWithSeconds(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  const h = String(date.getHours()).padStart(2, '0')
  const mi = String(date.getMinutes()).padStart(2, '0')
  const s = String(date.getSeconds()).padStart(2, '0')
  return `${formatDate(iso)} ${h}:${mi}:${s}`
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  const y = date.getFullYear()
  const mo = String(date.getMonth() + 1).padStart(2, '0')
  const d = String(date.getDate()).padStart(2, '0')
  return `${y}-${mo}-${d}`
}

export function formatRelativeTime(iso: string | null | undefined, nowMs = Date.now()): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  const diffSec = Math.floor((nowMs - date.getTime()) / 1000)
  if (diffSec < 60) return '刚刚'
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)} 分钟前`
  if (diffSec < 86400) return `${Math.floor(diffSec / 3600)} 小时前`
  if (diffSec < 86400 * 7) return `${Math.floor(diffSec / 86400)} 天前`
  return formatDate(iso)
}

export function formatTimeOnly(iso: string | null | undefined): string {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  const h = String(date.getHours()).padStart(2, '0')
  const mi = String(date.getMinutes()).padStart(2, '0')
  const s = String(date.getSeconds()).padStart(2, '0')
  return `${h}:${mi}:${s}`
}

export function getTodayDateString(now = new Date()): string {
  const y = now.getFullYear()
  const mo = String(now.getMonth() + 1).padStart(2, '0')
  const d = String(now.getDate()).padStart(2, '0')
  return `${y}-${mo}-${d}`
}

export function formatWorkFileResolution(file: Pick<WorkFile, 'width' | 'height' | 'codec' | 'source'>): string {
  const parts: string[] = []
  if (file.width && file.height) {
    parts.push(`${file.width} × ${file.height}`)
  }
  if (file.codec) {
    parts.push(file.codec.toUpperCase())
  }
  if (file.source === 'original') {
    parts.push('原画')
  } else if (file.source === 'list') {
    parts.push('列表最高')
  }
  return parts.join(' · ') || '—'
}

export function cookieStatusLabel(status: CookieSummaryStatus | CookieItemStatus): string {
  switch (status) {
    case 'missing':
      return '未设置'
    case 'unverified':
      return '待验证'
    case 'valid':
      return '正常'
    case 'invalid':
      return '已失效'
  }
}

export function cookieStatusTagType(
  status: CookieSummaryStatus | CookieItemStatus,
): 'info' | 'warning' | 'success' | 'danger' {
  switch (status) {
    case 'missing':
      return 'info'
    case 'unverified':
      return 'warning'
    case 'valid':
      return 'success'
    case 'invalid':
      return 'danger'
  }
}

export function isCooldownActive(cooldownUntil: string | null | undefined, nowMs = Date.now()): boolean {
  if (!cooldownUntil) return false
  const ts = new Date(cooldownUntil).getTime()
  return !Number.isNaN(ts) && ts > nowMs
}

export function subscriptionStateLabel(state: SubscriptionState): string {
  switch (state) {
    case 'pending':
      return '未处理'
    case 'backfilling':
      return '历史同步中'
    case 'synced':
      return '已同步'
  }
}

export function subscriptionStateTagType(
  state: SubscriptionState,
): 'info' | 'warning' | 'success' {
  switch (state) {
    case 'pending':
      return 'info'
    case 'backfilling':
      return 'warning'
    case 'synced':
      return 'success'
  }
}

export function workTypeLabel(type: WorkType): string {
  switch (type) {
    case 'video':
      return '视频'
    case 'gallery':
      return '图集'
    case 'live_photo':
      return '实况'
  }
}

export function workStatusLabel(status: WorkStatus): string {
  switch (status) {
    case 'pending':
      return '待下载'
    case 'downloading':
      return '下载中'
    case 'completed':
      return '已完成'
    case 'failed':
      return '失败'
    case 'deleted':
      return '已删除'
  }
}

export function workStatusTagType(
  status: WorkStatus,
): 'info' | 'primary' | 'success' | 'danger' | 'warning' {
  switch (status) {
    case 'pending':
      return 'info'
    case 'downloading':
      return 'primary'
    case 'completed':
      return 'success'
    case 'failed':
      return 'danger'
    case 'deleted':
      return 'warning'
  }
}

export function runStatusLabel(status: RunStatus): string {
  switch (status) {
    case 'queued':
      return '排队中'
    case 'running':
      return '运行中'
    case 'completed':
      return '已完成'
    case 'partial':
      return '部分失败'
    case 'failed':
      return '已失败'
    case 'cancelled':
      return '已取消'
    case 'interrupted':
      return '已中断'
  }
}

export function runStatusTagType(
  status: RunStatus,
): 'info' | 'primary' | 'success' | 'warning' | 'danger' {
  switch (status) {
    case 'queued':
      return 'info'
    case 'running':
      return 'primary'
    case 'completed':
      return 'success'
    case 'partial':
      return 'warning'
    case 'failed':
      return 'danger'
    case 'cancelled':
      return 'info'
    case 'interrupted':
      return 'warning'
  }
}

export function runTriggerLabel(trigger: RunTrigger): string {
  switch (trigger) {
    case 'schedule':
      return '定时'
    case 'manual':
      return '手动'
    case 'retry':
      return '重试'
    case 'resume':
      return '续跑'
  }
}

export function runReasonLabel(reason: RunReason): string {
  switch (reason) {
    case 'cookie_missing':
      return '未设置可用的 Cookie，任务无法继续'
    case 'cookie_invalid':
      return 'Cookie 已失效，定时任务已暂停，请更新或重新检测'
    case 'disk_low':
      return '磁盘剩余空间低于设定的保护下限，任务已暂停'
    case 'network_error':
      return '连续多个作品因网络错误失败，任务已暂停，下次会自动继续'
    case 'internal_error':
      return '任务执行遇到意外错误，请查看日志后重试'
    case null:
      return ''
  }
}

export function runItemStatusLabel(status: RunItemStatus): string {
  switch (status) {
    case 'queued':
      return '排队中'
    case 'running':
      return '进行中'
    case 'completed':
      return '已完成'
    case 'failed':
      return '失败'
    case 'skipped':
      return '已跳过'
  }
}

export function runItemStatusTagType(
  status: RunItemStatus,
): 'info' | 'primary' | 'success' | 'danger' | 'warning' {
  switch (status) {
    case 'queued':
      return 'info'
    case 'running':
      return 'primary'
    case 'completed':
      return 'success'
    case 'failed':
      return 'danger'
    case 'skipped':
      return 'warning'
  }
}

export function isActiveRunStatus(status: RunStatus): boolean {
  return status === 'queued' || status === 'running'
}

export function buildDownloadUrl(fileUrl: string): string {
  if (!fileUrl) return ''
  return fileUrl.includes('?') ? `${fileUrl}&download=1` : `${fileUrl}?download=1`
}
