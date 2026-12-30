import type { ScheduleSettings } from '@/api/types'

const TIME_PATTERN = /^([01]\d|2[0-3]):([0-5]\d)$/

export interface ScheduleValidationResult {
  valid: boolean
  isOvernight: boolean
  errors: {
    window?: string
    weekdays?: string
  }
}

export function parseTimeToMinutes(time: string): number | null {
  const match = TIME_PATTERN.exec(time.trim())
  if (!match) return null
  const hours = Number(match[1])
  const minutes = Number(match[2])
  return hours * 60 + minutes
}

export function isOvernightWindow(windowStart: string, windowEnd: string): boolean {
  const start = parseTimeToMinutes(windowStart)
  const end = parseTimeToMinutes(windowEnd)
  if (start === null || end === null) return false
  return end < start
}

export function validateSchedule(schedule: ScheduleSettings): ScheduleValidationResult {
  const errors: ScheduleValidationResult['errors'] = {}
  const start = parseTimeToMinutes(schedule.window_start)
  const end = parseTimeToMinutes(schedule.window_end)

  if (start === null || end === null) {
    errors.window = '请选择有效的开始和结束时间。'
  } else if (start === end) {
    errors.window = '开始时间与结束时间不能相同。'
  }

  const uniqueWeekdays = Array.from(new Set(schedule.weekdays)).filter((d) => d >= 1 && d <= 7)
  if (uniqueWeekdays.length === 0) {
    errors.weekdays = '请至少选择一天运行。'
  }

  const overnight = start !== null && end !== null && end < start

  return {
    valid: !errors.window && !errors.weekdays,
    isOvernight: overnight,
    errors,
  }
}

export function formatScheduleWindowSummary(windowStart: string, windowEnd: string): string {
  if (!windowStart || !windowEnd) return ''
  if (isOvernightWindow(windowStart, windowEnd)) {
    return `${windowStart} 至 次日 ${windowEnd}`
  }
  return `${windowStart} 至 ${windowEnd}`
}

export const WEEKDAY_OPTIONS: { value: number; label: string; short: string }[] = [
  { value: 1, label: '周一', short: '一' },
  { value: 2, label: '周二', short: '二' },
  { value: 3, label: '周三', short: '三' },
  { value: 4, label: '周四', short: '四' },
  { value: 5, label: '周五', short: '五' },
  { value: 6, label: '周六', short: '六' },
  { value: 7, label: '周日', short: '日' },
]
