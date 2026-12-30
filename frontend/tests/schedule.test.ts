import { describe, expect, it } from 'vitest'
import {
  formatScheduleWindowSummary,
  isOvernightWindow,
  validateSchedule,
} from '@/utils/schedule'

describe('schedule 时段校验与跨零点提示', () => {
  it('正常同日时段校验通过且不提示跨零点', () => {
    const res = validateSchedule({
      enabled: true,
      window_start: '01:00',
      window_end: '06:00',
      weekdays: [1, 3, 5],
    })
    expect(res.valid).toBe(true)
    expect(res.isOvernight).toBe(false)
    expect(formatScheduleWindowSummary('01:00', '06:00')).toBe('01:00 至 06:00')
  })

  it('结束时间早于开始时间判定为跨零点，并明确提示“次日”', () => {
    const res = validateSchedule({
      enabled: true,
      window_start: '23:00',
      window_end: '06:00',
      weekdays: [1, 2, 3, 4, 5, 6, 7],
    })
    expect(res.valid).toBe(true)
    expect(res.isOvernight).toBe(true)
    expect(isOvernightWindow('23:00', '06:00')).toBe(true)
    expect(formatScheduleWindowSummary('23:00', '06:00')).toContain('次日')
  })

  it('开始时间与结束时间相同则校验失败', () => {
    const res = validateSchedule({
      enabled: true,
      window_start: '02:30',
      window_end: '02:30',
      weekdays: [1],
    })
    expect(res.valid).toBe(false)
    expect(res.errors.window).toContain('不能相同')
  })

  it('未选择任何星期则校验失败', () => {
    const res = validateSchedule({
      enabled: true,
      window_start: '01:00',
      window_end: '06:00',
      weekdays: [],
    })
    expect(res.valid).toBe(false)
    expect(res.errors.weekdays).toContain('至少选择一天')
  })

  it('仅接受 24 小时制 HH:mm，拒绝 12 小时制或空时间', () => {
    const invalid12h = validateSchedule({
      enabled: true,
      window_start: '01:00 AM',
      window_end: '06:00 AM',
      weekdays: [1],
    })
    expect(invalid12h.valid).toBe(false)
    expect(invalid12h.errors.window).toContain('有效')

    const midnight = validateSchedule({
      enabled: true,
      window_start: '00:00',
      window_end: '23:59',
      weekdays: [7],
    })
    expect(midnight.valid).toBe(true)
    expect(midnight.isOvernight).toBe(false)
  })
})
