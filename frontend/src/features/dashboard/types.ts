import type { SpaceKind, SpaceRole } from '../spaces/types'

export type DocumentWorkState =
  | 'edited'
  | 'polished'
  | 'structured'
  | 'merged'
  | 'exported'
  | 'recent'

export interface RecentDocument {
  document_id: string
  space_id: string
  title: string
  version_number: number
  modified_by_user_id: string | null
  modified_by_display_name?: string | null
  modified_at: string
  last_action?: string
  state?: DocumentWorkState
}

export interface PendingApproval {
  approval_id: string
  document_id: string
  document_title?: string
  version_number?: number
  submitted_by_user_id?: string
  submitted_by_display_name?: string
  submitted_at: string
  change_summary?: string
}

export type TaskStatus = 'queued' | 'claimed' | 'running' | 'succeeded' | 'failed' | 'cancelled'
export type TaskStage =
  | 'queued'
  | 'claimed'
  | 'running'
  | 'completed'
  | 'retry'
  | 'recovered'
  | 'failed'
  | 'cancelled'

export interface EditingTask {
  task_id: string
  space_id: string
  task_type: string
  display_title?: string
  status: TaskStatus
  stage: TaskStage
  progress: number
}

export interface FavoriteSpace {
  space_id: string
  name: string
  kind: SpaceKind
  role: SpaceRole
}

export interface Notification {
  notification_id: string
  title: string
  created_at: string
}

export interface ActivityStats {
  weekly_edits: number
  weekly_documents: number
  polish_count: number
  copy_count: number
}

export interface DashboardSummary {
  recent_documents: RecentDocument[]
  pending_approvals: PendingApproval[]
  editing_tasks: EditingTask[]
  favorite_spaces: FavoriteSpace[]
  notifications: Notification[]
  activity_stats?: ActivityStats
}

export type DashboardStatus = 'loading' | 'success' | 'error'
