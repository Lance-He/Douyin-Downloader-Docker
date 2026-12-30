import { describe, expect, it } from 'vitest'
import {
  countActiveAdvancedFilters,
  DEFAULT_WORKS_PAGE_SIZE,
  defaultWorksFilter,
  hasAnyWorkFilter,
  parseWorksFilterFromQuery,
  serializeWorksFilterToQuery,
} from '@/utils/worksFilter'

describe('worksFilter 筛选条件与 URL 同步', () => {
  it('空查询解析为默认值（默认每页 30 条），序列化后为空对象', () => {
    const parsed = parseWorksFilterFromQuery({})
    expect(parsed).toEqual(defaultWorksFilter())
    expect(parsed.page_size).toBe(DEFAULT_WORKS_PAGE_SIZE)
    expect(parsed.page_size).toBe(30)
    expect(serializeWorksFilterToQuery(parsed)).toEqual({})
    expect(hasAnyWorkFilter(parsed)).toBe(false)
  })

  it('完整筛选条件（含下载日期与 run_id）可双向无损转换', () => {
    const query = {
      subscription_id: '2',
      type: 'gallery',
      status: 'failed',
      q: '川西',
      published_from: '2026-12-01',
      published_to: '2026-12-29',
      downloaded_from: '2026-12-30',
      downloaded_to: '2026-12-30',
      run_id: '12',
      sort: 'size_bytes',
      order: 'asc',
      page: '3',
      page_size: '50',
    }

    const parsed = parseWorksFilterFromQuery(query)
    expect(parsed).toEqual({
      subscription_id: 2,
      type: 'gallery',
      status: 'failed',
      q: '川西',
      published_from: '2026-12-01',
      published_to: '2026-12-29',
      downloaded_from: '2026-12-30',
      downloaded_to: '2026-12-30',
      run_id: 12,
      sort: 'size_bytes',
      order: 'asc',
      page: 3,
      page_size: 50,
    })

    expect(serializeWorksFilterToQuery(parsed)).toEqual(query)
    expect(hasAnyWorkFilter(parsed)).toBe(true)
  })

  it('非法枚举值、日期和页码自动回退到安全默认值', () => {
    const parsed = parseWorksFilterFromQuery({
      subscription_id: '-5',
      type: 'music',
      status: 'unknown',
      published_from: '2026/12/01',
      downloaded_from: 'bad-date',
      run_id: 'abc',
      sort: 'invalid',
      order: 'up',
      page: '0',
      page_size: '999',
    })
    expect(parsed).toEqual(defaultWorksFilter())
  })

  it('统计折叠筛选区已生效条件数量（不含关键词 q 与页码）', () => {
    const base = defaultWorksFilter()
    expect(countActiveAdvancedFilters(base)).toBe(0)
    expect(countActiveAdvancedFilters({ ...base, q: '糖醋排骨', page: 2 })).toBe(0)

    expect(
      countActiveAdvancedFilters({
        ...base,
        subscription_id: 1,
        type: 'gallery',
        status: 'failed',
        published_from: '2026-12-01',
        downloaded_from: '2026-12-30',
        run_id: 12,
        sort: 'size_bytes',
        order: 'desc',
      }),
    ).toBe(7)
  })
})
