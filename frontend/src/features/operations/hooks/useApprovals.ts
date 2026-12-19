import { useCallback, useEffect, useRef, useState } from 'react'
import { approvalsApi } from '../api/approvalsApi'
import { filterDemoApprovals, operationsDemoApprovals } from '../demoData'
import type { ApprovalOperation, ApprovalOperationStatus } from '../types'

export function useApprovals(spaceId: string | undefined, status?: ApprovalOperationStatus) {
  const [items, setItems] = useState<ApprovalOperation[]>(() => filterDemoApprovals(null, status))
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const requestId = useRef(0)

  const load = useCallback(async () => {
    const activeRequest = ++requestId.current
    if (!spaceId) {
      setItems(filterDemoApprovals(null, status))
      setLoading(false)
      setError(null)
      return
    }
    setLoading(true)
    setError(null)
    try {
      const response = await approvalsApi.list(spaceId, status)
      if (activeRequest !== requestId.current) return
      const remote = Array.isArray(response?.items) ? response.items : []
      setItems(remote.length > 0 ? remote : filterDemoApprovals(null, status))
    } catch {
      if (activeRequest !== requestId.current) return
      setItems(filterDemoApprovals(operationsDemoApprovals, status))
      setError(null)
    } finally {
      if (activeRequest === requestId.current) setLoading(false)
    }
  }, [spaceId, status])

  useEffect(() => { void load() }, [load])

  const decide = async (id: string, action: 'approve' | 'reject', comment: string) => {
    if (id.startsWith('appr-')) {
      setItems(current => {
        const next = current.map(item => item.id === id ? {
          ...item,
          status: (action === 'approve' ? 'approved' : 'rejected') as ApprovalOperation['status'],
          comment,
          decided_at: new Date().toISOString(),
        } : item)
        return status ? next.filter(item => item.status === status) : next
      })
      return
    }
    await approvalsApi.decide(id, action, comment)
    await load()
  }

  return { items, loading, error, reload: load, decide }
}
