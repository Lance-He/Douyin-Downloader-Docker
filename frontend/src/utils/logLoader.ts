import type { RunLog, RunLogsResponse } from '@/api/types'

export type FetchLogsFn = (
  runId: number,
  after: number,
  limit: number,
  signal?: AbortSignal,
) => Promise<RunLogsResponse>

export interface IncrementalLogState {
  runId: number | null
  logs: RunLog[]
  lastId: number
  hasMore: boolean
}

export function createIncrementalLogLoader(fetchLogs: FetchLogsFn, pageLimit = 200) {
  let currentRunId: number | null = null
  let logs: RunLog[] = []
  let seenIds = new Set<number>()
  let lastId = 0
  let hasMore = false

  function reset(runId: number | null = null): IncrementalLogState {
    currentRunId = runId
    logs = []
    seenIds = new Set<number>()
    lastId = 0
    hasMore = false
    return getState()
  }

  function getState(): IncrementalLogState {
    return {
      runId: currentRunId,
      logs: [...logs],
      lastId,
      hasMore,
    }
  }

  async function loadNext(runId: number, signal?: AbortSignal): Promise<IncrementalLogState> {
    if (currentRunId !== runId) {
      reset(runId)
    }

    let pagesLoaded = 0
    const maxPagesPerTick = 5

    do {
      const res = await fetchLogs(runId, lastId, pageLimit, signal)
      // 如果请求期间切换了任务，丢弃过期响应
      if (currentRunId !== runId) {
        return getState()
      }

      for (const item of res.items) {
        if (!seenIds.has(item.id)) {
          seenIds.add(item.id)
          logs.push(item)
        }
      }

      if (res.last_id > lastId) {
        lastId = res.last_id
      } else if (res.items.length > 0) {
        const tail = res.items[res.items.length - 1]
        if (tail && tail.id > lastId) {
          lastId = tail.id
        }
      }

      hasMore = res.has_more
      pagesLoaded += 1
      if (res.items.length === 0) {
        hasMore = false
        break
      }
    } while (hasMore && pagesLoaded < maxPagesPerTick)

    return getState()
  }

  return {
    reset,
    loadNext,
    getState,
  }
}
