import type { ReactNode } from 'react'

export type TaskOperationStatus = 'queued' | 'claimed' | 'running' | 'succeeded' | 'failed' | 'cancelled'
export type ApprovalOperationStatus = 'pending' | 'approved' | 'rejected'

export interface TaskOperation {
  id: string
  organization_id: string
  actor_user_id: string | null
  actor_display_name: string | null
  space_id: string | null
  task_type: string
  status: TaskOperationStatus
  stage: string
  progress: number
  retry_count: number
  max_retries: number
  error_message: string | null
  error_code: string | null
  created_at: string
  started_at: string | null
  finished_at: string | null
  can_cancel: boolean
}

export interface TaskListResponse { items: TaskOperation[]; total: number; page: number; page_size: number }

export interface ApprovalOperation {
  id: string
  organization_id: string
  space_id: string
  document_id: string
  document_version_id: string
  document_title: string
  version_number: number
  submitted_by_user_id: string
  submitted_by_display_name: string
  reviewed_by_user_id: string | null
  status: ApprovalOperationStatus
  comment: string | null
  submitted_at: string
  decided_at: string | null
}

export interface ApprovalListResponse { items: ApprovalOperation[]; total: number; page: number; page_size: number }
export interface OperationFilter<T extends string> { key: T; label: string; count?: number }
export interface OperationColumn<T> { key: string; label: string; className?: string; render: (item: T) => ReactNode }
export interface OperationDetailField { label: string; value: ReactNode }
