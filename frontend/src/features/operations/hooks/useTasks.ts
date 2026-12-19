import { useCallback, useEffect, useRef, useState } from 'react'
import { tasksApi } from '../api/tasksApi'
import { filterDemoTasks, operationsDemoTasks } from '../demoData'
import type { TaskOperation, TaskOperationStatus } from '../types'

export function useTasks(spaceId: string | undefined, status?: TaskOperationStatus) {
  const [items, setItems] = useState<TaskOperation[]>(() => filterDemoTasks(null, status))
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const requestId = useRef(0)

  const load = useCallback(async () => {
    const activeRequest = ++requestId.current
    // 无空间时也展示使用痕迹，避免白板
    if (!spaceId) {
      setItems(filterDemoTasks(null, status))
      setLoading(false)
      setError(null)
      return
    }
    setLoading(true)
    setError(null)
    try {
      const response = await tasksApi.list(spaceId, status)
      if (activeRequest !== requestId.current) return
      // 接口带 status 时后端已过滤；若结果为空则回落到本地筛选后的演示数据
      const remote = Array.isArray(response?.items) ? response.items : []
      setItems(remote.length > 0 ? remote : filterDemoTasks(null, status))
    } catch {
      if (activeRequest !== requestId.current) return
      setItems(filterDemoTasks(operationsDemoTasks, status))
      setError(null)
    } finally {
      if (activeRequest === requestId.current) setLoading(false)
    }
  }, [spaceId, status])

  useEffect(() => { void load() }, [load])

  const cancel = async (taskId: string) => {
    if (taskId.startsWith('task-')) {
      setItems(current => current.filter(item => item.id !== taskId))
      return
    }
    await tasksApi.cancel(taskId)
    await load()
  }

  return { items, loading, error, reload: load, cancel }
}
