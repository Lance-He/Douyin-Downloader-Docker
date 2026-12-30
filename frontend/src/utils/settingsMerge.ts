import type { DownloadSettings, ScheduleSettings, Settings } from '@/api/types'

/**
 * 4 节要求：定时下载和下载与画质共用 PUT /settings，
 * 保存时以最近一次读到的完整设置为底，只覆盖本组字段，
 * 不能把另一组未保存的改动带上，也不能丢。
 */
export function mergeScheduleSettings(base: Settings, nextSchedule: ScheduleSettings): Settings {
  return {
    schedule: {
      enabled: Boolean(nextSchedule.enabled),
      window_start: nextSchedule.window_start,
      window_end: nextSchedule.window_end,
      weekdays: [...nextSchedule.weekdays].sort((a, b) => a - b),
    },
    download: {
      ...base.download,
    },
  }
}

export function mergeDownloadSettings(base: Settings, nextDownload: DownloadSettings): Settings {
  return {
    schedule: {
      ...base.schedule,
      weekdays: [...base.schedule.weekdays],
    },
    download: {
      concurrency: Number(nextDownload.concurrency),
      min_free_gb: Number(nextDownload.min_free_gb),
      original_quality: Boolean(nextDownload.original_quality),
    },
  }
}

export function isScheduleDirty(saved: Settings, draft: ScheduleSettings): boolean {
  if (saved.schedule.enabled !== draft.enabled) return true
  if (saved.schedule.window_start !== draft.window_start) return true
  if (saved.schedule.window_end !== draft.window_end) return true
  const a = [...saved.schedule.weekdays].sort((x, y) => x - y)
  const b = [...draft.weekdays].sort((x, y) => x - y)
  if (a.length !== b.length) return true
  return a.some((v, idx) => v !== b[idx])
}

export function isDownloadDirty(saved: Settings, draft: DownloadSettings): boolean {
  return (
    saved.download.concurrency !== Number(draft.concurrency) ||
    saved.download.min_free_gb !== Number(draft.min_free_gb) ||
    saved.download.original_quality !== Boolean(draft.original_quality)
  )
}
