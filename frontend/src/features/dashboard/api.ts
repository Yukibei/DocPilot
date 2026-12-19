import { http } from '../../api/http'
import type { DashboardSummary } from './types'

const inFlight = new Map<string, Promise<DashboardSummary>>()

function summary(spaceId: string): Promise<DashboardSummary> {
  const active = inFlight.get(spaceId)
  if (active) return active
  const request = http<DashboardSummary>(
    `/api/v2/dashboard/summary?space_id=${encodeURIComponent(spaceId)}`,
  ).finally(() => inFlight.delete(spaceId))
  inFlight.set(spaceId, request)
  return request
}

export const dashboardApi = { summary }
