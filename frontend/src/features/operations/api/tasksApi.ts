import { http } from '../../../api/http'
import type { TaskListResponse, TaskOperationStatus } from '../types'

export const tasksApi = {
  list(spaceId: string, status?: TaskOperationStatus): Promise<TaskListResponse> {
    const params = new URLSearchParams({ space_id: spaceId, page: '1', page_size: '20' })
    if (status) params.set('status', status)
    return http(`/api/v2/tasks?${params}`)
  },
  cancel(taskId: string): Promise<void> {
    return http(`/api/v2/tasks/${encodeURIComponent(taskId)}/cancel`, { method: 'POST' })
  },
}
