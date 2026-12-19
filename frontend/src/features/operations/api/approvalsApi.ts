import { http } from '../../../api/http'
import type { ApprovalListResponse, ApprovalOperation, ApprovalOperationStatus } from '../types'

export const approvalsApi = {
  list(spaceId: string, status?: ApprovalOperationStatus): Promise<ApprovalListResponse> {
    const params = new URLSearchParams({ space_id: spaceId, page: '1', page_size: '20' })
    if (status) params.set('status', status)
    return http(`/api/v2/approvals?${params}`)
  },
  decide(id: string, action: 'approve' | 'reject', comment: string): Promise<ApprovalOperation> {
    return http(`/api/v2/approvals/${encodeURIComponent(id)}/${action}`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ comment }),
    })
  },
}
