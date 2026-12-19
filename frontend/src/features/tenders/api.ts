import { http } from '../../api/http'
import type { TenderPreviewTask } from './types'

export const tenderPreviewApi = {
  create(spaceId: string, file: File): Promise<TenderPreviewTask> {
    const form = new FormData()
    form.append('title', '招标文件智能处理预览')
    form.append('file', file)
    return http(`/api/v2/spaces/${spaceId}/tenders/preview`, {
      method: 'POST',
      body: form,
    })
  },

  get(spaceId: string, taskId: string): Promise<TenderPreviewTask> {
    return http(`/api/v2/spaces/${spaceId}/tenders/preview/${taskId}`)
  },
}
